"""Native Qt Drag & Drop PDF file queue with live cover thumbnails and per-file settings."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pressforge.core.pdf_utils import get_pdf_page_count, render_pdf_page_to_pil


class _PerFileDialog(QDialog):
    def __init__(self, path: Path, title: str, page_range: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"إعدادات مخصصة — {path.name}")
        self.setMinimumWidth(380)
        lay = QFormLayout(self)
        self.title_edit = QLineEdit(title)
        self.title_edit.setPlaceholderText("اتركه فارغاً لاستخدام العنوان العام أو اسم الملف")
        self.range_edit = QLineEdit(page_range)
        self.range_edit.setPlaceholderText("مثال: 1-12, 15, 20-end (فارغ = كل الصفحات)")
        lay.addRow("عنوان الغلاف الخاص:", self.title_edit)
        lay.addRow("نطاق الصفحات:", self.range_edit)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addRow(btns)


class FileQueueWidget(QWidget):
    """Drag-and-drop PDF queue with thumbnails, Ctrl+V paste, reordering, and per-file overrides."""

    files_changed = Signal()
    selection_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.files: list[Path] = []
        self.file_titles: dict[Path, str] = {}
        self.file_ranges: dict[Path, str] = {}
        self._thumb_cache: dict[Path, QIcon] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        self.count_lbl = QLabel("ملفات PDF المختارة (0)")
        self.count_lbl.setStyleSheet("font-weight: 700;")
        hdr.addWidget(self.count_lbl)
        hdr.addStretch()
        hint = QLabel("اسحب الملفات هنا أو Ctrl+V")
        hint.setStyleSheet("color: #94a3b8; font-size: 11px;")
        hdr.addWidget(hint)
        lay.addLayout(hdr)

        self.list_widget = QListWidget()
        self.list_widget.setIconSize(QSize(34, 46))
        self.list_widget.setSelectionMode(QListWidget.ExtendedSelection)
        self.list_widget.setMinimumHeight(130)
        self.list_widget.itemSelectionChanged.connect(self.selection_changed.emit)
        self.list_widget.itemDoubleClicked.connect(self._edit_selected_item)
        self.list_widget.setToolTip(
            "قائمة ملفات PDF — انقر مرتين على أي ملف لتخصيص عنوان غلافه أو نطاق صفحاته،\n"
            "أو اسحب ملفات ومجلدات PDF مباشرة هنا أو الصقها عبر Ctrl+V."
        )
        lay.addWidget(self.list_widget, 1)

        btns = QHBoxLayout()
        self.add_btn = QPushButton("+ ملفات")
        self.add_btn.setObjectName("PrimaryBtn")
        self.add_btn.setToolTip("اختيار ملف PDF أو أكثر من جهازك")
        self.add_btn.clicked.connect(self.pick_files)

        self.folder_btn = QPushButton("+ مجلد")
        self.folder_btn.setToolTip("إضافة جميع ملفات PDF داخل مجلد")
        self.folder_btn.clicked.connect(self.pick_folder)

        self.up_btn = QPushButton("▲ أعلى")
        self.up_btn.setObjectName("IconBtn")
        self.up_btn.setToolTip("تحريك الملف للأعلى (يحدد ترتيب الدمج)")
        self.up_btn.clicked.connect(lambda: self._move(-1))

        self.down_btn = QPushButton("▼ أسفل")
        self.down_btn.setObjectName("IconBtn")
        self.down_btn.setToolTip("تحريك الملف للأسفل")
        self.down_btn.clicked.connect(lambda: self._move(1))

        self.remove_btn = QPushButton("حذف")
        self.remove_btn.setObjectName("IconBtn")
        self.remove_btn.setToolTip("إزالة الملف المحدد من القائمة")
        self.remove_btn.clicked.connect(self.remove_selected)

        self.clear_btn = QPushButton("مسح الكل")
        self.clear_btn.setObjectName("IconBtn")
        self.clear_btn.setToolTip("إفراغ قائمة الملفات بالكامل")
        self.clear_btn.clicked.connect(self.clear_all)

        for b in (self.add_btn, self.folder_btn, self.up_btn, self.down_btn, self.remove_btn, self.clear_btn):
            btns.addWidget(b)
        lay.addLayout(btns)

        paste_sc = QShortcut(QKeySequence.Paste, self)
        paste_sc.activated.connect(self._paste_from_clipboard)

    def retranslate_ui(self, lang: str) -> None:
        ar = lang == "ar"
        self.add_btn.setText("+ إضافة ملفات" if ar else "+ Add PDFs")
        self.folder_btn.setText("+ مجلد" if ar else "+ Folder")
        self.up_btn.setText("▲ أعلى" if ar else "▲ Up")
        self.down_btn.setText("▼ أسفل" if ar else "▼ Down")
        self.remove_btn.setText("حذف" if ar else "Remove")
        self.clear_btn.setText("مسح الكل" if ar else "Clear")
        self.count_lbl.setText(
            f"ملفات PDF المختارة ({len(self.files)})" if ar else f"Queued PDF Files ({len(self.files)})"
        )

    def selected_file(self) -> Optional[Path]:
        items = self.list_widget.selectedItems()
        if items:
            return Path(items[0].data(Qt.UserRole))
        return self.files[0] if self.files else None

    def pick_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "اختر ملفات PDF", "", "PDF Files (*.pdf)")
        if paths:
            self.add_paths([Path(p) for p in paths])

    def pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "اختر مجلد PDF")
        if folder:
            self.add_paths(sorted(Path(folder).glob("*.pdf")))

    def add_paths(self, raw_paths: list[Path]) -> int:
        added = 0
        existing = set(self.files)
        for p in raw_paths:
            if p.is_dir():
                for child in sorted(p.glob("*.pdf")):
                    if child not in existing:
                        self.files.append(child)
                        existing.add(child)
                        added += 1
            elif p.is_file() and p.suffix.lower() == ".pdf" and p not in existing:
                self.files.append(p)
                existing.add(p)
                added += 1
        if added:
            self._refresh()
            self.files_changed.emit()
        return added

    def remove_selected(self) -> None:
        sel = {Path(it.data(Qt.UserRole)) for it in self.list_widget.selectedItems()}
        if not sel:
            return
        self.files = [f for f in self.files if f not in sel]
        for f in sel:
            self.file_titles.pop(f, None)
            self.file_ranges.pop(f, None)
        self._refresh()
        self.files_changed.emit()

    def clear_all(self) -> None:
        self.files.clear()
        self.file_titles.clear()
        self.file_ranges.clear()
        self._refresh()
        self.files_changed.emit()

    def _move(self, delta: int) -> None:
        row = self.list_widget.currentRow()
        if row < 0:
            return
        new_row = row + delta
        if 0 <= new_row < len(self.files):
            self.files[row], self.files[new_row] = self.files[new_row], self.files[row]
            self._refresh()
            self.list_widget.setCurrentRow(new_row)
            self.files_changed.emit()

    def _edit_selected_item(self, item: QListWidgetItem) -> None:
        p = Path(item.data(Qt.UserRole))
        dlg = _PerFileDialog(p, self.file_titles.get(p, ""), self.file_ranges.get(p, ""), self)
        if dlg.exec() == QDialog.Accepted:
            self.file_titles[p] = dlg.title_edit.text().strip()
            self.file_ranges[p] = dlg.range_edit.text().strip()
            self._refresh()
            self.files_changed.emit()

    def _get_thumb(self, path: Path) -> QIcon:
        if path in self._thumb_cache:
            return self._thumb_cache[path]
        img = render_pdf_page_to_pil(path, page_index=0, dpi=36)
        if img is not None:
            rgb = img.convert("RGB")
            qimg = QImage(rgb.tobytes(), rgb.width, rgb.height, rgb.width * 3, QImage.Format_RGB888).copy()
            icon = QIcon(QPixmap.fromImage(qimg))
        else:
            icon = QIcon()
        self._thumb_cache[path] = icon
        return icon

    def _refresh(self) -> None:
        self.list_widget.clear()
        for p in self.files:
            pages = get_pdf_page_count(p)
            size_mb = p.stat().st_size / (1024 * 1024) if p.exists() else 0.0
            extra = []
            if self.file_ranges.get(p):
                extra.append(f"نطاق: {self.file_ranges[p]}")
            if self.file_titles.get(p):
                extra.append(f"عنوان: {self.file_titles[p]}")
            sub = f"{pages} صفحة  •  {size_mb:.1f} MB" + (f"  •  {' | '.join(extra)}" if extra else "")
            item = QListWidgetItem(self._get_thumb(p), f"{p.name}\n{sub}")
            item.setData(Qt.UserRole, str(p))
            self.list_widget.addItem(item)
        self.count_lbl.setText(f"ملفات PDF المختارة ({len(self.files)})")
        if self.files and not self.list_widget.selectedItems():
            self.list_widget.setCurrentRow(0)

    def _paste_from_clipboard(self) -> None:
        cb = QApplication.clipboard()
        md = cb.mimeData()
        if md is None:
            return
        paths: list[Path] = []
        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    paths.append(Path(u.toLocalFile()))
        elif md.hasText():
            for line in md.text().splitlines():
                cand = Path(line.strip().strip('"'))
                if cand.exists():
                    paths.append(cand)
        if paths:
            self.add_paths(paths)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()
