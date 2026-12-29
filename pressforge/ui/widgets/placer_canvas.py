"""WYSIWYG interactive Click-and-Drag Field Placer for Voucher & Receipt templates."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pressforge.core.pdf_utils import PYMUPDF_OK
from pressforge.engines.voucher_engine import SerialField

if PYMUPDF_OK:
    import pymupdf


class _DraggableFieldBox(QGraphicsRectItem):
    """Draggable marker representing one stamped field (Serial, Stub, QR, or CSV) on the PDF."""

    def __init__(
        self,
        index: int,
        label: str,
        color_hex: str,
        rect: QRectF,
        on_moved: Callable[[int, QPointF], None],
    ) -> None:
        super().__init__(rect)
        self.index = index
        self._on_moved = on_moved
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.OpenHandCursor)

        col = QColor(color_hex)
        fill = QColor(col.red(), col.green(), col.blue(), 45)
        self.setPen(QPen(col, 2.0, Qt.DashLine))
        self.setBrush(QBrush(fill))

        self.txt = QGraphicsSimpleTextItem(label, self)
        f = QFont("Segoe UI", 10, QFont.Bold)
        self.txt.setFont(f)
        self.txt.setBrush(QBrush(col))
        tb = self.txt.boundingRect()
        self.txt.setPos(rect.center().x() - tb.width() / 2.0, rect.center().y() - tb.height() / 2.0)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            center_scene = self.mapToScene(self.rect().center())
            self._on_moved(self.index, center_scene)
        return super().itemChange(change, value)


class VoucherPlacerWidget(QWidget):
    """Displays the voucher PDF template and allows dragging Serial / Stub / QR boxes visually."""

    fields_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._zoom = 2.0
        self._fields: list[SerialField] = []
        self._sample_text = "000001"
        self._tpl_path: Optional[Path] = None
        self._pix_item: Optional[QGraphicsPixmapItem] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        lbl = QLabel("محرر المواضع التفاعلي (اسحب المربعات فوق القالب)")
        lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        bar.addWidget(lbl)
        bar.addStretch()

        fit_btn = QPushButton("ملاءمة")
        fit_btn.clicked.connect(self.fit_in_view)
        bar.addWidget(fit_btn)
        layout.addLayout(bar)

        self.scene = QGraphicsScene(self)
        self.view = QGraphicsView(self.scene, self)
        self.view.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        layout.addWidget(self.view, 1)

        self.coords_lbl = QLabel("اختر ملف قالب (template.pdf) لتحديد موضع الترقيم بالسحب المباشر")
        self.coords_lbl.setAlignment(Qt.AlignCenter)
        self.coords_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        layout.addWidget(self.coords_lbl)

    def set_template_and_fields(
        self,
        tpl_path: Optional[Path],
        fields: list[SerialField],
        sample_text: str = "000001",
    ) -> None:
        self._tpl_path = tpl_path
        self._fields = fields
        self._sample_text = sample_text
        self._rebuild_scene()

    def fit_in_view(self) -> None:
        if self._pix_item is not None:
            self.view.resetTransform()
            self.view.fitInView(self._pix_item, Qt.KeepAspectRatio)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(30, self.fit_in_view)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._pix_item is not None:
            self.fit_in_view()

    def _rebuild_scene(self) -> None:
        self.scene.clear()
        self._pix_item = None
        if not PYMUPDF_OK or not self._tpl_path or not self._tpl_path.is_file():
            return
        try:
            doc = pymupdf.open(str(self._tpl_path))
            page = doc[0]
            pix = page.get_pixmap(matrix=pymupdf.Matrix(self._zoom, self._zoom), alpha=False)
            qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
            pm = QPixmap.fromImage(qimg)
            doc.close()
        except Exception as exc:
            self.coords_lbl.setText(f"تعذّر فتح القالب: {exc}")
            return

        self._pix_item = self.scene.addPixmap(pm)
        self.scene.setSceneRect(self._pix_item.boundingRect())

        for idx, fld in enumerate(self._fields):
            sx = fld.x * self._zoom
            sy = fld.y * self._zoom
            if fld.kind == "qr":
                side = fld.qr_size * self._zoom
                rect = QRectF(-side / 2, -side / 2, side, side)
                lbl = "QR"
            else:
                w = max(84.0, len(self._sample_text) * fld.font_size * 0.7 * self._zoom)
                h = max(24.0, fld.font_size * 1.9 * self._zoom)
                rect = QRectF(-w / 2, -h / 2, w, h)
                tag = "كعب: " if fld.kind == "stub" else ""
                lbl = f"{tag}{self._sample_text}"
            box = _DraggableFieldBox(idx, lbl, fld.color_hex, rect, self._on_box_moved)
            box.setPos(sx, sy)
            self.scene.addItem(box)

        self._refresh_coords_label()
        self.fit_in_view()

    def _on_box_moved(self, idx: int, center_scene: QPointF) -> None:
        if 0 <= idx < len(self._fields):
            self._fields[idx].x = round(center_scene.x() / self._zoom, 2)
            self._fields[idx].y = round(center_scene.y() / self._zoom, 2)
            self._refresh_coords_label()
            self.fields_changed.emit()

    def _refresh_coords_label(self) -> None:
        parts = [f"[{f.kind}] X={f.x:.1f}, Y={f.y:.1f}" for f in self._fields]
        self.coords_lbl.setText("  |  ".join(parts) if parts else "")
