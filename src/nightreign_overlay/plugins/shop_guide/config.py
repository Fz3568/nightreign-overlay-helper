from __future__ import annotations

from nightreign_overlay.core.config import BoolOption, ConfigGroup, RangeOption


class ShopGuideConfig(ConfigGroup):
    #: Show the charts automatically while the shop menu is recognized.
    auto_detect = BoolOption(True)
    #: The Deep of Night shop chart (every map).
    show_deep_night = BoolOption(True)
    #: The Great Hollow golden-weapon shop chart (only when the seed finder recognized the Great Hollow).
    show_great_hollow = BoolOption(True)
    #: Minimum header correlation, in percent, for a frame to count as "shop menu open".
    match_threshold = RangeOption(80, 30, 99)
