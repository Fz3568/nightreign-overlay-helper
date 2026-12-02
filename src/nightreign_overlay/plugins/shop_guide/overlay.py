"""An overlay that shows one reference chart image, sized relative to the primary screen."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QRectF, QSize, Qt
from PyQt6.QtGui import QGuiApplication, QPainter, QPixmap

from nightreign_overlay.ui.overlay import DEFAULT_TOP_MARGIN, OverlayConfig, OverlayManager, OverlayWindow

#: Gap between a chart and the screen edge it is placed against by default.
_EDGE_MARGIN = 16


class ChartOverlay(OverlayWindow):
    """Paints ``image`` into its whole area.

    ``fit`` chooses the 100%-scale size: ``"height"`` fills ``fraction`` of the available screen height,
    ``"width"`` fills ``fraction`` of its width. ``anchor`` places it at the ``"right"`` or ``"left"`` screen
    edge by default; users can drag it anywhere and change its scale and opacity like every overlay.
    """

    drag_hint_enabled = True

    def __init__(
        self,
        manager: OverlayManager,
        config: OverlayConfig,
        title: str,
        image: Path,
        fit: str = "height",
        fraction: float = 0.85,
        anchor: str = "right",
    ) -> None:
        self._pixmap = QPixmap(str(image))
        self._anchor = anchor
        self._scaled: QPixmap | None = None
        super().__init__(manager, config, title, self._fitted_size(fit, fraction))

    @property
    def image_loaded(self) -> bool:
        return not self._pixmap.isNull()

    def _fitted_size(self, fit: str, fraction: float) -> QSize:
        if self._pixmap.isNull():
            return QSize(1, 1)
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else None
        image_w, image_h = self._pixmap.width(), self._pixmap.height()
        if area is None or area.isEmpty():
            return QSize(max(1, image_w // 3), max(1, image_h // 3))
        if fit == "width":
            width = max(1, round(area.width() * fraction))
            height = max(1, round(width * image_h / image_w))
        else:
            height = max(1, round(area.height() * fraction))
            width = max(1, round(height * image_w / image_h))
        return QSize(width, height)

    def paint_overlay(self, painter: QPainter) -> None:
        if self._pixmap.isNull():
            return
        # The painter is already scaled; pre-scale the large source with a high quality filter so text
        # stays legible instead of letting the painter sample it bilinearly.
        ratio = self.devicePixelRatioF()
        target = QSize(
            max(1, round(self.width() * ratio)),
            max(1, round(self.height() * ratio)),
        )
        if self._scaled is None or self._scaled.size() != target:
            self._scaled = self._pixmap.scaled(
                target, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        base = self.base_size
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(
            QRectF(0, 0, base.width(), base.height()), self._scaled, QRectF(self._scaled.rect())
        )

    def on_scale_changed(self, scale: float) -> None:
        self._scaled = None

    def _default_position(self) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(0, 0)
        area = screen.availableGeometry()
        top = area.top() + DEFAULT_TOP_MARGIN
        if self._anchor == "left":
            return QPoint(area.left() + _EDGE_MARGIN, top)
        return QPoint(area.right() - self.width() - _EDGE_MARGIN, top)
