"""Minimal platform backend shared by overlay and feature tests."""

from nightreign_overlay.platforms import PlatformBackend


class FakeBackend(PlatformBackend):
    name = "fake"
    supports_foreground_detection = True
    supports_transparent_overlay = True

    def __init__(self) -> None:
        self.title: str | None = None
        #: Tests run "with the game started" unless they close it explicitly.
        self.game_open = True

    def foreground_window_title(self) -> str | None:
        return self.title

    def game_window_exists(self, title: str) -> bool:
        return self.game_open
