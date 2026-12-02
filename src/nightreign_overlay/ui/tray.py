"""System tray icon and menu."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QSystemTrayIcon, QWidget
from qfluentwidgets import Action, CheckableSystemTrayMenu, FluentIcon

from nightreign_overlay.core.i18n import tr
from nightreign_overlay.meta import APP_NAME
from nightreign_overlay.ui.quick_toggles import QuickToggles
from nightreign_overlay.ui.theme import app_icon


class TrayIcon(QSystemTrayIcon):
    showRequested = pyqtSignal()
    toggleRequested = pyqtSignal()
    quitRequested = pyqtSignal()

    def __init__(self, parent: QWidget, quick_toggles: QuickToggles | None = None) -> None:
        super().__init__(app_icon(), parent)
        self.setToolTip(APP_NAME)

        # Checkable so the quick feature toggles show their on/off state.
        self.menu = CheckableSystemTrayMenu(parent=parent)
        self.menu.addAction(
            Action(
                FluentIcon.HOME,
                tr("tray.toggle"),
                self.menu,
                triggered=lambda: self.toggleRequested.emit(),
            )
        )
        self._quick_toggles = quick_toggles
        self._toggle_actions: list[Action] = []
        if quick_toggles is not None and quick_toggles.plugin_ids():
            self.menu.addSeparator()
            self._toggle_actions = quick_toggles.add_menu_actions(self.menu)
            quick_toggles.changed.connect(self._sync_toggles)
            self.menu.aboutToShow.connect(self._sync_toggles)
            self.menu.addSeparator()
        self.menu.addAction(
            Action(FluentIcon.CLOSE, tr("tray.quit"), self.menu, triggered=lambda: self.quitRequested.emit())
        )
        self.setContextMenu(self.menu)
        self.activated.connect(self._on_activated)

    @property
    def toggle_actions(self) -> list[Action]:
        return list(self._toggle_actions)

    def _sync_toggles(self) -> None:
        if self._quick_toggles is not None:
            self._quick_toggles.sync_actions(self._toggle_actions)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.showRequested.emit()

    def notify(self, title: str, message: str) -> None:
        self.showMessage(title, message, app_icon(), 3000)
