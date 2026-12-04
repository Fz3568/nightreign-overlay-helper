"""Shop menu recognition: compare the menu header against a template recorded from the user's own game.

Every in-game menu shows its icon and title in the top-left header. The merchant's purchase menu is
recognized by normalized cross-correlation between the current header and a template the user records
once with the shop open. Recording it in the user's own game makes the match independent of the game
language, resolution and HUD scaling.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

#: Width every header sample is normalized to; the height follows the region's aspect ratio.
SIGNATURE_WIDTH = 256
#: Blur absorbs a pixel or two of jitter between the template and later frames.
_BLUR_SIGMA = 1.2


def header_signature(rgb: np.ndarray, size: tuple[int, int] | None = None) -> np.ndarray:
    """Normalized grayscale sample of a header crop: float32, resized to ``size`` (w, h) or a fixed width."""
    if rgb.ndim != 3 or rgb.shape[0] < 2 or rgb.shape[1] < 2:
        raise ValueError("header sample must be an RGB image of at least 2x2 pixels")
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if size is None:
        height = max(8, round(SIGNATURE_WIDTH * gray.shape[0] / gray.shape[1]))
        size = (SIGNATURE_WIDTH, height)
    interpolation = cv2.INTER_AREA if gray.shape[1] >= size[0] else cv2.INTER_LINEAR
    resized = cv2.resize(gray, size, interpolation=interpolation)
    return cv2.GaussianBlur(resized, (0, 0), _BLUR_SIGMA).astype(np.float32)


def match_score(template: np.ndarray, rgb: np.ndarray) -> float:
    """Correlation in [-1, 1] between a template signature and a new header crop (1 = identical).

    A flat crop (e.g. a black loading screen) has no texture to correlate and scores 0.
    """
    return HeaderTemplate(template).score(rgb)


class HeaderTemplate:
    """A recorded header signature with its centred values and norm precomputed for per-frame scoring."""

    def __init__(self, signature: np.ndarray) -> None:
        self.signature = signature
        self.size = (signature.shape[1], signature.shape[0])
        centred = signature.astype(np.float32).ravel()
        self._centred = centred - centred.mean()
        self._norm = float(np.sqrt(np.dot(self._centred, self._centred)))

    def score(self, rgb: np.ndarray) -> float:
        """Correlation in [-1, 1] with a new header crop; a flat crop or template scores 0."""
        sample = header_signature(rgb, self.size).ravel()
        sample -= sample.mean()
        denominator = self._norm * float(np.sqrt(np.dot(sample, sample)))
        if denominator < 1e-6:
            return 0.0
        return float(np.dot(self._centred, sample) / denominator)


def save_template(path: Path, rgb: np.ndarray) -> HeaderTemplate:
    """Store the raw header crop as PNG (kept for diagnostics) and return its template."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        raise OSError("could not encode the shop menu template")
    path.write_bytes(encoded.tobytes())
    return HeaderTemplate(header_signature(rgb))


def load_template(path: Path) -> HeaderTemplate | None:
    """Template of a stored header crop, or ``None`` when it is missing or unreadable."""
    try:
        data = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    except OSError:
        return None
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None or image.shape[0] < 2 or image.shape[1] < 2:
        return None
    return HeaderTemplate(header_signature(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))


@dataclass
class ShopMenuState:
    """Debounce raw per-frame matches into a stable open / closed state.

    The menu counts as open after ``open_after`` consecutive matching frames and as closed after
    ``close_after`` consecutive misses, so a single noisy frame neither flashes nor hides the charts.
    """

    open_after: int = 2
    close_after: int = 3
    is_open: bool = False
    _streak: int = field(default=0, repr=False)

    def observe(self, matched: bool) -> bool:
        """Feed one frame; return whether the open / closed state changed."""
        if matched == self.is_open:
            self._streak = 0
            return False
        self._streak += 1
        if self._streak >= (self.open_after if matched else self.close_after):
            self.is_open = matched
            self._streak = 0
            return True
        return False

    def reset(self) -> bool:
        """Forget everything; return whether the menu was considered open."""
        was_open = self.is_open
        self.is_open = False
        self._streak = 0
        return was_open
