"""Port of the legacy DAY I/II/III white-mask template matcher."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PyQt6.QtCore import QRect
from PyQt6.QtGui import QImage

from nightreign_overlay.core.images import read_cv2_image
from nightreign_overlay.plugins.capture.api import crop_rgb, hdr_to_sdr, resize_to_height

LANGUAGES = ("chs", "cht", "eng", "jp")
TEMPLATE_HEIGHT = 30
_MASK_LOWER_WHITE = np.array([0, 0, 200])
_MASK_UPPER_WHITE = np.array([179, 90, 255])
_SCALES = np.linspace(0.8, 1.2, 20)
#: Margin kept between a skipped template's score bound and the threshold, above float rounding in OpenCV.
_BOUND_MARGIN = 1e-3


@dataclass(frozen=True)
class DayDetectResult:
    day: int | None
    scores: tuple[float, float, float]
    seconds: float


@dataclass(frozen=True)
class _DayTemplates:
    scaled_masks: tuple[tuple[np.ndarray, ...], ...]
    # DAY II/III labels are wider than DAY I; their regions grow around the calibrated DAY I centre.
    width_ratios: tuple[float, ...]
    #: Sum of squared pixel values of every scaled mask, for the score lower bound in ``_match_mask``.
    energies: tuple[tuple[float, ...], ...]


class DayDetector:
    def __init__(self, template_dir: Path) -> None:
        self._template_dir = template_dir
        self._language: str | None = None
        self._templates: _DayTemplates | None = None

    def _templates_for(self, language: str) -> _DayTemplates | None:
        if language not in LANGUAGES:
            return None
        if language == self._language:
            return self._templates

        # Cache failed loads too: a missing resource should not trigger disk reads on every frame.
        self._language, self._templates = language, None
        masks = []
        for day in range(1, 4):
            try:
                image = read_cv2_image(self._template_dir / f"{language}_{day}.png")
            except OSError:
                return None
            masks.append(
                _white_mask(cv2.cvtColor(resize_to_height(image, TEMPLATE_HEIGHT), cv2.COLOR_BGR2RGB))
            )

        width = masks[0].shape[1]
        scaled = tuple(_scale_mask(mask) for mask in masks)
        self._templates = _DayTemplates(
            scaled,
            tuple(mask.shape[1] / width for mask in masks),
            tuple(tuple(float(np.square(m, dtype=np.float64).sum()) for m in group) for group in scaled),
        )
        return self._templates

    def available(self, language: str) -> bool:
        return self._templates_for(language) is not None

    def detect(
        self, frame: QImage, region: QRect, language: str, threshold: float, *, hdr: bool = False
    ) -> DayDetectResult | None:
        if not region.isValid():
            return None
        templates = self._templates_for(language)
        if templates is None:
            return None
        started = time.perf_counter()
        center_x = region.x() + region.width() // 2
        day_regions = [
            QRect(center_x - width // 2, region.y(), width, region.height())
            for width in (int(region.width() * ratio) for ratio in templates.width_ratios)
        ]
        # The three day regions share a centre and height: crop the widest once and slice the others from
        # it, clipped to the frame exactly like separate crops would be.
        bounds = frame.rect()
        offset = frame.offset()
        widest = max(day_regions, key=QRect.width).translated(-offset).intersected(bounds)
        widest_image = crop_rgb(frame, max(day_regions, key=QRect.width))
        scores = []
        for day_region, scaled_masks, energies in zip(
            day_regions, templates.scaled_masks, templates.energies, strict=True
        ):
            clipped = day_region.translated(-offset).intersected(bounds)
            if widest_image is None or clipped.isEmpty():
                scores.append(float("inf"))
                continue
            x, y = clipped.x() - widest.x(), clipped.y() - widest.y()
            image = np.ascontiguousarray(widest_image[y : y + clipped.height(), x : x + clipped.width()])
            if hdr:
                image = hdr_to_sdr(image)
            # Normalizing to the template height also keeps an accidental full-screen selection from
            # stalling the GUI thread with a native-resolution match.
            mask = _white_mask(resize_to_height(image, TEMPLATE_HEIGHT))
            scores.append(_match_mask(mask, scaled_masks, energies, threshold))
        # Legacy order: the first day under the threshold wins.
        day = next((index for index, score in enumerate(scores, 1) if score < threshold), None)
        return DayDetectResult(day, (scores[0], scores[1], scores[2]), time.perf_counter() - started)


def _white_mask(image: np.ndarray) -> np.ndarray:
    return cv2.inRange(cv2.cvtColor(image, cv2.COLOR_RGB2HSV), _MASK_LOWER_WHITE, _MASK_UPPER_WHITE)


def _scale_mask(mask: np.ndarray) -> tuple[np.ndarray, ...]:
    height, width = mask.shape
    return tuple(cv2.resize(mask, (int(width * scale), int(height * scale))) for scale in _SCALES)


def score_lower_bound(image_energy: float, template_energy: float) -> float:
    """Lowest TM_SQDIFF_NORMED score any window of an image with ``image_energy`` can reach.

    For a window with energy ``a`` (sum of squares) and a template with energy ``b``,
    ``sum((I - T)^2) >= (sqrt(a) - sqrt(b))^2``, so the score ``>= (x - 1)^2 / x`` with ``x = sqrt(a / b)``.
    That decreases while ``x < 1``, and no window holds more energy than the whole image, so the whole
    image's energy bounds every window when it is below the template's. OpenCV caps the score at 1.
    """
    if template_energy <= 0 or image_energy >= template_energy:
        return 0.0
    if image_energy <= 0:
        return 1.0
    x = (image_energy / template_energy) ** 0.5
    return min(1.0, (x - 1.0) ** 2 / x)


def _match_mask(
    image: np.ndarray,
    scaled_masks: tuple[np.ndarray, ...],
    energies: tuple[float, ...] = (),
    threshold: float | None = None,
) -> float:
    """Best (lowest) TM_SQDIFF_NORMED score over the scales.

    A mask without white pixels scores exactly 1.0 at every scale, so nothing is matched. With
    ``threshold``, scales that provably cannot score below it are not matched either; their bound is used
    instead. That never changes whether the result is below the threshold, only how close a reported
    non-match is (a lower bound rather than the exact value).
    """
    score = float("inf")
    # ``image`` is a binary 0/255 mask.
    white = cv2.countNonZero(image)
    empty_mask = white == 0
    image_energy = 255.0 * 255.0 * white
    for index, resized in enumerate(scaled_masks):
        if resized.shape[0] > image.shape[0] or resized.shape[1] > image.shape[1]:
            continue
        if empty_mask:
            # OpenCV returns 1.0 for a zero-energy image window with TM_SQDIFF_NORMED.
            return 1.0
        if threshold is not None and index < len(energies):
            bound = score_lower_bound(image_energy, energies[index])
            if bound >= threshold + _BOUND_MARGIN:
                score = min(score, bound)
                continue
        score = min(score, cv2.minMaxLoc(cv2.matchTemplate(image, resized, cv2.TM_SQDIFF_NORMED))[0])
    return score
