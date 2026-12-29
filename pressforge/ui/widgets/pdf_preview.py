"""Hardware-accelerated interactive PDF sheet & cover live preview widget."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pressforge.core.pdf_utils import PYMUPDF_OK

if PYMUPDF_OK:
    import pymupdf


class _ZoomableGraphicsView(QGraphicsView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self._zoom_factor = 1.0

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            factor = 1.15 if delta > 0 else (1.0 / 1.15)
            self.scale(factor, factor)
            self._zoom_factor *= factor
            event.accept()
        else:
            super().wheelEvent(event)


class PdfPreviewWidget(QWidget):
    """Live visual PDF previewer supporting zoom, pan, fit-to-view, and sheet front/back labels."""

    def __init__(self, title: str = "معاينة حية", mode: str = "sheet", parent=None) -> None:
        super().__init__(parent)
        self._doc = None
        self._page_idx = 0
        self._mode = mode  # "sheet" | "cover" | "page"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Toolbar
        bar = QHBoxLayout()
        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        bar.addWidget(self.title_lbl)
        bar.addStretch()

        self.prev_btn = QPushButton("◀")
        self.prev_btn.setFixedWidth(34)
        self.prev_btn.setToolTip("الصفحة / الورقة السابقة")
        self.prev_btn.clicked.connect(self.prev_page)

        self.page_lbl = QLabel("—")
        self.page_lbl.setStyleSheet("font-weight: 600; padding: 0 6px;")

        self.next_btn = QPushButton("▶")
        self.next_btn.setFixedWidth(34)
        self.next_btn.setToolTip("الصفحة / الورقة التالية")
        self.next_btn.clicked.connect(self.next_page)

        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setFixedWidth(30)
        self.zoom_out_btn.setToolTip("تصغير")
        self.zoom_out_btn.clicked.connect(lambda: self.view.scale(1 / 1.2, 1 / 1.2))

        self.fit_btn = QPushButton("ملاءمة")
        self.fit_btn.setToolTip("ملاءمة الصفحة داخل مساحة العرض")
        self.fit_btn.clicked.connect(self.fit_in_view)

        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setFixedWidth(30)
        self.zoom_in_btn.setToolTip("تكبير")
        self.zoom_in_btn.clicked.connect(lambda: self.view.scale(1.2, 1.2))

        for w in (self.prev_btn, self.page_lbl, self.next_btn, self.zoom_out_btn, self.fit_btn, self.zoom_in_btn):
            bar.addWidget(w)
        layout.addLayout(bar)

        # Graphics scene
        self.scene = QGraphicsScene(self)
        self.view = _ZoomableGraphicsView(self)
        self.view.setScene(self.scene)
        self._pix_item: Optional[QGraphicsPixmapItem] = None
        layout.addWidget(self.view, 1)

        self.info_lbl = QLabel("أضف ملف PDF واضغط (تحديث المعاينة الحية) لمشاهدة تخطيط الطباعة الفعلي")
        self.info_lbl.setAlignment(Qt.AlignCenter)
        self.info_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        layout.addWidget(self.info_lbl)

    def load_pdf(self, source: Path | bytes, info_text: str = "", keep_page: bool = False) -> None:
        if not PYMUPDF_OK:
            self.info_lbl.setText("PyMuPDF غير مثبت للمعاينة البصرية.")
            return
        self.clear()
        try:
            if isinstance(source, bytes):
                self._doc = pymupdf.open(stream=source, filetype="pdf")
            else:
                self._doc = pymupdf.open(str(source))
            if not keep_page or self._page_idx >= len(self._doc):
                self._page_idx = 0
            if info_text:
                self.info_lbl.setText(info_text)
            self._render_current()
        except Exception as exc:
            self.info_lbl.setText(f"تعذّر عرض المعاينة: {exc}")

    def clear(self) -> None:
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
            self._doc = None
        self.scene.clear()
        self._pix_item = None
        self.page_lbl.setText("—")

    def prev_page(self) -> None:
        if self._doc and self._page_idx > 0:
            self._page_idx -= 1
            self._render_current()

    def next_page(self) -> None:
        if self._doc and self._page_idx < len(self._doc) - 1:
            self._page_idx += 1
            self._render_current()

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

    def _render_current(self) -> None:
        if not self._doc or len(self._doc) == 0:
            return
        total = len(self._doc)
        page = self._doc[self._page_idx]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), alpha=False)
        qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        pm = QPixmap.fromImage(qimg)

        self.scene.clear()
        self._pix_item = self.scene.addPixmap(pm)
        self.scene.setSceneRect(self._pix_item.boundingRect())
        self.fit_in_view()

        if self._mode == "sheet":
            sheet_no = (self._page_idx // 2) + 1
            side = "أمام" if (self._page_idx % 2 == 0) else "خلف"
            self.page_lbl.setText(f"ورقة {sheet_no} ({side}) — {self._page_idx + 1}/{total}")
        elif self._mode == "cover":
            if total == 1:
                self.page_lbl.setText("غلاف ملتف كامل (Front + Spine + Back)")
            else:
                lbl = "الغلاف الأمامي" if self._page_idx == 0 else "الغلاف الخلفي"
                self.page_lbl.setText(f"{lbl} ({self._page_idx + 1}/{total})")
        else:
            self.page_lbl.setText(f"{self._page_idx + 1} / {total}")

        self.prev_btn.setEnabled(self._page_idx > 0)
        self.next_btn.setEnabled(self._page_idx < total - 1)
