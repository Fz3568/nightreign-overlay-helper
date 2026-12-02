"""Public map recognition status for optional consumers (circle timer readiness, shop guide...)."""

from __future__ import annotations

from dataclasses import dataclass

#: Shifting Earth ids as used in ``map_patterns.csv`` (names: ``200000 + id`` in the name tables).
NO_SHIFTING_EARTH = 0
GREAT_HOLLOW = 4


@dataclass(frozen=True)
class MapTerrainChanged:
    """The recognized Shifting Earth of the current expedition changed.

    ``earth_shifting`` is ``None`` when it is unknown again (new expedition, game closed, recognition off).
    """

    earth_shifting: int | None


class MapRecognitionApi:
    """Read readiness without depending on map detector or overlay internals."""

    def ready(self) -> bool:
        raise NotImplementedError

    def earth_shifting(self) -> int | None:
        """Shifting Earth of the current expedition recognized by the seed finder, or ``None``."""
        return None


class MapOverlayToggleApi:
    """Show or hide the map information windows (persisted) while recognition keeps running.

    Hiding them keeps :class:`MapRecognitionApi` and :class:`MapTerrainChanged` working, e.g. for the
    shop guide's Great Hollow chart. Disabling the plugin itself stops recognition altogether.
    """

    def overlay_enabled(self) -> bool:
        raise NotImplementedError

    def set_overlay_enabled(self, enabled: bool) -> None:
        raise NotImplementedError
