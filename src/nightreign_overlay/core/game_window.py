"""Tracks game-window presence and foreground state."""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from nightreign_overlay.core.app_config import AppConfig
from nightreign_overlay.core.events import EventBus
from nightreign_overlay.core.log import get_logger
from nightreign_overlay.meta import GAME_WINDOW_TITLE
from nightreign_overlay.platforms import PlatformBackend

log = get_logger(__name__)


@dataclass(frozen=True)
class GameForegroundChanged:
    """Published on the event bus whenever the game gains or loses the foreground."""

    foreground: bool


@dataclass(frozen=True)
class GameWindowChanged:
    """Published on the event bus when the game window appears (game launched) or disappears (game closed).

    Plugins use it to reset per-session state so that everything is recognized again from scratch after
    the game (re)starts, without the user having to trigger anything.
    """

    open: bool


class GameWindowMonitor(QObject):
    """Polls the foreground window title.

    On platforms without foreground detection the game is assumed to always be in the foreground, so overlays
    configured as "only show while the game is focused" remain visible for debugging.
    """

    foregroundChanged = pyqtSignal(bool)
    windowChanged = pyqtSignal(bool)

    POLL_INTERVAL_MS = 500
    #: While no game window exists only a launch can change anything (and the game takes far longer
    #: than this to start), so the window list is enumerated less often.
    CLOSED_POLL_INTERVAL_MS = 2000

    def __init__(
        self,
        backend: PlatformBackend,
        events: EventBus,
        window_title: str = GAME_WINDOW_TITLE,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._events = events
        self._title = window_title.lower()
        self._foreground = not backend.supports_foreground_detection
        self._window_open = False
        self._polled = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll)

    @property
    def supported(self) -> bool:
        return self._backend.supports_foreground_detection

    @property
    def is_foreground(self) -> bool:
        return self._foreground

    @property
    def is_window_open(self) -> bool:
        return self._window_open

    @property
    def polled(self) -> bool:
        """Whether the window state has been checked at least once (it is unknown before ``start``)."""
        return self._polled

    def start(self) -> None:
        if self.supported:
            self._poll()
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _poll(self) -> None:
        window_open = self._backend.game_window_exists(self._title)
        self._polled = True
        interval = self.POLL_INTERVAL_MS if window_open else self.CLOSED_POLL_INTERVAL_MS
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)
        if window_open != self._window_open:
            self._window_open = window_open
            log.info("Game window %s", "opened" if window_open else "closed")
            self.windowChanged.emit(window_open)
            self._events.publish(GameWindowChanged(window_open))
        title = self._backend.foreground_window_title()
        foreground = title is not None and self._title in title.lower()
        if foreground != self._foreground:
            self._foreground = foreground
            self.foregroundChanged.emit(foreground)
            self._events.publish(GameForegroundChanged(foreground))


class ForegroundPolicy(QObject):
    """The single "only show and detect while the game is in the foreground" rule (legacy semantics).

    While the option is on and the game is in the background:

    * overlays are hidden and hotkeys are ignored, unless the user is interacting with this app (main
      window shown, tray / overlay context menu open, region selection running) — otherwise the overlays
      could not be inspected while adjusting settings and a menu would vanish together with its overlay;
    * detection (frame capture) is paused, with no exception.

    Independently, ``only_while_game_running`` applies while no game window exists at all: every overlay is
    hidden (with no UI exception, in both presentation modes), hotkeys are ignored and detection is paused,
    so an instance waiting in the tray for the game to launch neither shows anything nor costs anything.
    Everything resumes by itself as soon as the game window appears.

    This gate is only one factor of an overlay's visibility; see :meth:`OverlayWindow.should_be_visible`.
    """

    changed = pyqtSignal()

    def __init__(self, config: AppConfig, monitor: GameWindowMonitor, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._monitor = monitor
        self._ui_sources: set[str] = set()
        config.only_when_game_foreground.valueChanged.connect(self._on_option_changed)
        config.only_while_game_running.valueChanged.connect(self._on_running_option_changed)
        monitor.foregroundChanged.connect(lambda _foreground: self.changed.emit())
        monitor.windowChanged.connect(lambda _open: self.changed.emit())

    @property
    def enabled(self) -> bool:
        return self._config.only_when_game_foreground.value

    @property
    def ui_active(self) -> bool:
        return bool(self._ui_sources)

    @property
    def running_allowed(self) -> bool:
        """False only while the "only while the game is running" option is on and no game window exists."""
        return not self._config.only_while_game_running.value or self.game_running

    @property
    def display_allowed(self) -> bool:
        if not self.running_allowed:
            return False
        return not self.enabled or self._monitor.is_foreground or self.ui_active

    @property
    def input_allowed(self) -> bool:
        return self.display_allowed

    @property
    def game_running(self) -> bool:
        """Whether the game window exists; true where window detection is unsupported or not polled yet."""
        monitor = self._monitor
        return not monitor.supported or not monitor.polled or monitor.is_window_open

    @property
    def detection_allowed(self) -> bool:
        if not self.running_allowed:
            return False
        return not self.enabled or self._monitor.is_foreground

    def set_ui_active(self, source: str, active: bool) -> None:
        """Mark an app UI surface (e.g. ``"main_window"``) as currently used or no longer used."""
        if active == (source in self._ui_sources):
            return
        if active:
            self._ui_sources.add(source)
        else:
            self._ui_sources.discard(source)
        self.changed.emit()

    def is_ui_active(self, source: str) -> bool:
        """Whether a particular editing surface is open (e.g. for legacy overlay dragging)."""
        return source in self._ui_sources

    def _on_option_changed(self, enabled: bool) -> None:
        log.info("Overlay only show when game foreground: %s", enabled)
        self.changed.emit()

    def _on_running_option_changed(self, enabled: bool) -> None:
        log.info("Overlays and detection only while the game is running: %s", enabled)
        self.changed.emit()
