"""Shop guide: reference charts that appear only while the merchant's shop menu is open.

* The Deep of Night shop chart is shown whenever the shop menu is recognized.
* The Great Hollow golden-weapon chart is shown only when, in addition, the map recognition (seed finder)
  identified the current expedition's Shifting Earth as the Great Hollow.

The shop menu is recognized from its top-left header (menu icon and title), compared with a template the
user records once from their own game; see :mod:`.detector`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PyQt6.QtCore import QRect, QTimer, pyqtSignal
from PyQt6.QtGui import QHideEvent, QShowEvent
from PyQt6.QtWidgets import QWidget
from qfluentwidgets import FluentIcon, PushSettingCard, SettingCard

from nightreign_overlay.core.debug import DebugImageApi
from nightreign_overlay.core.game_window import GameWindowChanged
from nightreign_overlay.core.paths import user_data_dir
from nightreign_overlay.plugin import Plugin, PluginKind, PluginManifest
from nightreign_overlay.plugins.capture.api import CaptureApi, FrameCaptured, crop_rgb
from nightreign_overlay.plugins.input.api import HotkeyApi, HotkeyBinding
from nightreign_overlay.plugins.map_detect.api import GREAT_HOLLOW, MapRecognitionApi, MapTerrainChanged
from nightreign_overlay.plugins.region.api import RegionApi, RegionStatus
from nightreign_overlay.plugins.shop_guide.config import ShopGuideConfig
from nightreign_overlay.plugins.shop_guide.detector import (
    ShopMenuState,
    load_template,
    match_score,
    save_template,
)
from nightreign_overlay.plugins.shop_guide.overlay import ChartOverlay
from nightreign_overlay.ui.components import (
    ConfigRangeCard,
    ConfigSwitchCard,
    HotkeySettingCard,
    OverlaySettingSection,
    SettingSection,
    SettingsPanel,
)
from nightreign_overlay.ui.overlay import OverlayConfig, OverlayManager

REGION_KEY = "shop_guide.header_region"
_REGION_COLOR = "#b8913a"
RECORD = "shop_guide.record_template"
TOGGLE = "shop_guide.toggle"
CALIBRATE_REGION = "shop_guide.calibrate_region"
_HOTKEYS = (RECORD, TOGGLE, CALIBRATE_REGION)
DEEP_NIGHT_IMAGE = ("images", "deep_night_shop.jpg")
GREAT_HOLLOW_IMAGE = ("images", "great_hollow_gold_shop.png")
#: Time to switch back to the game after clicking "record" in the settings page.
RECORD_DELAY_SECONDS = 5
#: Smallest header crop worth correlating (protects against a collapsed region).
_MIN_REGION_SIDE = 8


def template_path() -> Path:
    return user_data_dir() / "shop_guide" / "shop_menu_header.png"


class _StatusCard(SettingCard):
    """Live status: template, latest match score, shop state and Great Hollow; polled while visible."""

    def __init__(self, plugin: ShopGuidePlugin, parent: QWidget | None = None) -> None:
        super().__init__(FluentIcon.INFO, plugin.ctx.tr("settings.status.title"), " ", parent)
        self._plugin = plugin
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.refresh)
        plugin.statusChanged.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self.setContent(self._plugin.status_text())

    def showEvent(self, event: QShowEvent | None) -> None:
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event: QHideEvent | None) -> None:
        super().hideEvent(event)
        self._timer.stop()


class ShopGuidePlugin(Plugin):
    manifest = PluginManifest(
        id="shop_guide",
        kind=PluginKind.FEATURE,
        icon="SHOPPING_CART",
        requires=("capture", "input", "region"),
        optional=("map_detect",),
        order=35,
    )
    #: Something shown in the settings status changed (template, shop state, Great Hollow, preview).
    statusChanged = pyqtSignal()

    def on_load(self) -> None:
        self.config = self.ctx.config(ShopGuideConfig)
        self.deep_night_window = self.ctx.config(OverlayConfig, "deep_night_window")
        self.great_hollow_window = self.ctx.config(OverlayConfig, "great_hollow_window")
        self.deep_night: ChartOverlay | None = None
        self.great_hollow: ChartOverlay | None = None
        self.state = ShopMenuState()
        self.template: np.ndarray | None = load_template(template_path())
        self.is_great_hollow = False
        self.pinned = False
        self.preview = False
        self.last_score: float | None = None
        self._calibrating = False
        self._message: str | None = None
        self._countdown = 0
        self._record_timer = QTimer(self)
        self._record_timer.setInterval(1000)
        self._record_timer.timeout.connect(self._tick_record_countdown)

    # -- lifecycle ----------------------------------------------------------------------------

    def on_activate(self) -> None:
        manager = self.ctx.services.require(OverlayManager)
        self.deep_night = ChartOverlay(
            manager,
            self.deep_night_window,
            self.ctx.tr("overlay.deep_night"),
            self.ctx.resource(*DEEP_NIGHT_IMAGE),
            fit="height",
            fraction=0.85,
            anchor="right",
        )
        self.ctx.on_cleanup(self.deep_night.dispose)
        self.great_hollow = ChartOverlay(
            manager,
            self.great_hollow_window,
            self.ctx.tr("overlay.great_hollow"),
            self.ctx.resource(*GREAT_HOLLOW_IMAGE),
            fit="width",
            fraction=0.5,
            anchor="left",
        )
        self.ctx.on_cleanup(self.great_hollow.dispose)
        for overlay in (self.deep_night, self.great_hollow):
            if not overlay.image_loaded:
                self.ctx.log.error("Shop chart image is missing: %s", overlay.windowTitle())

        maps = self.ctx.services.get(MapRecognitionApi)
        self.is_great_hollow = maps is not None and maps.earth_shifting() == GREAT_HOLLOW
        self.state.reset()
        self.ctx.subscribe(FrameCaptured, self._on_frame)
        self.ctx.subscribe(MapTerrainChanged, self._on_terrain)
        self.ctx.subscribe(GameWindowChanged, self._on_game_window)
        self._watch_config()

        hotkeys = self.ctx.services.require(HotkeyApi)
        callbacks = {
            RECORD: self.record_template,
            TOGGLE: self.toggle_pinned,
            CALIBRATE_REGION: self.calibrate,
        }
        for action in _HOTKEYS:
            hotkeys.register(action, HotkeyBinding(None), callbacks[action])
            self.ctx.on_cleanup(lambda action=action: hotkeys.unregister(action))

        capture = self.ctx.services.require(CaptureApi)
        capture.acquire_stream(self.id)
        self.ctx.on_cleanup(lambda: capture.release_stream(self.id))
        self.ctx.on_cleanup(self._record_timer.stop)
        self.ctx.log.info(
            "Shop guide enabled: template=%s, great_hollow=%s",
            self.template is not None,
            self.is_great_hollow,
        )
        self._refresh()

    def on_deactivate(self) -> None:
        self.state.reset()
        self.pinned = self.preview = False
        self.is_great_hollow = False
        self.last_score = None
        self._countdown = 0
        self.deep_night = self.great_hollow = None
        self.statusChanged.emit()

    def _watch_config(self) -> None:
        def on_change(_value: Any) -> None:
            self._refresh()

        def on_auto(enabled: bool) -> None:
            if not enabled:
                self.state.reset()
            self._refresh()

        items = (self.config.show_deep_night, self.config.show_great_hollow)
        for item in items:
            item.valueChanged.connect(on_change)
            self.ctx.on_cleanup(lambda item=item: item.valueChanged.disconnect(on_change))
        self.config.auto_detect.valueChanged.connect(on_auto)
        self.ctx.on_cleanup(lambda: self.config.auto_detect.valueChanged.disconnect(on_auto))

    # -- recognition --------------------------------------------------------------------------

    def _on_frame(self, event: FrameCaptured) -> None:
        if not self.config.auto_detect.value or self._calibrating or self.template is None:
            return
        region = self.ctx.services.require(RegionApi).region(REGION_KEY)
        if region is None:
            if self.state.reset():
                self._refresh()
            return
        crop = crop_rgb(event.image, region)
        if crop is None or min(crop.shape[:2]) < _MIN_REGION_SIDE:
            return
        score = match_score(self.template, crop)
        self.last_score = score
        if self.state.observe(score >= self.config.match_threshold.value / 100):
            self.ctx.log.info(
                "Shop menu %s (score %.3f)", "opened" if self.state.is_open else "closed", score
            )
            if self.state.is_open and (debug := self.ctx.services.get(DebugImageApi)) is not None:
                debug.save(
                    "shop_guide_header", crop, {"score": score, "region": region}, cooldown_seconds=600
                )
            self._refresh()

    def _on_terrain(self, event: MapTerrainChanged) -> None:
        great_hollow = event.earth_shifting == GREAT_HOLLOW
        if great_hollow != self.is_great_hollow:
            self.is_great_hollow = great_hollow
            self.ctx.log.info("Great Hollow recognized: %s", great_hollow)
            self._refresh()

    def _on_game_window(self, event: GameWindowChanged) -> None:
        # Everything is per game session: start over when the game launches or closes.
        self.state.reset()
        self.pinned = False
        self.last_score = None
        if not event.open:
            self.is_great_hollow = False
        self._refresh()

    # -- display ------------------------------------------------------------------------------

    @property
    def shop_open(self) -> bool:
        return self.state.is_open or self.pinned

    def chart_visibility(self) -> tuple[bool, bool]:
        """(Deep of Night chart, Great Hollow chart) visibility under the current state."""
        if self.preview:
            return True, True
        deep_night = self.shop_open and self.config.show_deep_night.value
        great_hollow = self.shop_open and self.is_great_hollow and self.config.show_great_hollow.value
        return deep_night, great_hollow

    def _refresh(self) -> None:
        for overlay, visible in zip(
            (self.deep_night, self.great_hollow), self.chart_visibility(), strict=True
        ):
            if overlay is None:
                continue
            if visible:
                overlay.show_overlay()
            else:
                overlay.hide_overlay()
        self.statusChanged.emit()

    def toggle_pinned(self) -> None:
        """Show / hide the charts by hand, independent of recognition (also a fallback without template)."""
        self.pinned = not self.pinned
        self.ctx.log.info("Shop charts pinned: %s", self.pinned)
        self._refresh()

    def toggle_preview(self) -> None:
        self.preview = not self.preview
        self._refresh()

    # -- template -----------------------------------------------------------------------------

    def schedule_record(self) -> None:
        """Record after a countdown, giving time to switch from the settings page back to the game."""
        self._countdown = RECORD_DELAY_SECONDS
        self._message = None
        self._record_timer.start()
        self.statusChanged.emit()

    def _tick_record_countdown(self) -> None:
        self._countdown -= 1
        if self._countdown <= 0:
            self._record_timer.stop()
            self._countdown = 0
            self.record_template()
        else:
            self.statusChanged.emit()

    def record_template(self) -> None:
        """Take the current header as the "shop menu open" reference. Run it with the shop menu open."""
        capture = self.ctx.services.get(CaptureApi)
        regions = self.ctx.services.get(RegionApi)
        region = regions.region(REGION_KEY) if regions is not None else None
        if capture is None or region is None:
            self.ctx.log.warning("Cannot record the shop menu: no game window / header region")
            self._set_message("status.failed_region")
            return
        region = QRect(region)
        capture.request_frame(lambda frame: self._on_record_frame(frame, region))

    def _on_record_frame(self, frame: FrameCaptured | None, region: QRect) -> None:
        crop = crop_rgb(frame.image, region) if frame is not None else None
        if crop is None or min(crop.shape[:2]) < _MIN_REGION_SIDE:
            self.ctx.log.warning("Cannot record the shop menu: no game frame")
            self._set_message("status.failed_frame")
            return
        try:
            self.template = save_template(template_path(), crop)
        except OSError:
            self.ctx.log.exception("Saving the shop menu template failed")
            self._set_message("status.failed_frame")
            return
        self.state.reset()
        self.last_score = None
        self.ctx.log.info("Shop menu template recorded from %s", list(region.getRect()))
        self._set_message("status.recorded")
        self._refresh()

    def calibrate(self) -> None:
        """Box the header manually, then record it right away (the shop is open while calibrating)."""
        if self._calibrating:
            return
        self._calibrating = True
        try:
            rect = self.ctx.services.require(RegionApi).request_region(
                REGION_KEY, self.ctx.tr("settings.region.annotate"), _REGION_COLOR
            )
        finally:
            self._calibrating = False
        if rect is not None:
            self.record_template()

    def _set_message(self, key: str | None) -> None:
        self._message = key
        self.statusChanged.emit()

    def status_text(self) -> str:
        tr = self.ctx.tr
        if self._countdown > 0:
            return tr("status.scheduled", seconds=self._countdown)
        parts = [tr(self._message)] if self._message else []
        if self.template is None:
            parts.append(tr("status.no_template"))
        else:
            if self.last_score is not None:
                parts.append(tr("status.score", score=round(self.last_score * 100)))
            parts.append(tr("status.open") if self.state.is_open else tr("status.closed"))
        parts.append(tr("status.hollow_yes") if self.is_great_hollow else tr("status.hollow_no"))
        return " · ".join(parts)

    # -- settings -----------------------------------------------------------------------------

    def create_settings_widget(self, parent: QWidget) -> QWidget:
        tr = self.ctx.tr
        panel = SettingsPanel(parent)
        hotkeys = self.ctx.services.require(HotkeyApi)

        basic = SettingSection(tr("settings.basic.title"))
        preview_card = PushSettingCard(
            tr("settings.preview.start"),
            FluentIcon.VIEW,
            tr("settings.preview.title"),
            tr("settings.preview.content"),
        )

        def on_preview() -> None:
            self.toggle_preview()
            preview_card.button.setText(
                tr("settings.preview.stop" if self.preview else "settings.preview.start")
            )

        preview_card.clicked.connect(on_preview)
        basic.addCards(
            ConfigSwitchCard(
                self.config.auto_detect,
                FluentIcon.CAMERA,
                tr("settings.auto.title"),
                tr("settings.auto.content"),
            ),
            HotkeySettingCard(
                hotkeys,
                RECORD,
                HotkeyBinding(None),
                FluentIcon.SAVE,
                tr("settings.record.title"),
                tr("settings.record.content", seconds=RECORD_DELAY_SECONDS),
                actions=[(tr("settings.record.button", seconds=RECORD_DELAY_SECONDS), self.schedule_record)],
            ),
            _StatusCard(self),
            HotkeySettingCard(
                hotkeys,
                CALIBRATE_REGION,
                HotkeyBinding(None),
                FluentIcon.SYNC,
                tr("settings.region.title"),
                tr("settings.region.content"),
                actions=[(tr("settings.region.button"), self.calibrate)],
                accessories=[RegionStatus(self.ctx.services, REGION_KEY, _REGION_COLOR)],
            ),
            HotkeySettingCard(
                hotkeys,
                TOGGLE,
                HotkeyBinding(None),
                FluentIcon.PIN,
                tr("settings.toggle.title"),
                tr("settings.toggle.content"),
                actions=[(tr("settings.toggle.button"), self.toggle_pinned)],
            ),
            preview_card,
        )
        charts = SettingSection(tr("settings.charts.title"))
        charts.addCards(
            ConfigSwitchCard(
                self.config.show_deep_night,
                FluentIcon.SHOPPING_CART,
                tr("settings.show_deep_night.title"),
                tr("settings.show_deep_night.content"),
            ),
            ConfigSwitchCard(
                self.config.show_great_hollow,
                FluentIcon.GLOBE,
                tr("settings.show_great_hollow.title"),
                tr("settings.show_great_hollow.content"),
            ),
        )
        advanced = SettingSection(tr("settings.advanced.title"))
        advanced.addCards(
            ConfigRangeCard(
                self.config.match_threshold,
                FluentIcon.DEVELOPER_TOOLS,
                tr("settings.match_threshold.title"),
                tr("settings.match_threshold.content"),
                formatter=lambda value: f"{value}%",
            )
        )
        panel.addSection(basic)
        panel.addSection(charts)
        panel.addSection(OverlaySettingSection(self.deep_night_window, tr("settings.deep_night_window")))
        panel.addSection(OverlaySettingSection(self.great_hollow_window, tr("settings.great_hollow_window")))
        panel.addSection(advanced)
        return panel

    def reset_settings(self) -> None:
        super().reset_settings()
        hotkeys = self.ctx.services.require(HotkeyApi)
        for action in _HOTKEYS:
            hotkeys.set_binding(action, HotkeyBinding(None))
        if (regions := self.ctx.services.get(RegionApi)) is not None:
            regions.clear_region(REGION_KEY)
        self.ctx.log.info("Settings reset to defaults.")
