"""Quick on/off switches for features that are often toggled mid-session.

The seed finder (map recognition) and the storm timer (circle countdown) can be switched from:

* the tray menu and every overlay's right-click menu (checkable items);
* global shortcuts ``app.toggle.<plugin_id>``, unbound by default and set in General settings;
* the "Quick toggles" switches in General settings.

The storm timer toggle enables / disables the plugin (:meth:`PluginManager.set_enabled`). The seed finder
toggle only shows / hides the map information overlay through ``MapOverlayToggleApi``: recognition keeps
running, so the shop guide still learns when the map is the Great Hollow. Without that service (the map
plugin is disabled), turning the seed finder on enables the plugin. The home page switch still disables
a plugin completely.
"""

from __future__ import annotations

from PyQt6.QtCore import QObject, QSignalBlocker, QTimer, pyqtSignal
from PyQt6.QtGui import QShowEvent
from PyQt6.QtWidgets import QMenu, QWidget
from qfluentwidgets import Action, IndicatorPosition, SwitchButton

from nightreign_overlay.core.log import get_logger
from nightreign_overlay.core.services import ServiceRegistry
from nightreign_overlay.plugin import PluginManager, PluginState
from nightreign_overlay.plugins.input.api import HotkeyApi, HotkeyBinding
from nightreign_overlay.plugins.map_detect.api import MapOverlayToggleApi
from nightreign_overlay.ui.components.setting_cards import localize_switch
from nightreign_overlay.ui.theme import fluent_icon

log = get_logger(__name__)

#: Seed finder (map recognition) and storm timer (circle countdown).
QUICK_TOGGLE_PLUGINS = ("map_detect", "day_timer")
#: Plugins whose quick toggle hides their display instead of stopping them, and the service doing it.
DISPLAY_TOGGLES: dict[str, type[MapOverlayToggleApi]] = {"map_detect": MapOverlayToggleApi}


def hotkey_action_id(plugin_id: str) -> str:
    return f"app.toggle.{plugin_id}"


class QuickToggles(QObject):
    #: The enabled state of one of the quick-toggle plugins may have changed.
    changed = pyqtSignal()

    def __init__(
        self,
        plugins: PluginManager,
        services: ServiceRegistry,
        plugin_ids: tuple[str, ...] = QUICK_TOGGLE_PLUGINS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._plugins = plugins
        self._services = services
        self._ids = tuple(plugin_id for plugin_id in plugin_ids if plugins.get(plugin_id) is not None)
        self._hotkeys: HotkeyApi | None = None
        plugins.stateChanged.connect(self._on_state_changed)
        services.serviceChanged.connect(self._on_service_changed)

    # -- state --------------------------------------------------------------------------------

    def plugin_ids(self) -> tuple[str, ...]:
        return self._ids

    def label(self, plugin_id: str) -> str:
        return self._plugins.display_name(plugin_id)

    def available(self, plugin_id: str) -> bool:
        record = self._plugins.get(plugin_id)
        return record is not None and record.state != PluginState.UNAVAILABLE

    def hides_display_only(self, plugin_id: str) -> bool:
        """Whether this toggle hides the feature's overlay while the feature keeps running."""
        return plugin_id in DISPLAY_TOGGLES

    def _display(self, plugin_id: str) -> MapOverlayToggleApi | None:
        api = DISPLAY_TOGGLES.get(plugin_id)
        return self._services.get(api) if api is not None else None

    def is_enabled(self, plugin_id: str) -> bool:
        if not self.available(plugin_id) or not self._plugins.is_enabled(plugin_id):
            return False
        display = self._display(plugin_id)
        return display.overlay_enabled() if display is not None else True

    def set_enabled(self, plugin_id: str, enabled: bool) -> None:
        if plugin_id not in self._ids or not self.available(plugin_id):
            return
        if enabled and not self._plugins.is_enabled(plugin_id):
            log.info("Quick toggle: enable %s", plugin_id)
            self._plugins.set_enabled(plugin_id, True)
        display = self._display(plugin_id)
        if display is not None:
            if display.overlay_enabled() != enabled:
                log.info("Quick toggle: %s overlay -> %s", plugin_id, "shown" if enabled else "hidden")
                display.set_overlay_enabled(enabled)
        elif not enabled and self._plugins.is_enabled(plugin_id):
            log.info("Quick toggle: disable %s", plugin_id)
            self._plugins.set_enabled(plugin_id, False)
        self.changed.emit()

    def toggle(self, plugin_id: str) -> None:
        """Flip a plugin on the next event-loop turn.

        Deferred because a shortcut callback runs inside the hotkey dispatcher, and disabling a plugin
        unregisters that plugin's own shortcuts.
        """
        QTimer.singleShot(0, lambda: self.set_enabled(plugin_id, not self.is_enabled(plugin_id)))

    # -- menus --------------------------------------------------------------------------------

    def add_menu_actions(self, menu: QMenu) -> list[Action]:
        """Append one checkable item per feature; returns them so persistent menus can resync."""
        actions: list[Action] = []
        for plugin_id in self._ids:
            record = self._plugins.get(plugin_id)
            assert record is not None
            action = Action(fluent_icon(record.manifest.icon), self.label(plugin_id), menu)
            action.setCheckable(True)
            action.setChecked(self.is_enabled(plugin_id))
            action.setEnabled(self.available(plugin_id))
            action.setData(plugin_id)
            action.triggered.connect(
                lambda checked, plugin_id=plugin_id: self.set_enabled(plugin_id, checked)
            )
            menu.addAction(action)
            actions.append(action)
        return actions

    def sync_actions(self, actions: list[Action]) -> None:
        for action in actions:
            plugin_id = action.data()
            action.setChecked(self.is_enabled(plugin_id))
            action.setEnabled(self.available(plugin_id))

    # -- shortcuts ----------------------------------------------------------------------------

    def hotkeys(self) -> HotkeyApi | None:
        return self._services.get(HotkeyApi)

    def register_hotkeys(self) -> None:
        hotkeys = self.hotkeys()
        if hotkeys is None or hotkeys is self._hotkeys:
            return
        self._hotkeys = hotkeys
        for plugin_id in self._ids:
            hotkeys.register(
                hotkey_action_id(plugin_id),
                HotkeyBinding(None),
                lambda plugin_id=plugin_id: self.toggle(plugin_id),
            )

    def unregister_hotkeys(self) -> None:
        hotkeys, self._hotkeys = self._hotkeys, None
        if hotkeys is None:
            return
        for plugin_id in self._ids:
            hotkeys.unregister(hotkey_action_id(plugin_id))

    def _on_service_changed(self, api: type) -> None:
        # The input plugin re-provides its service after a restart; registrations live in that instance.
        if api is HotkeyApi:
            if self.hotkeys() is None:
                self._hotkeys = None
            else:
                self.register_hotkeys()

    def _on_state_changed(self, plugin_id: str) -> None:
        if plugin_id in self._ids:
            self.changed.emit()


class QuickToggleSwitch(SwitchButton):
    """Settings switch bound to one quick toggle (same semantics as the tray and overlay menu items)."""

    def __init__(self, toggles: QuickToggles, plugin_id: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, IndicatorPosition.RIGHT)
        localize_switch(self)
        self._toggles = toggles
        self._plugin_id = plugin_id
        self.sync()
        self.checkedChanged.connect(self._on_toggled)
        toggles.changed.connect(self.sync)

    def sync(self) -> None:
        with QSignalBlocker(self):
            self.setChecked(self._toggles.is_enabled(self._plugin_id))
        self.setEnabled(self._toggles.available(self._plugin_id))

    def showEvent(self, event: QShowEvent | None) -> None:
        # The map overlay setting may have been changed on the map page meanwhile.
        super().showEvent(event)
        self.sync()

    def _on_toggled(self, checked: bool) -> None:
        self._toggles.set_enabled(self._plugin_id, checked)
        self.sync()
