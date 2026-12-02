"""Seed finder / storm timer quick toggles: tray, overlay menu, shortcuts and settings."""

from __future__ import annotations

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QApplication, QWidget
from qfluentwidgets import CheckableMenu

from nightreign_overlay.core.app_config import AppConfig
from nightreign_overlay.core.config import ConfigStore
from nightreign_overlay.core.events import EventBus
from nightreign_overlay.core.game_window import GameWindowMonitor
from nightreign_overlay.core.i18n import Translator
from nightreign_overlay.core.services import ServiceRegistry
from nightreign_overlay.plugin import Plugin, PluginManager, PluginManifest
from nightreign_overlay.plugins.input.api import HotkeyApi, HotkeyBinding, InputDevice
from nightreign_overlay.ui.overlay import OverlayConfig, OverlayManager, OverlayWindow
from nightreign_overlay.ui.pages.settings import SettingsPage
from nightreign_overlay.ui.quick_toggles import QuickToggles, hotkey_action_id
from nightreign_overlay.ui.tray import TrayIcon
from tests.support.platform import FakeBackend
from tests.support.qt import process_events


class _Map(Plugin):
    manifest = PluginManifest(id="map_detect", icon="GLOBE")


class _Day(Plugin):
    manifest = PluginManifest(id="day_timer", icon="STOP_WATCH")


class _Hotkeys(HotkeyApi):
    def __init__(self) -> None:
        self.callbacks: dict[str, object] = {}
        self.bindings: dict[str, HotkeyBinding] = {}

    def register(self, action_id, default, callback) -> None:
        self.callbacks[action_id] = callback

    def unregister(self, action_id) -> None:
        self.callbacks.pop(action_id, None)

    def binding(self, action_id, default) -> HotkeyBinding:
        return self.bindings.get(action_id, default)

    def set_binding(self, action_id, binding) -> None:
        self.bindings[action_id] = binding

    def subscribe_capture(self, listener) -> None:
        pass

    def unsubscribe_capture(self, listener) -> None:
        pass


def _manager(store: ConfigStore) -> tuple[PluginManager, ServiceRegistry]:
    services = ServiceRegistry()
    manager = PluginManager(store, Translator("zh_CN"), services, EventBus())
    for cls in (_Map, _Day):
        manager.register(cls)
    manager.load_all()
    manager.start()
    return manager, services


def test_toggles_flip_plugins_and_shortcuts_are_registered(store: ConfigStore, qapp: QApplication) -> None:
    manager, services = _manager(store)
    hotkeys = _Hotkeys()
    services.register(HotkeyApi, hotkeys)
    toggles = QuickToggles(manager, services)
    toggles.register_hotkeys()
    assert toggles.plugin_ids() == ("map_detect", "day_timer")
    assert set(hotkeys.callbacks) == {"app.toggle.map_detect", "app.toggle.day_timer"}
    assert toggles.is_enabled("map_detect") and manager.is_active("map_detect")

    changes: list[bool] = []
    toggles.changed.connect(lambda: changes.append(True))
    hotkeys.callbacks["app.toggle.map_detect"]()  # deferred to the next event-loop turn
    assert manager.is_active("map_detect")
    process_events()
    assert not manager.is_enabled("map_detect") and not manager.is_active("map_detect")
    assert manager.is_active("day_timer") and changes

    toggles.set_enabled("day_timer", False)
    assert not manager.is_active("day_timer")
    toggles.set_enabled("unknown", True)  # ignored

    # A restarted input service gets the shortcuts registered again.
    services.unregister(HotkeyApi)
    replacement = _Hotkeys()
    services.register(HotkeyApi, replacement)
    assert set(replacement.callbacks) == {"app.toggle.map_detect", "app.toggle.day_timer"}
    toggles.unregister_hotkeys()
    assert replacement.callbacks == {}


def test_missing_plugins_are_skipped(store: ConfigStore, qapp: QApplication) -> None:
    services = ServiceRegistry()
    manager = PluginManager(store, Translator("zh_CN"), services, EventBus())
    manager.register(_Day)
    manager.load_all()
    assert QuickToggles(manager, services).plugin_ids() == ("day_timer",)


def test_tray_items_are_checkable_and_stay_in_sync(store: ConfigStore, qapp: QApplication) -> None:
    manager, services = _manager(store)
    toggles = QuickToggles(manager, services)
    parent = QWidget()
    tray = TrayIcon(parent, toggles)
    actions = tray.toggle_actions
    assert [action.data() for action in actions] == ["map_detect", "day_timer"]
    assert all(action.isCheckable() and action.isChecked() for action in actions)

    actions[1].trigger()  # uncheck the storm timer from the tray
    assert not manager.is_active("day_timer") and not actions[1].isChecked()
    manager.set_enabled("day_timer", True)  # e.g. from the home page switch
    assert actions[1].isChecked()
    # Toggle, show/hide and quit remain the first and last entries.
    menu_actions = [action for action in tray.menu.menuActions() if not action.isSeparator()]
    assert menu_actions[0] is not actions[0] and menu_actions[-1] is not actions[-1]
    # Delete while the toggles and manager are still alive (the app keeps them for its lifetime).
    tray.deleteLater()
    parent.deleteLater()
    process_events()


def test_overlay_menu_extensions_add_the_toggles(store: ConfigStore, qapp: QApplication, monkeypatch) -> None:
    manager, services = _manager(store)
    toggles = QuickToggles(manager, services)
    backend = FakeBackend()
    overlays = OverlayManager(backend, store.bind(AppConfig, "app"), GameWindowMonitor(backend, EventBus()))
    overlays.menu_extensions.append(toggles.add_menu_actions)
    window = OverlayWindow(overlays, store.bind(OverlayConfig, "overlay"), "test", QSize(100, 50))
    shown: list[list[str]] = []

    def fake_exec(menu: CheckableMenu, _pos) -> None:
        shown.append([action.text() for action in menu.menuActions() if action.isCheckable()])

    monkeypatch.setattr(CheckableMenu, "exec", fake_exec)
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QContextMenuEvent

    window.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(1, 1), QPoint(1, 1)))
    assert shown == [[manager.display_name("map_detect"), manager.display_name("day_timer")]]
    process_events()
    # The menu is deleted after use instead of piling up as a child of the overlay.
    assert window.findChildren(CheckableMenu) == []
    window.dispose()
    process_events()


def test_settings_page_shows_toggle_cards_and_reset_clears_shortcuts(
    store: ConfigStore, qapp: QApplication
) -> None:
    manager, services = _manager(store)
    hotkeys = _Hotkeys()
    services.register(HotkeyApi, hotkeys)
    toggles = QuickToggles(manager, services)
    config = store.bind(AppConfig, "app")
    page = SettingsPage(config, manager, quick_toggles=toggles, autostart_supported=True)
    assert len(page._hotkey_cards) == 2
    binding = HotkeyBinding(InputDevice.KEYBOARD, ("alt", "m"))
    hotkeys.set_binding(hotkey_action_id("map_detect"), binding)
    config.launch_with_game.set(True)
    config.only_while_game_running.set(False)
    page._reset_settings()
    assert hotkeys.binding(hotkey_action_id("map_detect"), HotkeyBinding(None)) == HotkeyBinding(None)
    assert config.launch_with_game.value is False
    assert config.only_while_game_running.value is True
    page.deleteLater()


class _Display:
    """Stand-in for MapOverlayToggleApi as provided by an active map plugin."""

    def __init__(self) -> None:
        self.enabled = True

    def overlay_enabled(self) -> bool:
        return self.enabled

    def set_overlay_enabled(self, enabled: bool) -> None:
        self.enabled = enabled


def test_seed_finder_toggle_hides_only_its_overlay(store: ConfigStore, qapp: QApplication) -> None:
    from nightreign_overlay.plugins.map_detect.api import MapOverlayToggleApi
    from nightreign_overlay.ui.quick_toggles import QuickToggleSwitch

    manager, services = _manager(store)
    display = _Display()
    services.register(MapOverlayToggleApi, display)
    toggles = QuickToggles(manager, services)
    assert toggles.hides_display_only("map_detect") and not toggles.hides_display_only("day_timer")
    switch = QuickToggleSwitch(toggles, "map_detect")
    assert switch.isChecked()

    toggles.set_enabled("map_detect", False)
    assert not display.enabled
    assert manager.is_active("map_detect")  # recognition keeps running
    assert not toggles.is_enabled("map_detect") and not switch.isChecked()

    switch.setChecked(True)
    assert display.enabled and toggles.is_enabled("map_detect")

    # With the plugin fully disabled (home page), turning the toggle on enables it again.
    manager.set_enabled("map_detect", False)
    services.unregister(MapOverlayToggleApi)
    assert not toggles.is_enabled("map_detect")
    toggles.set_enabled("map_detect", True)
    assert manager.is_active("map_detect")
    # Without the display service the toggle falls back to the plugin switch.
    toggles.set_enabled("map_detect", False)
    assert not manager.is_enabled("map_detect")
    switch.deleteLater()
