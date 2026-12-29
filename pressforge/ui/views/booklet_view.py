"""Booklet & Book Imposition Studio View with live visual spread preview and background export."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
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
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pressforge import PAPER_SIZES
from pressforge.config.i18n import tr
from pressforge.config.settings import BUILTIN_PRESETS
from pressforge.engines.imposition import build_booklet_bytes, export_booklet_file
from pressforge.ui.widgets.file_queue import FileQueueWidget
from pressforge.ui.widgets.pdf_preview import PdfPreviewWidget


class _BookletExportWorker(QThread):
    progress = Signal(int, int)
    finished_ok = Signal(list)
    failed = Signal(str)

    def __init__(
        self,
        files: list[Path],
        out_dir: Optional[Path],
        config: dict,
        titles: dict[Path, str],
        ranges: dict[Path, str],
    ) -> None:
        super().__init__()
        self._files = files
        self._out_dir = out_dir
        self._config = config
        self._titles = titles
        self._ranges = ranges
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            res = export_booklet_file(
                self._files,
                self._out_dir,
                self._config,
                per_file_titles=self._titles,
                per_file_ranges=self._ranges,
                progress_cb=lambda d, t: self.progress.emit(d, t),
                cancel_check=lambda: self._cancelled,
            )
            self.finished_ok.emit(res)
        except InterruptedError:
            self.failed.emit("cancelled")
        except Exception as exc:
            self.failed.emit(str(exc))


class _PreviewWorker(QThread):
    ready = Signal(bytes, str)
    failed = Signal(str)

    def __init__(self, src: Path, cfg: dict) -> None:
        super().__init__()
        self._src = src
        self._cfg = cfg

    def run(self) -> None:
        try:
            pdf_bytes, stats = build_booklet_bytes(self._src, self._src.stem, self._cfg)
            info = (
                f"{self._src.name}  •  {stats['input_pages']} صفحة → "
                f"{stats['sheets']} ورقة طباعة ({stats['output_pages']} وجه)  •  "
                f"الملازم: {stats['signatures']}"
            )
            self.ready.emit(pdf_bytes, info)
        except Exception as exc:
            self.failed.emit(str(exc))


class BookletStudioView(QWidget):
    """Main Booklet & Imposition workspace with live visual sheet preview."""

    active_file_changed = Signal()

    def __init__(
        self,
        settings: dict,
        get_cover_config: Callable[[], dict],
        get_blank_after_cover: Callable[[], bool],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._get_cover_config = get_cover_config
        self._get_blank_after_cover = get_blank_after_cover
        self._out_dir: Optional[Path] = Path(settings["out_dir"]) if settings.get("out_dir") and Path(settings["out_dir"]).is_dir() else None
        self._worker: Optional[_BookletExportWorker] = None
        self._preview_worker: Optional[_PreviewWorker] = None
        self._auto_preview_timer = QTimer(self)
        self._auto_preview_timer.setSingleShot(True)
        self._auto_preview_timer.setInterval(450)
        self._auto_preview_timer.timeout.connect(self._run_auto_preview)

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(10, 10, 10, 8)
        root_lay.setSpacing(8)

        # Guided Step Banner for New Users
        banner = QFrame()
        banner.setObjectName("StepBanner")
        b_lay = QHBoxLayout(banner)
        b_lay.setContentsMargins(10, 4, 10, 4)
        self.guide_lbl = QLabel(
            "① أضف ملفات PDF أو اسحبها هنا   ←   ② اختر مقاس الورق ونظام الكتيّب (أو قالباً جاهزاً)   ←   ③ اضغط (معاينة حية) ثم (تصدير الكل)"
        )
        self.guide_lbl.setStyleSheet("font-weight: 600; color: #93c5fd;")
        b_lay.addWidget(self.guide_lbl)
        root_lay.addWidget(banner)

        # Top Quick Presets bar
        preset_bar = QHBoxLayout()
        self.preset_lbl = QLabel("قالب إعدادات سريع (Preset):")
        preset_bar.addWidget(self.preset_lbl)
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("— اختر قالباً جاهزاً —", "")
        for k, pdata in BUILTIN_PRESETS.items():
            if k != "alfath_vouchers":
                self.preset_combo.addItem(pdata["label_ar"], k)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_bar.addWidget(self.preset_combo, 1)
        root_lay.addLayout(preset_bar)

        # Main Split Pane
        splitter = QSplitter(Qt.Horizontal)
        root_lay.addWidget(splitter, 1)

        # Left: Organized 3-SubTab Panel (Clean & Beginner-Friendly!)
        self.sub_tabs = QTabWidget()

        def _make_tab() -> tuple[QScrollArea, QVBoxLayout]:
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            w_in = QWidget()
            v_in = QVBoxLayout(w_in)
            v_in.setSpacing(10)
            sc.setWidget(w_in)
            return sc, v_in

        t1_scroll, t1 = _make_tab()
        t2_scroll, t2 = _make_tab()
        t3_scroll, t3 = _make_tab()
        self.sub_tabs.addTab(t1_scroll, "① الملفات والتخطيط")
        self.sub_tabs.addTab(t2_scroll, "② الترقيم والعلامات")
        self.sub_tabs.addTab(t3_scroll, "③ الإخراج والأمان")

        # 1. File Queue -> Tab 1
        self.g_files = QGroupBox("قائمة ملفات PDF (سحب وإفلات / Ctrl+V)")
        gf_lay = QVBoxLayout(self.g_files)
        self.file_queue = FileQueueWidget()
        self.file_queue.files_changed.connect(self.active_file_changed.emit)
        self.file_queue.selection_changed.connect(self.active_file_changed.emit)
        gf_lay.addWidget(self.file_queue)

        merge_row = QHBoxLayout()
        self.cb_merge = QCheckBox("دمج جميع الملفات في كتيّب واحد")
        self.cb_merge.setChecked(bool(settings.get("merge_files", False)))
        self.cb_merge.setToolTip(tr("tip_merge_files"))
        self.cb_chap_odd = QCheckBox("بدء كل ملف من صفحة يمنى")
        self.cb_chap_odd.setChecked(bool(settings.get("chapter_right_start", False)))
        merge_row.addWidget(self.cb_merge)
        merge_row.addWidget(self.cb_chap_odd)
        gf_lay.addLayout(merge_row)
        t1.addWidget(self.g_files)

        # 2. Imposition & Print Geometry -> Tab 1
        self.g_imp = QGroupBox("تخطيط الطباعة وفرض الصفحات (Imposition)")
        f_imp = QFormLayout(self.g_imp)

        self.paper_combo = QComboBox()
        for ps in list(PAPER_SIZES.keys()) + ["Custom"]:
            self.paper_combo.addItem(ps, ps)
        self.paper_combo.setCurrentText(settings.get("paper_size", "A4"))

        self.mode_combo = QComboBox()
        for key, lbl in [
            ("saddle_stitch", "Saddle-Stitch — كتيّب بدبوس منتصف"),
            ("signatures", "Signatures — ملازم للكتب السميكة"),
            ("perfect_bound", "Perfect Bound — تجليد حراري (غراء)"),
        ]:
            self.mode_combo.addItem(lbl, key)
        self.mode_combo.setToolTip(tr("tip_mode"))

        self.sig_combo = QComboBox()
        for val, lbl in [(0, "تلقائي (كتيّب واحد)"), (8, "8 صفحات / ملزمة"), (16, "16 صفحة / ملزمة"), (32, "32 صفحة / ملزمة")]:
            self.sig_combo.addItem(lbl, val)

        self.dir_combo = QComboBox()
        self.dir_combo.addItem("عربي (من اليمين لليسار — RTL)", "arabic")
        self.dir_combo.addItem("إنجليزي (من اليسار لليمين — LTR)", "english")
        self.dir_combo.setToolTip(tr("tip_direction"))

        self.duplex_combo = QComboBox()
        self.duplex_combo.addItem("قلب على الحافة القصيرة (Short-Edge — افتراضي)", "short_edge")
        self.duplex_combo.addItem("قلب على الحافة الطويلة (Long-Edge — تدوير الظهر 180°)", "long_edge")
        self.duplex_combo.setToolTip(tr("tip_duplex"))

        f_imp.addRow("مقاس الورق:", self.paper_combo)
        f_imp.addRow("نظام التجميع:", self.mode_combo)
        f_imp.addRow("حجم الملزمة:", self.sig_combo)
        f_imp.addRow("اتجاه الكتاب:", self.dir_combo)
        f_imp.addRow("قلب الوجهين:", self.duplex_combo)
        t1.addWidget(self.g_imp)
        t1.addStretch()

        # Tab 2: Marks, Margins, Creep & Page Numbering
        self.g_marks = QGroupBox("الهوامش وتعويض الزحف والعلامات المطبعية")
        f_marks = QFormLayout(self.g_marks)
        margins_row = QHBoxLayout()
        self.sp_spine = QDoubleSpinBox()
        self.sp_spine.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_spine.setRange(0.0, 60.0)
        self.sp_spine.setValue(float(settings.get("spine_margin", 15.0)))
        self.sp_spine.setSuffix(" pt")
        self.sp_spine.setToolTip(tr("tip_spine_margin"))

        self.sp_creep = QDoubleSpinBox()
        self.sp_creep.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_creep.setRange(0.0, 12.0)
        self.sp_creep.setSingleStep(0.25)
        self.sp_creep.setValue(float(settings.get("creep", 0.0)))
        self.sp_creep.setSuffix(" mm")
        self.sp_creep.setToolTip(tr("tip_creep"))

        self.sp_bleed = QDoubleSpinBox()
        self.sp_bleed.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_bleed.setRange(0.0, 10.0)
        self.sp_bleed.setSingleStep(0.5)
        self.sp_bleed.setValue(float(settings.get("bleed_mm", 0.0)))
        self.sp_bleed.setSuffix(" mm")
        self.sp_bleed.setToolTip(tr("tip_bleed"))

        margins_row.addWidget(QLabel("الكعب:"))
        margins_row.addWidget(self.sp_spine)
        margins_row.addWidget(QLabel("الزحف:"))
        margins_row.addWidget(self.sp_creep)
        margins_row.addWidget(QLabel("التسييل:"))
        margins_row.addWidget(self.sp_bleed)

        marks_row = QHBoxLayout()
        self.cb_fold = QCheckBox("خط الطيّ")
        self.cb_fold.setChecked(bool(settings.get("fold_line", True)))
        self.cb_fold.setToolTip(tr("tip_fold_line"))
        self.cb_crop = QCheckBox("علامات القص")
        self.cb_crop.setChecked(bool(settings.get("crop_marks", False)))
        self.cb_crop.setToolTip(tr("tip_crop_marks"))
        self.cb_reg = QCheckBox("علامات التسجيل")
        self.cb_reg.setChecked(bool(settings.get("reg_marks", False)))
        self.cb_reg.setToolTip(tr("tip_reg_marks"))
        self.cb_rot = QCheckBox("تدوير تلقائي")
        self.cb_rot.setChecked(bool(settings.get("auto_rotate", True)))
        for c in (self.cb_fold, self.cb_crop, self.cb_reg, self.cb_rot):
            marks_row.addWidget(c)
        marks_row.addStretch()

        f_marks.addRow("الهوامش والزحف:", margins_row)
        f_marks.addRow("العلامات:", marks_row)
        t2.addWidget(self.g_marks)

        # Page Numbering -> Tab 2
        self.g_num = QGroupBox("ترقيم الصفحات والاستثناءات")
        f_num = QFormLayout(self.g_num)
        r_num_top = QHBoxLayout()
        self.cb_nums = QCheckBox("إضافة ترقيم صفحات")
        self.cb_nums.setChecked(bool(settings.get("page_numbers", False)))
        self.cb_ar_digits = QCheckBox("أرقام عربية (١، ٢، ٣)")
        self.cb_ar_digits.setChecked(bool(settings.get("page_number_arabic_digits", False)))
        r_num_top.addWidget(self.cb_nums)
        r_num_top.addWidget(self.cb_ar_digits)
        r_num_top.addStretch()

        r_num_fmt = QHBoxLayout()
        self.sp_num_start = QSpinBox()
        self.sp_num_start.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_num_start.setRange(1, 9999)
        self.sp_num_start.setValue(int(settings.get("page_number_start", 1)))
        self.fmt_combo = QComboBox()
        self.fmt_combo.setEditable(True)
        self.fmt_combo.addItems(["{n}", "- {n} -", "{n} / {total}"])
        self.pos_combo = QComboBox()
        self.pos_combo.addItem("أسفل الوسط", "bottom_center")
        self.pos_combo.addItem("أسفل خارجي", "bottom_outer")
        self.pos_combo.addItem("أعلى خارجي", "top_outer")
        r_num_fmt.addWidget(QLabel("بداية:"))
        r_num_fmt.addWidget(self.sp_num_start)
        r_num_fmt.addWidget(QLabel("الصيغة:"))
        r_num_fmt.addWidget(self.fmt_combo)
        r_num_fmt.addWidget(self.pos_combo)

        r_skip = QHBoxLayout()
        self.cb_skip_cov = QCheckBox("تجاهل الغلاف")
        self.cb_skip_cov.setChecked(bool(settings.get("skip_num_covers", True)))
        self.cb_skip_cov.setToolTip(tr("tip_skip_num_covers"))
        self.cb_skip_blank = QCheckBox("تجاهل الصفحات الفارغة")
        self.cb_skip_blank.setChecked(bool(settings.get("skip_num_blanks", True)))
        self.cb_skip_blank.setToolTip(tr("tip_skip_num_blanks"))
        r_skip.addWidget(self.cb_skip_cov)
        r_skip.addWidget(self.cb_skip_blank)
        r_skip.addStretch()

        self.skip_pages_edit = QLineEdit(str(settings.get("skip_num_pages", "")))
        self.skip_pages_edit.setPlaceholderText("مثال: 1,2,5-7")
        self.skip_pages_edit.setToolTip(tr("tip_skip_num_pages"))

        f_num.addRow(r_num_top)
        f_num.addRow("التنسيق والموضع:", r_num_fmt)
        f_num.addRow("الاستثناءات:", r_skip)
        f_num.addRow("تجاهل صفحات محددة:", self.skip_pages_edit)
        t2.addWidget(self.g_num)
        t2.addStretch()

        # Tab 3: Output & Security
        self.g_out = QGroupBox("الإخراج والأمان")
        f_out = QFormLayout(self.g_out)
        r_odir = QHBoxLayout()
        self.out_dir_lbl = QLineEdit(str(self._out_dir) if self._out_dir else "")
        self.out_dir_lbl.setReadOnly(True)
        self.out_dir_lbl.setPlaceholderText("بجانب الملفات الأصلية")
        b_odir = QPushButton("مجلد...")
        b_odir.clicked.connect(self._pick_out_dir)
        b_oreset = QPushButton("افتراضي")
        b_oreset.clicked.connect(lambda: (setattr(self, "_out_dir", None), self.out_dir_lbl.clear()))
        r_odir.addWidget(self.out_dir_lbl, 1)
        r_odir.addWidget(b_odir)
        r_odir.addWidget(b_oreset)

        self.tpl_name_edit = QLineEdit(str(settings.get("filename_template", "{name}_كتيب")))
        self.pass_edit = QLineEdit(str(settings.get("password", "")))
        self.pass_edit.setEchoMode(QLineEdit.Password)
        self.pass_edit.setPlaceholderText("اختياري: حماية ملف PDF بكلمة مرور")

        r_opts = QHBoxLayout()
        self.cb_compress = QCheckBox("ضغط الملف")
        self.cb_compress.setChecked(bool(settings.get("compress", False)))
        self.cb_bookmarks = QCheckBox("فهرس Bookmarks")
        self.cb_bookmarks.setChecked(bool(settings.get("bookmarks", True)))
        self.cb_auto_open = QCheckBox("فتح تلقائي بعد التصدير")
        self.cb_auto_open.setChecked(bool(settings.get("auto_open", True)))
        for c in (self.cb_compress, self.cb_bookmarks, self.cb_auto_open):
            r_opts.addWidget(c)
        r_opts.addStretch()

        f_out.addRow("مجلد الحفظ:", r_odir)
        f_out.addRow("قالب الاسم:", self.tpl_name_edit)
        f_out.addRow("كلمة المرور:", self.pass_edit)
        f_out.addRow(r_opts)
        t3.addWidget(self.g_out)
        t3.addStretch()

        # Right: Live Sheet Preview
        self.preview = PdfPreviewWidget("المعاينة البصرية الحية للورق (أمام / خلف)", mode="sheet")
        splitter.addWidget(self.sub_tabs)
        splitter.addWidget(self.preview)
        splitter.setSizes([610, 500])

        # Pinned Bottom Action Bar (always visible!)
        bottom = QVBoxLayout()
        self.progress = QProgressBar()
        self.progress.setValue(0)
        bottom.addWidget(self.progress)

        act_row = QHBoxLayout()
        self.status_lbl = QLabel("جاهز للعمل")
        self.status_lbl.setStyleSheet("color: #94a3b8;")
        act_row.addWidget(self.status_lbl, 1)

        self.btn_preview = QPushButton("تحديث المعاينة الحية (F5)")
        self.btn_preview.setObjectName("PrimaryBtn")
        self.btn_preview.clicked.connect(self.refresh_live_preview)

        self.btn_export = QPushButton("تصدير الكل")
        self.btn_export.setObjectName("SuccessBtn")
        self.btn_export.clicked.connect(self.start_export)

        self.btn_cancel = QPushButton("إلغاء")
        self.btn_cancel.setObjectName("DangerBtn")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_export)

        for b in (self.btn_preview, self.btn_export, self.btn_cancel):
            act_row.addWidget(b)
        bottom.addLayout(act_row)
        root_lay.addLayout(bottom)

        self._wire_auto_preview()

    def _wire_auto_preview(self) -> None:
        self.file_queue.files_changed.connect(self.schedule_auto_preview)
        self.file_queue.selection_changed.connect(self.schedule_auto_preview)
        for cb in (self.paper_combo, self.mode_combo, self.sig_combo, self.dir_combo, self.duplex_combo, self.pos_combo):
            cb.currentIndexChanged.connect(self.schedule_auto_preview)
        self.fmt_combo.currentTextChanged.connect(self.schedule_auto_preview)
        for sp in (self.sp_spine, self.sp_creep, self.sp_bleed, self.sp_num_start):
            sp.valueChanged.connect(self.schedule_auto_preview)
        for chk in (
            self.cb_fold, self.cb_crop, self.cb_reg, self.cb_rot,
            self.cb_nums, self.cb_ar_digits, self.cb_skip_cov, self.cb_skip_blank,
        ):
            chk.stateChanged.connect(self.schedule_auto_preview)
        self.skip_pages_edit.textChanged.connect(self.schedule_auto_preview)

    def schedule_auto_preview(self) -> None:
        if self.file_queue.selected_file() is not None:
            self._auto_preview_timer.start()

    def _run_auto_preview(self) -> None:
        self.refresh_live_preview(silent=True)

    def retranslate_ui(self, lang: str) -> None:
        ar = lang == "ar"
        self.guide_lbl.setText(
            "① أضف ملفات PDF أو اسحبها هنا   ←   ② اختر مقاس الورق ونظام الكتيّب (أو قالباً جاهزاً)   ←   ③ اضغط (معاينة حية) ثم (تصدير الكل)"
            if ar else
            "① Add or drag PDF files   →   ② Choose paper & booklet layout (or a Quick Preset)   →   ③ Click (Live Preview) then (Export All)"
        )
        self.preset_lbl.setText("قالب إعدادات سريع (Preset):" if ar else "Quick Print Preset:")
        self.sub_tabs.setTabText(0, "① الملفات والتخطيط" if ar else "① Files & Layout")
        self.sub_tabs.setTabText(1, "② الترقيم والعلامات" if ar else "② Marks & Numbers")
        self.sub_tabs.setTabText(2, "③ الإخراج والأمان" if ar else "③ Output & Security")
        self.g_files.setTitle("قائمة ملفات PDF (سحب وإفلات / Ctrl+V)" if ar else "PDF File Queue (Drag & Drop / Ctrl+V)")
        self.g_imp.setTitle("تخطيط الطباعة وفرض الصفحات (Imposition)" if ar else "Print Layout & Imposition")
        self.g_marks.setTitle("الهوامش وتعويض الزحف والعلامات المطبعية" if ar else "Margins, Creep & Prepress Marks")
        self.g_num.setTitle("ترقيم الصفحات والاستثناءات" if ar else "Page Numbering & Exclusions")
        self.g_out.setTitle("الإخراج والأمان" if ar else "Output & Security")
        self.cb_merge.setText("دمج جميع الملفات في كتيّب واحد" if ar else "Merge all PDFs into one booklet")
        self.cb_chap_odd.setText("بدء كل ملف من صفحة يمنى" if ar else "Start each file on odd page")
        self.cb_fold.setText("خط الطيّ" if ar else "Fold Line")
        self.cb_crop.setText("علامات القص" if ar else "Crop Marks")
        self.cb_reg.setText("علامات التسجيل" if ar else "Registration Marks")
        self.cb_rot.setText("تدوير تلقائي" if ar else "Auto-Rotate")
        self.cb_nums.setText("إضافة ترقيم صفحات" if ar else "Add Page Numbers")
        self.cb_ar_digits.setText("أرقام عربية (١، ٢، ٣)" if ar else "Arabic-Indic Digits (١،٢،٣)")
        self.cb_skip_cov.setText("تجاهل الغلاف" if ar else "Skip Covers")
        self.cb_skip_blank.setText("تجاهل الصفحات الفارغة" if ar else "Skip Blank Pages")
        self.cb_compress.setText("ضغط الملف" if ar else "Compress PDF")
        self.cb_bookmarks.setText("فهرس Bookmarks" if ar else "PDF Bookmarks")
        self.cb_auto_open.setText("فتح تلقائي بعد التصدير" if ar else "Auto-Open After Export")
        self.btn_preview.setText("تحديث المعاينة الحية (F5)" if ar else "Refresh Live Preview (F5)")
        self.btn_export.setText("تصدير الكل" if ar else "Export All")
        self.btn_cancel.setText("إلغاء" if ar else "Cancel")
        self.file_queue.retranslate_ui(lang)
        self.preview.retranslate_ui(lang)

    def _apply_preset(self) -> None:
        key = self.preset_combo.currentData()
        if not key or key not in BUILTIN_PRESETS:
            return
        p = BUILTIN_PRESETS[key]
        if "paper_size" in p:
            self.paper_combo.setCurrentText(p["paper_size"])
        if "mode" in p:
            idx = self.mode_combo.findData(p["mode"])
            if idx >= 0:
                self.mode_combo.setCurrentIndex(idx)
        if "signature_size" in p:
            idx = self.sig_combo.findData(p["signature_size"])
            if idx >= 0:
                self.sig_combo.setCurrentIndex(idx)
        if "spine_margin" in p:
            self.sp_spine.setValue(float(p["spine_margin"]))
        if "creep" in p:
            self.sp_creep.setValue(float(p["creep"]))
        if "bleed_mm" in p:
            self.sp_bleed.setValue(float(p["bleed_mm"]))
        if "fold_line" in p:
            self.cb_fold.setChecked(bool(p["fold_line"]))
        if "crop_marks" in p:
            self.cb_crop.setChecked(bool(p["crop_marks"]))
        if "reg_marks" in p:
            self.cb_reg.setChecked(bool(p["reg_marks"]))
        self.status_lbl.setText(f"تم تطبيق القالب: {p['label_ar']}")

    def _pick_out_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "اختر مجلد الحفظ")
        if d:
            self._out_dir = Path(d)
            self.out_dir_lbl.setText(d)

    def collect_config(self) -> dict:
        cover_cfg = self._get_cover_config()
        return {
            "paper_size": self.paper_combo.currentData(),
            "mode": self.mode_combo.currentData(),
            "signature_size": self.sig_combo.currentData(),
            "direction": self.dir_combo.currentData(),
            "duplex_flip": self.duplex_combo.currentData(),
            "spine_margin": self.sp_spine.value(),
            "creep": self.sp_creep.value(),
            "bleed_mm": self.sp_bleed.value(),
            "fold_line": self.cb_fold.isChecked(),
            "crop_marks": self.cb_crop.isChecked(),
            "reg_marks": self.cb_reg.isChecked(),
            "auto_rotate": self.cb_rot.isChecked(),
            "merge_files": self.cb_merge.isChecked(),
            "chapter_right_start": self.cb_chap_odd.isChecked(),
            "page_numbers": self.cb_nums.isChecked(),
            "page_number_start": self.sp_num_start.value(),
            "page_number_format": self.fmt_combo.currentText(),
            "page_number_position": self.pos_combo.currentData(),
            "page_number_arabic_digits": self.cb_ar_digits.isChecked(),
            "skip_num_covers": self.cb_skip_cov.isChecked(),
            "skip_num_blanks": self.cb_skip_blank.isChecked(),
            "skip_num_pages": self.skip_pages_edit.text().strip(),
            "blank_after_front_cover": self._get_blank_after_cover(),
            "compress": self.cb_compress.isChecked(),
            "bookmarks": self.cb_bookmarks.isChecked(),
            "auto_open": self.cb_auto_open.isChecked(),
            "password": self.pass_edit.text(),
            "filename_template": self.tpl_name_edit.text().strip() or "{name}_كتيب",
            "cover": cover_cfg if cover_cfg.get("enabled") else None,
        }

    def refresh_live_preview(self, silent: bool = False) -> None:
        src = self.file_queue.selected_file()
        if not src or not src.is_file():
            if not silent:
                QMessageBox.information(self, "تنبيه", "أضف ملف PDF واحداً على الأقل لعرض المعاينة الحية.")
            return
        if self._preview_worker and self._preview_worker.isRunning():
            # Reschedule once current background preview finishes
            self._auto_preview_timer.start()
            return
        cfg = self.collect_config()
        cfg["page_range"] = self.file_queue.file_ranges.get(src, "")
        if cfg["cover"] and self.file_queue.file_titles.get(src):
            cfg["cover"] = dict(cfg["cover"])
            cfg["cover"]["title"] = self.file_queue.file_titles[src]

        self.status_lbl.setText("جاري تحديث المعاينة تلقائياً...")
        worker = _PreviewWorker(src, cfg)
        self._preview_worker = worker
        worker.ready.connect(lambda data, info: (
            self.preview.load_pdf(data, info_text=info, keep_page=True),
            self.status_lbl.setText("تم تحديث المعاينة الحية تلقائياً."),
        ))
        worker.failed.connect(lambda err: (
            self.status_lbl.setText(f"تعذّرت المعاينة: {err}"),
            None if silent else QMessageBox.critical(self, "خطأ في المعاينة", err),
        ))
        worker.start()

    def start_export(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        if not self.file_queue.files:
            QMessageBox.warning(self, "تنبيه", "أضف ملف PDF واحداً على الأقل أولاً!")
            return
        cfg = self.collect_config()
        self.btn_export.setEnabled(False)
        self.btn_preview.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setValue(0)
        self.status_lbl.setText("جاري التحويل والتصدير...")

        self._worker = _BookletExportWorker(
            list(self.file_queue.files),
            self._out_dir,
            cfg,
            dict(self.file_queue.file_titles),
            dict(self.file_queue.file_ranges),
        )
        self._worker.progress.connect(lambda d, t: self.progress.setValue(int(d * 100 / max(1, t))))
        self._worker.finished_ok.connect(self._on_export_done)
        self._worker.failed.connect(self._on_export_failed)
        self._worker.start()

    def cancel_export(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self.status_lbl.setText("جاري الإلغاء...")

    def _on_export_done(self, results: list) -> None:
        self.btn_export.setEnabled(True)
        self.btn_preview.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(100)
        paths = [str(p) for p, _s in results]
        self.status_lbl.setText(f"اكتمل تصدير {len(paths)} ملف بنجاح!")
        if self.cb_auto_open.isChecked() and paths and sys.platform == "win32":
            try:
                os.startfile(paths[0])
            except Exception:
                pass
        QMessageBox.information(self, "اكتمل التحويل", "تم تصدير الملفات بنجاح:\n" + "\n".join(paths))

    def _on_export_failed(self, err: str) -> None:
        self.btn_export.setEnabled(True)
        self.btn_preview.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        if err == "cancelled":
            self.status_lbl.setText("تم إلغاء العملية.")
        else:
            self.status_lbl.setText("حدث خطأ أثناء التحويل.")
            QMessageBox.critical(self, "خطأ", err)
