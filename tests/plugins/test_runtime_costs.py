"""Steady-state cost reductions: one-pass crops, skipped impossible template matches, idle timers that stop.

Each test pins the behaviour the optimization must preserve (same pixels, same decisions) and the reduced
work (no wake-ups while idle).
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PyQt6.QtCore import QPoint, QRect, QSize
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from nightreign_overlay.core.app_config import AppConfig
from nightreign_overlay.core.config import BoolOption, ConfigGroup, ConfigStore
from nightreign_overlay.core.debug import DebugImageService
from nightreign_overlay.core.events import EventBus
from nightreign_overlay.core.game_window import GameWindowMonitor
from nightreign_overlay.plugins.art_timer import plugin as art_plugin
from nightreign_overlay.plugins.art_timer.plugin import ArtTimerPlugin
from nightreign_overlay.plugins.capture.api import crop_rgb
from nightreign_overlay.plugins.day_timer import detector as day_detector
from nightreign_overlay.plugins.hp_marker.config import HpMarkerConfig
from nightreign_overlay.plugins.hp_marker.overlay import HpMarkerOverlay
from nightreign_overlay.plugins.hud.api import HudTimerBar
from nightreign_overlay.plugins.map_detect.overlay import MapInfoOverlay, MapOverlayState
from nightreign_overlay.plugins.rain_timer import plugin as rain_plugin
from nightreign_overlay.plugins.rain_timer.plugin import RainTimerPlugin
from nightreign_overlay.ui.overlay import OverlayConfig, OverlayManager
from tests.plugins.test_day_timer import _timer_plugin
from tests.support.feature_fakes import FakeHud, FeatureServices
from tests.support.platform import FakeBackend
from tests.support.qt import process_events

# -- crops --------------------------------------------------------------------------------------


def _reference_crop(frame: QImage, region: QRect | None) -> np.ndarray | None:
    """The previous implementation: Qt copy, Qt conversion, numpy copy."""
    region = frame.rect() if region is None else region.translated(-frame.offset()).intersected(frame.rect())
    if region.isEmpty():
        return None
    crop = frame.copy(region).convertToFormat(QImage.Format.Format_RGB888)
    ptr = crop.bits()
    ptr.setsize(crop.sizeInBytes())
    rows = np.frombuffer(ptr, np.uint8).reshape(crop.height(), crop.bytesPerLine())
    return rows[:, : crop.width() * 3].reshape(crop.height(), crop.width(), 3).copy()


@pytest.mark.parametrize(
    ("image_format", "channels"),
    [
        (QImage.Format.Format_RGB32, 4),
        (QImage.Format.Format_BGR888, 3),
        (QImage.Format.Format_RGB888, 3),
        (QImage.Format.Format_ARGB32, 4),  # not read in place: falls back to Qt
    ],
)
def test_direct_crop_matches_the_qt_conversion_exactly(qapp, image_format, channels) -> None:
    rng = np.random.default_rng(7)
    for width, height in ((257, 61), (403, 211), (3, 2)):  # 403x211: strip-wise conversion
        stride = (width * channels + 3) // 4 * 4  # odd widths get padded scanlines
        data = rng.integers(0, 256, (height, stride), dtype=np.uint8)
        if image_format == QImage.Format.Format_RGB32:
            data.reshape(height, width, 4)[..., 3] = 255
        frame = QImage(data.tobytes(), width, height, stride, image_format).copy()
        frame.setOffset(QPoint(-40, 15))  # e.g. a monitor left of the primary one
        regions = [None, QRect(-60, 0, 30, 30)]  # whole frame, and fully outside
        for _ in range(30):
            regions.append(
                QRect(
                    int(rng.integers(-50, width)),
                    int(rng.integers(0, height + 20)),
                    int(rng.integers(1, width + 20)),
                    int(rng.integers(1, height + 10)),
                )
            )
        for region in regions:
            expected, actual = _reference_crop(frame, region), crop_rgb(frame, region)
            assert (expected is None) == (actual is None)
            if expected is not None:
                assert actual.flags.c_contiguous and actual.dtype == np.uint8
                np.testing.assert_array_equal(actual, expected)


# -- DAY template matching ----------------------------------------------------------------------


def test_score_bound_never_exceeds_the_real_score() -> None:
    rng = np.random.default_rng(11)
    for _ in range(300):
        template = cv2.resize(
            (rng.random((30, 60)) > 0.6).astype(np.uint8) * 255, None, fx=rng.uniform(0.8, 1.2), fy=1.0
        )
        image = (rng.random((30, 120)) > rng.uniform(0.7, 0.999)).astype(np.uint8) * 255
        if template.shape[1] > image.shape[1]:
            continue
        real = cv2.minMaxLoc(cv2.matchTemplate(image, template, cv2.TM_SQDIFF_NORMED))[0]
        bound = day_detector.score_lower_bound(
            255.0**2 * cv2.countNonZero(image), float(np.square(template, dtype=np.float64).sum())
        )
        assert bound <= real + 1e-5
    assert day_detector.score_lower_bound(0.0, 10.0) == 1.0  # nothing white: OpenCV reports 1 as well
    assert day_detector.score_lower_bound(10.0, 10.0) == 0.0  # enough energy: no conclusion


def test_skipping_impossible_scales_keeps_every_decision() -> None:
    templates = day_detector.DayDetector(Path(day_detector.__file__).parent / "templates")
    loaded = templates._templates_for("eng")
    assert loaded is not None
    rng = np.random.default_rng(3)
    cases = [np.zeros((30, 160), np.uint8), np.full((30, 160), 255, np.uint8)]
    cases += [(rng.random((30, 160)) > p).astype(np.uint8) * 255 for p in (0.5, 0.9, 0.98, 0.999)]
    # The real DAY II label, as it appears in the frame, must still match.
    label = loaded.scaled_masks[1][len(day_detector._SCALES) // 2]
    padded = np.zeros((30, 160), np.uint8)
    padded[: label.shape[0], 10 : 10 + label.shape[1]] = label
    cases.append(padded)
    for mask in cases:
        for masks, energies in zip(loaded.scaled_masks, loaded.energies, strict=True):
            exact = day_detector._match_mask(mask, masks)
            for threshold in (0.3, 0.6, 0.8, 1.0):
                bounded = day_detector._match_mask(mask, masks, energies, threshold)
                assert (exact < threshold) == (bounded < threshold)
                if exact < threshold:
                    assert bounded == pytest.approx(exact, abs=1e-6)
    assert day_detector._match_mask(padded, loaded.scaled_masks[1], loaded.energies[1], 0.8) < 0.8


# -- debug images -------------------------------------------------------------------------------


class _Switch(ConfigGroup):
    enabled = BoolOption(True)


def test_debug_due_follows_the_save_cooldown(store: ConfigStore, qapp: QApplication) -> None:
    switch = store.bind(_Switch, "debug")
    service = DebugImageService(switch.enabled)
    try:
        assert service.due("day", 600)
        assert service.save("day", np.zeros((4, 4, 3), np.uint8), cooldown_seconds=600)
        assert not service.due("day", 600)
        assert service.due("day", 0) and service.due("other", 600)
        switch.enabled.set(False)
        assert not service.due("other", 600)
    finally:
        service.close()


# -- idle timers --------------------------------------------------------------------------------


@pytest.fixture
def overlays(store: ConfigStore, qapp: QApplication):
    backend = FakeBackend()
    manager = OverlayManager(backend, store.bind(AppConfig, "app"), GameWindowMonitor(backend, EventBus()))
    yield manager
    for window in manager.windows():
        window.dispose()
    process_events()


def test_hidden_settled_map_overlay_stops_ticking(store: ConfigStore, overlays: OverlayManager) -> None:
    overlay = MapInfoOverlay(overlays, store.bind(OverlayConfig, "map"), lambda key, **_: key)
    overlay.update_ui_state(MapOverlayState(opacity=0.0))
    overlay._tick()
    assert not overlay.isVisible() and not overlay._timer.isActive()

    overlay.update_ui_state(MapOverlayState(opacity=1.0))  # the map opened: fade in
    assert overlay._timer.isActive()
    for _ in range(20):
        overlay._tick()
    assert overlay.isVisible() and overlay._timer.isActive()  # visible: labels keep updating

    overlay.set_user_hidden(True)
    overlay._tick()
    assert not overlay._timer.isActive()
    overlay.set_user_hidden(False)
    assert overlay._timer.isActive()

    keep = [True]
    overlay.keep_ticking_while(lambda: keep[0])  # e.g. the control bar over the manual filter
    overlay.set_suppressed(True)
    overlay._tick()
    assert overlay._timer.isActive()
    keep[0] = False
    overlay._tick()
    assert not overlay._timer.isActive()


def test_hp_marker_follows_settings_without_polling(store: ConfigStore, overlays: OverlayManager) -> None:
    config = store.bind(HpMarkerConfig, "hp")
    overlay = HpMarkerOverlay(overlays, store.bind(OverlayConfig, "hp.window"), config, "hp")
    assert not overlay._timer.isActive()  # nothing to follow before an HP bar is found
    overlay.set_hp_region(QRect(100, 100, 400, 10))
    assert overlay._timer.isActive() and overlay._timer.interval() >= 1000
    before = overlay.height()
    config.line_height.set(config.line_height.value * 2)  # applied at once, not on the next poll
    assert overlay.height() > before
    overlay.hide_overlay()
    assert not overlay._timer.isActive()
    overlay.dispose()


def test_day_clock_runs_only_while_counting(store, qapp, tmp_path, monkeypatch) -> None:
    plugin, _clock = _timer_plugin(store, tmp_path, monkeypatch)
    plugin._create_hud(FakeHud())  # as on activation
    plugin._clock.start()
    plugin._update_timer()
    assert not plugin._clock.isActive()
    plugin._start_day(1)
    assert plugin._clock.isActive()
    plugin.day = None
    plugin._update_timer()
    assert not plugin._clock.isActive()
    plugin.ctx.release()


def test_rain_clock_runs_only_during_the_countdown(store, qapp, tmp_path, monkeypatch) -> None:
    fakes = FeatureServices(store, tmp_path)
    plugin = RainTimerPlugin(fakes.context("rain_timer", Path(rain_plugin.__file__).parent))
    plugin.on_load()
    clock = [1000.0]
    monkeypatch.setattr(rain_plugin.time, "monotonic", lambda: clock[0])
    plugin._hud = HudTimerBar("#f766ba")
    plugin._update_timer()
    assert not plugin._clock.isActive()
    plugin._start()
    assert plugin._clock.isActive()
    clock[0] += plugin.config.duration_seconds.value + 1  # ran out: the bar stays empty until rain ends
    plugin._update_timer()
    assert not plugin._clock.isActive()
    plugin._stop()
    plugin._start()
    assert plugin._clock.isActive()
    plugin._stop()
    assert not plugin._clock.isActive()


def test_art_clock_runs_only_while_an_effect_is_counted(store, qapp, tmp_path, monkeypatch) -> None:
    fakes = FeatureServices(store, tmp_path)
    plugin = ArtTimerPlugin(fakes.context("art_timer", Path(art_plugin.__file__).parent))
    plugin.on_load()
    clock = [1000.0]
    monkeypatch.setattr(art_plugin.time, "monotonic", lambda: clock[0])
    plugin._hud = HudTimerBar("#ffffff")
    plugin._update_timer()
    assert not plugin._clock.isActive()
    art_type = next(iter(art_plugin._ART_INFO))
    plugin._art_type, plugin._art_started = art_type, clock[0]
    plugin._update_timer()
    assert plugin._clock.isActive()
    info = art_plugin._ART_INFO[art_type]
    clock[0] += info.delay + info.duration + 1
    plugin._update_timer()
    assert not plugin._clock.isActive()
    plugin._undertaker_started = clock[0]
    plugin._update_timer()
    assert plugin._clock.isActive()


def test_game_window_is_polled_less_often_while_closed(qapp) -> None:
    backend = FakeBackend()
    monitor = GameWindowMonitor(backend, EventBus())
    backend.game_open = False
    monitor._poll()
    assert monitor._timer.interval() == GameWindowMonitor.CLOSED_POLL_INTERVAL_MS
    backend.game_open = True
    monitor._poll()
    assert monitor._timer.interval() == GameWindowMonitor.POLL_INTERVAL_MS


def test_crosshair_searches_slowly_without_a_game_window(store: ConfigStore, overlays) -> None:
    from nightreign_overlay.plugins.crosshair.config import CrosshairConfig
    from nightreign_overlay.plugins.crosshair.overlay import CrosshairOverlay
    from tests.support.feature_fakes import FakeCapture

    class Capture(FakeCapture):
        rect: QRect | None = None

        def game_client_rect(self) -> QRect | None:
            return self.rect

    capture = Capture()
    config = store.bind(CrosshairConfig, "crosshair")
    config.enabled.set(True)
    overlay = CrosshairOverlay(overlays, capture, config, "crosshair")
    assert overlay._timer.interval() == 1000 and overlay._timer.isActive()
    capture.rect = QRect(0, 0, 400, 300)  # on the offscreen test screen
    overlay._follow_game()
    assert overlay._timer.interval() == 100
    assert overlay.size() == QSize(config.size.value, config.size.value)
