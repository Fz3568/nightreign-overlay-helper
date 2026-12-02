"""Waiting for the game: launch/close events and pausing detection while it is not running."""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication

from nightreign_overlay.core.app_config import AppConfig
from nightreign_overlay.core.config import ConfigStore
from nightreign_overlay.core.events import EventBus
from nightreign_overlay.core.game_window import ForegroundPolicy, GameWindowChanged, GameWindowMonitor
from nightreign_overlay.platforms.base import is_game_process_window
from tests.support.platform import FakeBackend


class _Backend(FakeBackend):
    def __init__(self) -> None:
        super().__init__()
        self.open = False

    def game_window_exists(self, title: str) -> bool:
        return self.open


def _setup(store: ConfigStore):
    backend = _Backend()
    events = EventBus()
    config = store.bind(AppConfig, "app")
    monitor = GameWindowMonitor(backend, events)
    policy = ForegroundPolicy(config, monitor)
    published: list[GameWindowChanged] = []
    events.subscribe(GameWindowChanged, published.append)
    return backend, config, monitor, policy, published


def test_launch_and_close_are_published_once(store: ConfigStore, qapp: QApplication) -> None:
    backend, _config, monitor, _policy, published = _setup(store)
    monitor._poll()
    assert published == []
    backend.open = True
    monitor._poll()
    monitor._poll()
    backend.open = False
    monitor._poll()
    assert published == [GameWindowChanged(True), GameWindowChanged(False)]


def test_detection_pauses_until_the_game_launches(store: ConfigStore, qapp: QApplication) -> None:
    backend, config, monitor, policy, _published = _setup(store)
    changes: list[bool] = []
    policy.changed.connect(lambda: changes.append(policy.detection_allowed))
    # Unknown before the first poll (tests, platforms without window detection): not blocked.
    assert policy.detection_allowed
    monitor._poll()
    assert not policy.game_running and not policy.detection_allowed
    backend.open = True
    monitor._poll()
    assert policy.detection_allowed and changes[-1] is True
    backend.open = False
    monitor._poll()
    assert not policy.detection_allowed and changes[-1] is False

    # Opt-out keeps the previous always-on behavior.
    config.only_while_game_running.set(False)
    assert policy.detection_allowed and changes[-1] is True
    # The foreground rule still applies on top of it.
    config.only_when_game_foreground.set(True)
    assert not policy.detection_allowed
    backend.title = "ELDEN RING NIGHTREIGN"
    monitor._poll()
    assert policy.detection_allowed


def test_window_title_must_belong_to_the_game_process() -> None:
    assert is_game_process_window("nightreign.exe")
    assert is_game_process_window("NIGHTREIGN.EXE")
    # Unknown owner keeps the previous title-only behavior.
    assert is_game_process_window(None)
    # A browser tab or Steam store page titled "ELDEN RING NIGHTREIGN" is not the game.
    assert not is_game_process_window("chrome.exe")
    assert not is_game_process_window("steamwebhelper.exe")
