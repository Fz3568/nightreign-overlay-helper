"""Shop guide: shop menu recognition, Great Hollow gating and template recording (no real game needed)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PyQt6.QtCore import QRect
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from nightreign_overlay.core.app_config import AppConfig
from nightreign_overlay.core.config import ConfigStore
from nightreign_overlay.core.game_window import ForegroundPolicy, GameWindowChanged, GameWindowMonitor
from nightreign_overlay.plugins.capture.api import FrameCaptured
from nightreign_overlay.plugins.input.api import HotkeyApi, HotkeyBinding
from nightreign_overlay.plugins.map_detect.api import GREAT_HOLLOW, MapRecognitionApi, MapTerrainChanged
from nightreign_overlay.plugins.region.automatic import automatic_region, supports_automatic_region
from nightreign_overlay.plugins.shop_guide import plugin as shop_plugin
from nightreign_overlay.plugins.shop_guide.detector import (
    ShopMenuState,
    header_signature,
    load_template,
    match_score,
    save_template,
)
from nightreign_overlay.plugins.shop_guide.plugin import REGION_KEY, ShopGuidePlugin, template_path
from nightreign_overlay.ui.overlay import OverlayManager
from tests.support.feature_fakes import FeatureServices
from tests.support.platform import FakeBackend

_ROOT = Path(shop_plugin.__file__).parent
_HEADER = QRect(20, 10, 200, 60)


def _header(seed: int, size: tuple[int, int] = (200, 60)) -> np.ndarray:
    """A textured "menu header": random blocks (icon) and bars (title) on a dark band."""
    rng = np.random.default_rng(seed)
    width, height = size
    image = np.full((height, width, 3), 24, np.uint8)
    for _ in range(14):
        x, y = int(rng.integers(0, width - 12)), int(rng.integers(0, height - 8))
        w, h = int(rng.integers(6, 40)), int(rng.integers(4, 20))
        image[y : y + h, x : x + w] = rng.integers(60, 255, 3, dtype=np.uint8)
    return image


def _frame(header: np.ndarray, rect: QRect = _HEADER, size: tuple[int, int] = (400, 200)) -> FrameCaptured:
    canvas = np.full((size[1], size[0], 3), 40, np.uint8)
    resized = cv2.resize(header, (rect.width(), rect.height()), interpolation=cv2.INTER_AREA)
    canvas[rect.y() : rect.y() + rect.height(), rect.x() : rect.x() + rect.width()] = resized
    image = QImage(canvas.data, size[0], size[1], size[0] * 3, QImage.Format.Format_RGB888).copy()
    return FrameCaptured(image, 0.0)


# -- detector -----------------------------------------------------------------------------------


def test_identical_and_rescaled_headers_match_while_other_menus_do_not() -> None:
    shop = _header(1)
    template = header_signature(shop)
    assert match_score(template, shop) == pytest.approx(1.0, abs=1e-4)
    # The same header captured at another resolution still matches.
    larger = cv2.resize(shop, (300, 90), interpolation=cv2.INTER_CUBIC)
    assert match_score(template, larger) > 0.9
    # A different menu (other icon and title) does not.
    assert match_score(template, _header(2)) < 0.5
    # A flat frame (loading screen) has nothing to correlate.
    assert match_score(template, np.zeros_like(shop)) == 0.0


def test_template_round_trip(tmp_path: Path) -> None:
    shop = _header(3)
    path = tmp_path / "nested" / "template.png"
    saved = save_template(path, shop)
    loaded = load_template(path)
    assert loaded is not None
    np.testing.assert_allclose(saved.signature, loaded.signature, atol=1e-3)
    assert load_template(tmp_path / "missing.png") is None
    (tmp_path / "broken.png").write_bytes(b"not an image")
    assert load_template(tmp_path / "broken.png") is None


def test_state_debounces_single_noisy_frames() -> None:
    state = ShopMenuState(open_after=2, close_after=3)
    assert not state.observe(True)
    assert not state.observe(False)  # one stray match does not open
    assert not state.observe(True)
    assert state.observe(True) and state.is_open
    assert not state.observe(False)
    assert not state.observe(False)
    assert not state.observe(True)  # one good frame keeps it open
    assert not state.observe(False) and not state.observe(False)
    assert state.observe(False) and not state.is_open
    state.observe(True)
    state.observe(True)
    assert state.reset() is True and not state.is_open
    assert state.reset() is False


def test_header_region_follows_the_16_9_game_client() -> None:
    assert supports_automatic_region(REGION_KEY)
    assert automatic_region(REGION_KEY, QRect(0, 0, 2560, 1440)) == QRect(52, 28, 400, 118)
    assert automatic_region(REGION_KEY, QRect(100, 50, 1920, 1080)) == QRect(139, 71, 300, 88)


# -- plugin -------------------------------------------------------------------------------------


class _Maps(MapRecognitionApi):
    def __init__(self, earth_shifting: int | None) -> None:
        self.value = earth_shifting

    def ready(self) -> bool:
        return True

    def earth_shifting(self) -> int | None:
        return self.value


@pytest.fixture
def setup(store: ConfigStore, qapp: QApplication, tmp_path: Path):
    fakes = FeatureServices(store, tmp_path)
    backend = FakeBackend()
    config = store.bind(AppConfig, "app")
    monitor = GameWindowMonitor(backend, fakes.events)
    overlays = OverlayManager(backend, config, monitor)
    fakes.services.register(OverlayManager, overlays)
    fakes.services.register(ForegroundPolicy, overlays.foreground)
    fakes.region.regions[REGION_KEY] = QRect(_HEADER)
    plugin = ShopGuidePlugin(fakes.context("shop_guide", _ROOT))
    plugin.on_load()
    yield plugin, fakes
    if plugin.deep_night is not None:
        plugin.ctx.release()
        plugin.on_deactivate()
    for window in overlays.windows():
        window.dispose()


def _visible(plugin: ShopGuidePlugin) -> tuple[bool, bool]:
    assert plugin.deep_night is not None and plugin.great_hollow is not None
    return plugin.deep_night.isVisible(), plugin.great_hollow.isVisible()


def _feed(plugin: ShopGuidePlugin, fakes: FeatureServices, header: np.ndarray, frames: int = 3) -> None:
    for _ in range(frames):
        fakes.events.publish(_frame(header))


def test_activation_loads_both_charts_registers_unbound_hotkeys_and_stream(setup) -> None:
    plugin, fakes = setup
    plugin.on_activate()
    assert plugin.deep_night.image_loaded and plugin.great_hollow.image_loaded
    assert fakes.capture.streams == {"shop_guide"}
    hotkeys = fakes.services.require(HotkeyApi)
    for action in ("shop_guide.record_template", "shop_guide.toggle", "shop_guide.calibrate_region"):
        assert hotkeys.binding(action, HotkeyBinding(None)) == HotkeyBinding(None)
    assert _visible(plugin) == (False, False)
    plugin.ctx.release()
    plugin.on_deactivate()
    assert fakes.capture.streams == set()


def test_charts_follow_the_shop_menu_and_great_hollow_needs_the_seed_finder(setup) -> None:
    plugin, fakes = setup
    plugin.on_activate()
    shop, other = _header(10), _header(11)

    # Nothing is recognized before the shop menu has been recorded.
    _feed(plugin, fakes, shop)
    assert _visible(plugin) == (False, False)
    assert "尚未录制" in plugin.status_text()

    fakes.capture.frame = _frame(shop)
    plugin.record_template()
    assert template_path().is_file()
    assert "录制成功" in plugin.status_text()

    _feed(plugin, fakes, shop)
    assert plugin.shop_open and _visible(plugin) == (True, False)

    # The seed finder recognizes the Great Hollow: its chart joins while the shop is open.
    fakes.events.publish(MapTerrainChanged(GREAT_HOLLOW))
    assert _visible(plugin) == (True, True)

    _feed(plugin, fakes, other)
    assert not plugin.shop_open and _visible(plugin) == (False, False)
    _feed(plugin, fakes, shop)
    assert _visible(plugin) == (True, True)

    # Another map (or a new expedition) hides the Great Hollow chart again.
    fakes.events.publish(MapTerrainChanged(1))
    assert _visible(plugin) == (True, False)
    fakes.events.publish(MapTerrainChanged(None))
    assert _visible(plugin) == (True, False)

    # Closing the game forgets everything.
    fakes.events.publish(MapTerrainChanged(GREAT_HOLLOW))
    fakes.events.publish(GameWindowChanged(False))
    assert not plugin.shop_open and not plugin.is_great_hollow
    assert _visible(plugin) == (False, False)


def test_switches_threshold_and_auto_detect(setup) -> None:
    plugin, fakes = setup
    plugin.on_activate()
    shop = _header(20)
    fakes.capture.frame = _frame(shop)
    plugin.record_template()
    fakes.events.publish(MapTerrainChanged(GREAT_HOLLOW))
    _feed(plugin, fakes, shop)
    assert _visible(plugin) == (True, True)

    plugin.config.show_great_hollow.set(False)
    assert _visible(plugin) == (True, False)
    plugin.config.show_deep_night.set(False)
    assert _visible(plugin) == (False, False)
    plugin.config.show_deep_night.set(True)
    plugin.config.show_great_hollow.set(True)

    plugin.config.auto_detect.set(False)
    assert _visible(plugin) == (False, False)
    _feed(plugin, fakes, shop)
    assert _visible(plugin) == (False, False)
    plugin.config.auto_detect.set(True)

    # A similar but different header: the threshold decides.
    variant = shop.copy()
    variant[:, 120:] = 24  # same icon, different (shorter) title
    _feed(plugin, fakes, _header(99))
    assert not plugin.shop_open
    score = match_score(header_signature(shop), variant)
    assert 0.3 < score < 0.99
    plugin.config.match_threshold.set(min(99, int(score * 100) + 1))
    _feed(plugin, fakes, variant, frames=5)
    assert not plugin.shop_open
    plugin.config.match_threshold.set(max(30, int(score * 100) - 1))
    _feed(plugin, fakes, variant)
    assert plugin.shop_open


def test_manual_toggle_and_preview_work_without_recognition(setup) -> None:
    plugin, _fakes = setup
    plugin.on_activate()
    plugin.toggle_pinned()
    assert _visible(plugin) == (True, False)
    plugin.is_great_hollow = True
    plugin._refresh()
    assert _visible(plugin) == (True, True)
    plugin.toggle_pinned()
    assert _visible(plugin) == (False, False)

    plugin.is_great_hollow = False
    plugin.toggle_preview()
    assert _visible(plugin) == (True, True)
    plugin.toggle_preview()
    assert _visible(plugin) == (False, False)


def test_initial_great_hollow_comes_from_the_map_service(setup) -> None:
    plugin, fakes = setup
    fakes.services.register(MapRecognitionApi, _Maps(GREAT_HOLLOW))
    plugin.on_activate()
    assert plugin.is_great_hollow
    assert "大空洞" in plugin.status_text()


def test_recording_without_game_frame_or_region_reports_failure(setup) -> None:
    plugin, fakes = setup
    plugin.on_activate()
    fakes.capture.frame = None
    plugin.record_template()
    assert plugin.template is None and "未取得游戏画面" in plugin.status_text()
    fakes.region.regions.clear()
    plugin.record_template()
    assert "未找到游戏窗口" in plugin.status_text()


def test_calibration_records_the_newly_boxed_header(setup) -> None:
    plugin, fakes = setup
    plugin.on_activate()
    shop = _header(30)
    fakes.capture.frame = _frame(shop)
    plugin.calibrate()
    assert fakes.region.requests[-1][0] == REGION_KEY
    assert plugin.template is not None


def test_countdown_recording(setup, monkeypatch: pytest.MonkeyPatch) -> None:
    plugin, fakes = setup
    plugin.on_activate()
    fakes.capture.frame = _frame(_header(40))
    plugin.schedule_record()
    assert plugin._record_timer.isActive()
    assert "5" in plugin.status_text()
    for _ in range(shop_plugin.RECORD_DELAY_SECONDS):
        plugin._tick_record_countdown()
    assert not plugin._record_timer.isActive()
    assert plugin.template is not None


def test_settings_widget_and_reset(setup) -> None:
    plugin, fakes = setup
    widget = plugin.create_settings_widget(None)
    hotkeys = fakes.services.require(HotkeyApi)
    binding = HotkeyBinding(None)
    plugin.config.match_threshold.set(50)
    plugin.reset_settings()
    assert plugin.config.match_threshold.value == 80
    assert REGION_KEY not in fakes.region.regions
    assert hotkeys.binding("shop_guide.toggle", binding) == binding
    widget.deleteLater()
