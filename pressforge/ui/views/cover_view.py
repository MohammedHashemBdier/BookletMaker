"""Smart Cover Studio View: 6 templates, live preview, PDF palette extraction, eyedropper, & Full-Wrap Cover."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable, Optional

from PIL import ImageGrab
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pressforge import PAPER_CALIPER_MM
from pressforge.config.i18n import tr
from pressforge.core.palette import build_theme_from_color, extract_palette_from_pdf
from pressforge.core.pdf_utils import discover_available_fonts
from pressforge.core.preflight import calculate_spine_mm
from pressforge.engines.cover_engine import (
    COVER_TEMPLATES,
    COVER_THEMES,
    generate_cover_pdf,
    generate_full_wrap_cover_pdf,
)
from pressforge.ui.widgets.pdf_preview import PdfPreviewWidget


class _ScreenEyedropper(QWidget):
    """Fullscreen transparent crosshair overlay to pick any pixel color from the screen."""

    color_picked = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setWindowOpacity(0.01)
        self.setCursor(Qt.CrossCursor)
        self.showFullScreen()

    def mousePressEvent(self, event) -> None:
        pt = QCursor.pos()
        self.hide()
        try:
            img = ImageGrab.grab(bbox=(pt.x(), pt.y(), pt.x() + 1, pt.y() + 1))
            r, g, b = img.getpixel((0, 0))[:3]
            self.color_picked.emit(f"#{r:02x}{g:02x}{b:02x}")
        except Exception:
            pass
        self.close()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.close()


class CoverStudioView(QWidget):
    """Side-by-side Smart Cover Studio with instant live visual preview."""

    config_changed = Signal()

    def __init__(
        self,
        settings: dict,
        get_active_pdf: Callable[[], Optional[Path]],
        get_active_page_count: Callable[[], int],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._get_active_pdf = get_active_pdf
        self._get_active_page_count = get_active_page_count
        self._eyedropper: Optional[_ScreenEyedropper] = None
        self._swatch_btns: list[QPushButton] = []

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(260)
        self._preview_timer.timeout.connect(self.refresh_live_preview)

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(10, 10, 10, 10)
        splitter = QSplitter(Qt.Horizontal)
        root_lay.addWidget(splitter, 1)

        # Left: Scrollable settings
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        ctrl_wrap = QWidget()
        ctrl = QVBoxLayout(ctrl_wrap)
        ctrl.setSpacing(10)
        scroll.setWidget(ctrl_wrap)

        # Card 1: Activation & Custom PDF
        g_en = QGroupBox("تفعيل الغلاف وخيارات الصفحات")
        g_en_lay = QVBoxLayout(g_en)
        row_chk = QHBoxLayout()
        self.cb_enabled = QCheckBox("تفعيل الغلاف في الكتيّب")
        self.cb_enabled.setChecked(bool(settings.get("cover_enabled", False)))
        self.cb_front = QCheckBox("غلاف أمامي")
        self.cb_front.setChecked(bool(settings.get("cover_front", True)))
        self.cb_back = QCheckBox("غلاف خلفي")
        self.cb_back.setChecked(bool(settings.get("cover_back", True)))
        self.cb_blank_after = QCheckBox("صفحة بيضاء خلف الغلاف الأمامي")
        self.cb_blank_after.setChecked(bool(settings.get("blank_after_front_cover", True)))
        self.cb_blank_after.setToolTip(tr("tip_blank_after_cover"))
        for c in (self.cb_enabled, self.cb_front, self.cb_back):
            row_chk.addWidget(c)
        row_chk.addStretch()
        g_en_lay.addLayout(row_chk)
        g_en_lay.addWidget(self.cb_blank_after)

        custom_row = QHBoxLayout()
        self.custom_pdf_edit = QLineEdit(str(settings.get("cover_custom_pdf", "")))
        self.custom_pdf_edit.setPlaceholderText("اختياري: ملف PDF جاهز كغلاف بدلاً من الغلاف المُولّد")
        btn_cpdf = QPushButton("ملف PDF...")
        btn_cpdf.clicked.connect(self._pick_custom_pdf)
        btn_cpdf_clr = QPushButton("مسح")
        btn_cpdf_clr.clicked.connect(lambda: self.custom_pdf_edit.clear())
        custom_row.addWidget(self.custom_pdf_edit, 1)
        custom_row.addWidget(btn_cpdf)
        custom_row.addWidget(btn_cpdf_clr)
        g_en_lay.addLayout(custom_row)
        ctrl.addWidget(g_en)

        # Card 2: Text & Metadata
        g_txt = QGroupBox("نصوص الغلاف والبيانات الوصفية")
        f_txt = QFormLayout(g_txt)
        self.title_edit = QLineEdit(str(settings.get("cover_title", "")))
        self.title_edit.setPlaceholderText("اتركه فارغاً لاستخدام اسم الملف ({filename})")
        self.sub_edit = QLineEdit(str(settings.get("cover_subtitle", "")))
        self.author_edit = QLineEdit(str(settings.get("cover_author", "")))
        self.back_edit = QPlainTextEdit(str(settings.get("cover_back_text", "")))
        self.back_edit.setMaximumHeight(68)
        self.edition_edit = QLineEdit(str(settings.get("cover_edition", "")))
        self.date_edit = QLineEdit(str(settings.get("cover_date", "")))
        self.isbn_edit = QLineEdit(str(settings.get("cover_isbn", "")))
        self.qr_edit = QLineEdit(str(settings.get("cover_qr", "")))
        self.qr_edit.setPlaceholderText("رابط URL أو نص لتوليد رمز QR على الغلاف الخلفي")

        f_txt.addRow("العنوان:", self.title_edit)
        f_txt.addRow("العنوان الفرعي:", self.sub_edit)
        f_txt.addRow("المؤلف / الجهة:", self.author_edit)
        f_txt.addRow("نص الغلاف الخلفي:", self.back_edit)
        f_txt.addRow("الطبعة:", self.edition_edit)
        f_txt.addRow("التاريخ:", self.date_edit)
        f_txt.addRow("ISBN / رمز:", self.isbn_edit)
        f_txt.addRow("رمز QR:", self.qr_edit)
        ctrl.addWidget(g_txt)

        # Card 3: Design, Colors, Auto-Palette & Eyedropper
        g_des = QGroupBox("التصميم والألوان الذكية والخطوط")
        f_des = QFormLayout(g_des)

        self.tpl_combo = QComboBox()
        for key, ar_lbl, _en in COVER_TEMPLATES:
            self.tpl_combo.addItem(ar_lbl, key)
        idx_t = self.tpl_combo.findData(settings.get("cover_template", "classic"))
        if idx_t >= 0:
            self.tpl_combo.setCurrentIndex(idx_t)

        self.theme_combo = QComboBox()
        for key, th in COVER_THEMES.items():
            self.theme_combo.addItem(th["label_ar"], key)
        idx_th = self.theme_combo.findData(settings.get("cover_theme", "navy"))
        if idx_th >= 0:
            self.theme_combo.setCurrentIndex(idx_th)

        # Auto-palette & eyedropper actions
        pal_row = QHBoxLayout()
        btn_extract = QPushButton("استخراج ألوان من الـ PDF")
        btn_extract.setObjectName("PrimaryBtn")
        btn_extract.setToolTip(tr("tip_extract_palette"))
        btn_extract.clicked.connect(self._extract_palette_from_active_pdf)

        btn_eye = QPushButton("قطّارة لون من الشاشة")
        btn_eye.setObjectName("AccentBtn")
        btn_eye.setToolTip(tr("tip_eyedropper"))
        btn_eye.clicked.connect(self._launch_eyedropper)
        pal_row.addWidget(btn_extract)
        pal_row.addWidget(btn_eye)

        self.swatches_row = QHBoxLayout()
        self.swatches_lbl = QLabel("لوحة الألوان المستخرجة:")
        self.swatches_lbl.setStyleSheet("font-size: 11px; color: #94a3b8;")
        self.swatches_row.addWidget(self.swatches_lbl)
        self.swatches_row.addStretch()

        self.bg_col_edit = QLineEdit(str(settings.get("cover_bg_color", "")))
        self.bg_col_edit.setPlaceholderText("تلقائي من الثيم أو #RRGGBB")
        btn_bg_col = QPushButton("لون...")
        btn_bg_col.clicked.connect(lambda: self._pick_hex(self.bg_col_edit))
        r_bg = QHBoxLayout()
        r_bg.addWidget(self.bg_col_edit, 1)
        r_bg.addWidget(btn_bg_col)

        self.txt_col_edit = QLineEdit(str(settings.get("cover_text_color", "")))
        self.txt_col_edit.setPlaceholderText("تلقائي من الثيم أو #RRGGBB")
        btn_txt_col = QPushButton("لون...")
        btn_txt_col.clicked.connect(lambda: self._pick_hex(self.txt_col_edit))
        r_txt = QHBoxLayout()
        r_txt.addWidget(self.txt_col_edit, 1)
        r_txt.addWidget(btn_txt_col)

        self.acc_col_edit = QLineEdit(str(settings.get("cover_accent_color", "")))
        self.acc_col_edit.setPlaceholderText("تلقائي أو #RRGGBB")
        btn_acc_col = QPushButton("لون...")
        btn_acc_col.clicked.connect(lambda: self._pick_hex(self.acc_col_edit))
        r_acc = QHBoxLayout()
        r_acc.addWidget(self.acc_col_edit, 1)
        r_acc.addWidget(btn_acc_col)

        # Font selector (auto-loaded from D:\Fonts + Windows Fonts!) + Browse
        self.font_combo = QComboBox()
        self.font_combo.addItem("تلقائي (أفضل خط عربي متاح)", "")
        for f_name, f_path in discover_available_fonts():
            self.font_combo.addItem(f_name, str(f_path))
        self.font_combo.setToolTip("يتم تحميل الخطوط تلقائياً من D:\\Fonts وخطوط ويندوز")
        self.font_edit = QLineEdit(str(settings.get("cover_font", "")))
        self.font_edit.setPlaceholderText("أو مسار خط TTF/OTF مخصص")
        self.font_combo.currentIndexChanged.connect(
            lambda: self.font_edit.setText(self.font_combo.currentData() or "")
        )
        btn_font = QPushButton("تصفح خط...")
        btn_font.clicked.connect(self._pick_font)
        r_font = QHBoxLayout()
        r_font.addWidget(self.font_combo, 1)
        r_font.addWidget(btn_font)

        sizes_row = QHBoxLayout()
        self.sp_title_sz = QSpinBox()
        self.sp_title_sz.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_title_sz.setRange(14, 64)
        self.sp_title_sz.setValue(int(settings.get("cover_title_size", 28)))
        self.sp_sub_sz = QSpinBox()
        self.sp_sub_sz.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_sub_sz.setRange(10, 36)
        self.sp_sub_sz.setValue(int(settings.get("cover_subtitle_size", 15)))
        self.sp_auth_sz = QSpinBox()
        self.sp_auth_sz.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_auth_sz.setRange(9, 32)
        self.sp_auth_sz.setValue(int(settings.get("cover_author_size", 14)))
        sizes_row.addWidget(QLabel("العنوان:"))
        sizes_row.addWidget(self.sp_title_sz)
        sizes_row.addWidget(QLabel("فرعي:"))
        sizes_row.addWidget(self.sp_sub_sz)
        sizes_row.addWidget(QLabel("المؤلف:"))
        sizes_row.addWidget(self.sp_auth_sz)

        # Background image + opacity + logo
        self.bg_img_edit = QLineEdit(str(settings.get("cover_bg_image", "")))
        self.bg_img_edit.setPlaceholderText("صورة خلفية مخصصة للغلاف (PNG/JPG)")
        btn_bimg = QPushButton("صورة...")
        btn_bimg.clicked.connect(self._pick_bg_image)
        btn_bimg_clr = QPushButton("مسح")
        btn_bimg_clr.clicked.connect(lambda: self.bg_img_edit.clear())
        r_bimg = QHBoxLayout()
        r_bimg.addWidget(self.bg_img_edit, 1)
        r_bimg.addWidget(btn_bimg)
        r_bimg.addWidget(btn_bimg_clr)

        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(5, 100)
        self.opacity_slider.setValue(int(float(settings.get("cover_bg_opacity", 0.30)) * 100))
        self.opacity_slider.setToolTip("درجة وضوح صورة الخلفية تحت النص")

        self.logo_edit = QLineEdit(str(settings.get("cover_logo", "")))
        btn_logo = QPushButton("شعار...")
        btn_logo.clicked.connect(self._pick_logo)
        self.logo_pos_combo = QComboBox()
        for k, lbl in [
            ("top-center", "أعلى الوسط"),
            ("top-right", "أعلى اليمين"),
            ("top-left", "أعلى اليسار"),
            ("center", "الوسط"),
            ("bottom-center", "أسفل الوسط"),
        ]:
            self.logo_pos_combo.addItem(lbl, k)
        r_logo = QHBoxLayout()
        r_logo.addWidget(self.logo_edit, 1)
        r_logo.addWidget(btn_logo)
        r_logo.addWidget(self.logo_pos_combo)

        self.cb_border = QCheckBox("إظهار إطار للغلاف")
        self.cb_border.setChecked(bool(settings.get("cover_show_border", True)))

        f_des.addRow("القالب (12 تصميماً):", self.tpl_combo)
        f_des.addRow("الثيم اللوني:", self.theme_combo)
        f_des.addRow(pal_row)
        f_des.addRow(self.swatches_row)
        f_des.addRow("لون الخلفية:", r_bg)
        f_des.addRow("لون النص:", r_txt)
        f_des.addRow("لون التمييز (Accent):", r_acc)
        f_des.addRow("خط الغلاف:", r_font)
        f_des.addRow("أحجام الخطوط:", sizes_row)
        f_des.addRow("صورة الخلفية:", r_bimg)
        f_des.addRow("وضوح الخلفية:", self.opacity_slider)
        f_des.addRow("الشعار وموقعه:", r_logo)
        f_des.addRow(self.cb_border)
        ctrl.addWidget(g_des)

        # Card 4: Full-Wrap Cover (Front + Spine + Back)
        g_wrap = QGroupBox("غلاف ملتف كامل مع الكعب (Full-Wrap Cover)")
        f_wrap = QFormLayout(g_wrap)
        self.gsm_combo = QComboBox()
        for gsm in PAPER_CALIPER_MM:
            self.gsm_combo.addItem(gsm)
        self.sp_spine_mm = QDoubleSpinBox()
        self.sp_spine_mm.setRange(2.0, 80.0)
        self.sp_spine_mm.setSingleStep(0.5)
        self.sp_spine_mm.setValue(8.0)
        self.sp_spine_mm.setSuffix(" mm")
        btn_calc_spine = QPushButton("حساب تلقائي")
        btn_calc_spine.setToolTip("حساب سماكة الكعب بالمليمتر بناءً على عدد صفحات الكتاب ووزن الورق")
        btn_calc_spine.clicked.connect(self._auto_calc_spine)
        r_sp = QHBoxLayout()
        r_sp.addWidget(self.sp_spine_mm, 1)
        r_sp.addWidget(btn_calc_spine)

        btn_preview_wrap = QPushButton("معاينة الغلاف الملتف")
        btn_preview_wrap.clicked.connect(self._preview_full_wrap)
        btn_export_wrap = QPushButton("تصدير غلاف ملتف كامل PDF")
        btn_export_wrap.setObjectName("SuccessBtn")
        btn_export_wrap.setToolTip(tr("tip_full_wrap"))
        btn_export_wrap.clicked.connect(self._export_full_wrap)
        r_wrap_btns = QHBoxLayout()
        r_wrap_btns.addWidget(btn_preview_wrap)
        r_wrap_btns.addWidget(btn_export_wrap)

        f_wrap.addRow("وزن الورق:", self.gsm_combo)
        f_wrap.addRow("سماكة الكعب:", r_sp)
        f_wrap.addRow(r_wrap_btns)
        ctrl.addWidget(g_wrap)
        ctrl.addStretch()

        # Right: Live cover preview
        self.preview = PdfPreviewWidget("معاينة حية للغلاف", mode="cover")
        splitter.addWidget(scroll)
        splitter.addWidget(self.preview)
        splitter.setSizes([640, 480])

        self._wire_live_updates()
        self._schedule_preview()

    def _wire_live_updates(self) -> None:
        for ed in (
            self.title_edit, self.sub_edit, self.author_edit, self.edition_edit,
            self.date_edit, self.isbn_edit, self.qr_edit, self.bg_col_edit,
            self.txt_col_edit, self.acc_col_edit, self.font_edit,
            self.bg_img_edit, self.logo_edit, self.custom_pdf_edit,
        ):
            ed.textChanged.connect(self._schedule_preview)
        self.back_edit.textChanged.connect(self._schedule_preview)
        for cb in (self.tpl_combo, self.theme_combo, self.logo_pos_combo):
            cb.currentIndexChanged.connect(self._schedule_preview)
        for sp in (self.sp_title_sz, self.sp_sub_sz, self.sp_auth_sz):
            sp.valueChanged.connect(self._schedule_preview)
        self.opacity_slider.valueChanged.connect(self._schedule_preview)
        self.cb_border.stateChanged.connect(self._schedule_preview)
        for chk in (self.cb_enabled, self.cb_front, self.cb_back, self.cb_blank_after):
            chk.stateChanged.connect(lambda: self.config_changed.emit())

    def retranslate_ui(self, lang: str) -> None:
        ar = lang == "ar"
        self.cb_enabled.setText("تفعيل الغلاف في الكتيّب" if ar else "Enable Cover in Booklet")
        self.cb_front.setText("غلاف أمامي" if ar else "Front Cover")
        self.cb_back.setText("غلاف خلفي" if ar else "Back Cover")
        self.cb_blank_after.setText("صفحة بيضاء خلف الغلاف الأمامي" if ar else "Blank Page After Front Cover (Duplex Safe)")
        self.cb_border.setText("إظهار إطار للغلاف" if ar else "Show Cover Border")
        cur_tpl = self.tpl_combo.currentData()
        self.tpl_combo.blockSignals(True)
        self.tpl_combo.clear()
        for key, ar_lbl, en_lbl in COVER_TEMPLATES:
            self.tpl_combo.addItem(ar_lbl if ar else en_lbl, key)
        idx = self.tpl_combo.findData(cur_tpl)
        if idx >= 0:
            self.tpl_combo.setCurrentIndex(idx)
        self.tpl_combo.blockSignals(False)
        self.preview.retranslate_ui(lang)

    def _schedule_preview(self) -> None:
        self._preview_timer.start()
        self.config_changed.emit()

    def get_cover_config(self) -> dict:
        return {
            "enabled": self.cb_enabled.isChecked(),
            "front": self.cb_front.isChecked(),
            "back": self.cb_back.isChecked(),
            "template": self.tpl_combo.currentData(),
            "theme": self.theme_combo.currentData(),
            "title": self.title_edit.text().strip(),
            "subtitle": self.sub_edit.text().strip(),
            "author": self.author_edit.text().strip(),
            "back_text": self.back_edit.toPlainText().strip(),
            "edition": self.edition_edit.text().strip(),
            "date": self.date_edit.text().strip(),
            "isbn": self.isbn_edit.text().strip(),
            "qr": self.qr_edit.text().strip(),
            "font_path": self.font_edit.text().strip(),
            "logo_path": self.logo_edit.text().strip(),
            "logo_pos": self.logo_pos_combo.currentData(),
            "custom_pdf": self.custom_pdf_edit.text().strip(),
            "bg_image_path": self.bg_img_edit.text().strip(),
            "bg_opacity": self.opacity_slider.value() / 100.0,
            "bg_color": self.bg_col_edit.text().strip(),
            "text_color": self.txt_col_edit.text().strip(),
            "accent_color": self.acc_col_edit.text().strip(),
            "title_size": self.sp_title_sz.value(),
            "subtitle_size": self.sp_sub_sz.value(),
            "author_size": self.sp_auth_sz.value(),
            "show_border": self.cb_border.isChecked(),
        }

    def refresh_live_preview(self) -> None:
        cfg = self.get_cover_config()
        if cfg["custom_pdf"] and Path(cfg["custom_pdf"]).is_file():
            self.preview.load_pdf(Path(cfg["custom_pdf"]), info_text="غلاف PDF مخصص جاهز", keep_page=True)
            return
        if not cfg["title"]:
            active = self._get_active_pdf()
            cfg["title"] = active.stem if active else "عنوان الكتاب التجريبي"
        try:
            pdf_bytes = generate_cover_pdf(cfg)
            self.preview.load_pdf(pdf_bytes, info_text="معاينة حية للغلاف الأمامي والخلفي", keep_page=True)
        except Exception as exc:
            self.preview.info_lbl.setText(f"تعذّر توليد المعاينة: {exc}")

    def _apply_seed_color(self, hex_col: str) -> None:
        synth = build_theme_from_color(hex_col)
        self.bg_col_edit.setText(synth["bg"])
        self.acc_col_edit.setText(synth["accent"])
        self.txt_col_edit.setText(synth["text"])

    def _extract_palette_from_active_pdf(self) -> None:
        pdf = self._get_active_pdf()
        if not pdf or not pdf.is_file():
            QMessageBox.information(self, "تنبيه", "أضف ملف PDF أولاً في قسم (الكتيّبات والكتب) لاستخراج ألوانه.")
            return
        colors = extract_palette_from_pdf(pdf, page_index=0, num_colors=5)
        for btn in self._swatch_btns:
            btn.deleteLater()
        self._swatch_btns.clear()
        for hex_c in colors:
            b = QPushButton("")
            b.setFixedSize(26, 22)
            b.setToolTip(f"انقر لتوليد ثيم كامل من اللون {hex_c}")
            b.setStyleSheet(f"background-color: {hex_c}; border: 1px solid #ffffff; border-radius: 4px;")
            b.clicked.connect(lambda _=False, c=hex_c: self._apply_seed_color(c))
            self.swatches_row.insertWidget(1, b)
            self._swatch_btns.append(b)
        if colors:
            self._apply_seed_color(colors[0])

    def _launch_eyedropper(self) -> None:
        win = self.window()
        win.showMinimized()
        self._eyedropper = _ScreenEyedropper()
        self._eyedropper.color_picked.connect(lambda hex_c: (win.showNormal(), self._apply_seed_color(hex_c)))
        self._eyedropper.destroyed.connect(lambda: win.showNormal())

    def _auto_calc_spine(self) -> None:
        pages = max(16, self._get_active_page_count())
        mm = calculate_spine_mm(pages, self.gsm_combo.currentText())
        self.sp_spine_mm.setValue(mm)

    def _preview_full_wrap(self) -> None:
        cfg = self.get_cover_config()
        if not cfg["title"]:
            active = self._get_active_pdf()
            cfg["title"] = active.stem if active else "عنوان الكتاب"
        try:
            data = generate_full_wrap_cover_pdf(cfg, 420.94, 595.28, self.sp_spine_mm.value(), bleed_mm=3.0, is_arabic=True)
            self.preview.load_pdf(data, info_text=f"غلاف ملتف كامل — سماكة الكعب {self.sp_spine_mm.value():.1f} mm + تسييل 3 mm")
        except Exception as exc:
            QMessageBox.critical(self, "خطأ", str(exc))

    def _export_full_wrap(self) -> None:
        out_path, _ = QFileDialog.getSaveFileName(self, "حفظ الغلاف الملتف الكامل", "full_wrap_cover.pdf", "PDF Files (*.pdf)")
        if not out_path:
            return
        cfg = self.get_cover_config()
        if not cfg["title"]:
            active = self._get_active_pdf()
            cfg["title"] = active.stem if active else "عنوان الكتاب"
        try:
            data = generate_full_wrap_cover_pdf(cfg, 420.94, 595.28, self.sp_spine_mm.value(), bleed_mm=3.0, is_arabic=True)
            Path(out_path).write_bytes(data)
            QMessageBox.information(self, "تم", f"تم تصدير الغلاف الملتف بنجاح:\n{out_path}")
            if sys.platform == "win32":
                os.startfile(out_path)
        except Exception as exc:
            QMessageBox.critical(self, "خطأ", str(exc))

    def _pick_hex(self, edit: QLineEdit) -> None:
        col = QColorDialog.getColor(parent=self, title="اختر لوناً")
        if col.isValid():
            edit.setText(col.name())

    def _pick_custom_pdf(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "اختر ملف PDF للغلاف", "", "PDF Files (*.pdf)")
        if p:
            self.custom_pdf_edit.setText(p)

    def _pick_font(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "اختر خط TTF/OTF", "", "Fonts (*.ttf *.otf)")
        if p:
            self.font_edit.setText(p)

    def _pick_bg_image(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "اختر صورة خلفية", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if p:
            self.bg_img_edit.setText(p)

    def _pick_logo(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "اختر شعار", "", "Images (*.png *.jpg *.jpeg)")
        if p:
            self.logo_edit.setText(p)
