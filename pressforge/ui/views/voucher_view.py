"""Receipt & Serial Voucher Studio View with WYSIWYG Coordinate Placer & Cut-and-Stack N-Up."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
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

from pressforge import CORPORATE_FONTS, DEFAULT_VOUCHER_COLOR, PAPER_SIZES
from pressforge.config.i18n import tr
from pressforge.config.settings import get_app_dir
from pressforge.core.pdf_utils import discover_available_fonts
from pressforge.engines.voucher_engine import (
    CUT_STACK_LAYOUTS,
    SerialField,
    VoucherJobConfig,
    detect_no_anchor,
    format_serial,
    generate_vouchers_pdf,
    load_csv_records,
    render_voucher_preview_bytes,
)
from pressforge.ui.widgets.pdf_preview import PdfPreviewWidget
from pressforge.ui.widgets.placer_canvas import VoucherPlacerWidget


class _VoucherWorker(QThread):
    progress = Signal(int, int)
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, cfg: VoucherJobConfig) -> None:
        super().__init__()
        self._cfg = cfg
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            stats = generate_vouchers_pdf(
                self._cfg,
                progress_cb=lambda d, t: self.progress.emit(d, t),
                cancel_check=lambda: self._cancelled,
            )
            self.finished_ok.emit(stats)
        except InterruptedError:
            self.failed.emit("cancelled")
        except Exception as exc:
            self.failed.emit(str(exc))


class VoucherStudioView(QWidget):
    """Commercial VDP Receipt & Voucher Serial Studio (supports 1M+ pages & Cut-and-Stack N-Up)."""

    def __init__(self, settings: dict, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._worker: Optional[_VoucherWorker] = None
        self._csv_rows: list[dict[str, str]] = []
        self._fields: list[SerialField] = [SerialField(kind="serial", color_hex=DEFAULT_VOUCHER_COLOR)]

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(10, 10, 10, 8)
        root_lay.setSpacing(8)

        splitter = QSplitter(Qt.Horizontal)
        root_lay.addWidget(splitter, 1)

        # Left: Scrollable settings
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        ctrl_wrap = QWidget()
        ctrl = QVBoxLayout(ctrl_wrap)
        ctrl.setSpacing(10)
        scroll.setWidget(ctrl_wrap)

        # 1. Template & Auto-Detect
        g_tpl = QGroupBox("ملف القالب والحقول المطبوعة (Template PDF)")
        f_tpl = QFormLayout(g_tpl)

        default_tpl = self._find_default_template()
        self.tpl_edit = QLineEdit(str(default_tpl) if default_tpl else "")
        self.tpl_edit.setPlaceholderText("اختر ملف template.pdf الخاص بسند القبض أو الفاتورة")
        b_tpl = QPushButton("اختيار...")
        b_tpl.clicked.connect(self._pick_template)
        r_tpl = QHBoxLayout()
        r_tpl.addWidget(self.tpl_edit, 1)
        r_tpl.addWidget(b_tpl)

        r_fields = QHBoxLayout()
        b_auto = QPushButton("كشف تلقائي لموضع No:")
        b_auto.setObjectName("PrimaryBtn")
        b_auto.setToolTip("يكتشف تلقائياً المسافة بين 'No:' و'الرقم:' في قالب شركة الفتح")
        b_auto.clicked.connect(self._auto_detect_anchor)

        self.cb_stub = QCheckBox("+ رقم الكعب (Stub)")
        self.cb_stub.setToolTip("إضافة رقم تسلسلي ثانٍ على كعب الدفتر (اسحبه للموضع المناسب)")
        self.cb_stub.stateChanged.connect(self._sync_fields_list)

        self.cb_qr = QCheckBox("+ رمز QR تسلسلي")
        self.cb_qr.setToolTip("طباعة رمز QR فريد يحمل الرقم التسلسلي لكل سند")
        self.cb_qr.stateChanged.connect(self._sync_fields_list)

        r_fields.addWidget(b_auto)
        r_fields.addWidget(self.cb_stub)
        r_fields.addWidget(self.cb_qr)

        f_tpl.addRow("ملف القالب:", r_tpl)
        f_tpl.addRow("الحقول التفاعلية:", r_fields)
        ctrl.addWidget(g_tpl)

        # 2. Serial Range & Al-Fath Branding
        g_num = QGroupBox("نطاق الترقيم وهوية الطباعة (شركة الفتح)")
        f_num = QFormLayout(g_num)

        r_range = QHBoxLayout()
        self.sp_start = QSpinBox()
        self.sp_start.setRange(0, 10_000_000)
        self.sp_start.setValue(int(settings.get("voucher_start", 1)))
        self.sp_end = QSpinBox()
        self.sp_end.setRange(0, 10_000_000)
        self.sp_end.setValue(int(settings.get("voucher_end", 100)))
        self.sp_step = QSpinBox()
        self.sp_step.setRange(1, 1000)
        self.sp_step.setValue(int(settings.get("voucher_step", 1)))
        r_range.addWidget(QLabel("من:"))
        r_range.addWidget(self.sp_start)
        r_range.addWidget(QLabel("إلى:"))
        r_range.addWidget(self.sp_end)
        r_range.addWidget(QLabel("الخطوة:"))
        r_range.addWidget(self.sp_step)

        r_fmt = QHBoxLayout()
        self.sp_digits = QSpinBox()
        self.sp_digits.setRange(1, 10)
        self.sp_digits.setValue(int(settings.get("voucher_digits", 6)))
        self.prefix_edit = QLineEdit(str(settings.get("voucher_prefix", "")))
        self.prefix_edit.setPlaceholderText("بادئة مثل FATH-")
        self.suffix_edit = QLineEdit(str(settings.get("voucher_suffix", "")))
        self.suffix_edit.setPlaceholderText("لاحقة اختيارية")
        r_fmt.addWidget(QLabel("الخانات:"))
        r_fmt.addWidget(self.sp_digits)
        r_fmt.addWidget(self.prefix_edit)
        r_fmt.addWidget(self.suffix_edit)

        r_ncr = QHBoxLayout()
        self.sp_copies = QSpinBox()
        self.sp_copies.setRange(1, 10)
        self.sp_copies.setValue(int(settings.get("voucher_copies_per_serial", 1)))
        self.sp_copies.setToolTip(tr("tip_copies_per_serial"))
        self.sp_spoilage = QSpinBox()
        self.sp_spoilage.setRange(0, 5000)
        self.sp_spoilage.setValue(int(settings.get("voucher_spoilage_buffer", 0)))
        self.sp_spoilage.setToolTip(tr("tip_spoilage"))
        r_ncr.addWidget(QLabel("نسخ الكربون (NCR):"))
        r_ncr.addWidget(self.sp_copies)
        r_ncr.addWidget(QLabel("احتياطي تالف:"))
        r_ncr.addWidget(self.sp_spoilage)

        r_style = QHBoxLayout()
        self.color_edit = QLineEdit(str(settings.get("voucher_color", DEFAULT_VOUCHER_COLOR)) or DEFAULT_VOUCHER_COLOR)
        b_col = QPushButton("لون...")
        b_col.setObjectName("AccentBtn")
        b_col.clicked.connect(self._pick_color)
        self.font_combo = QComboBox()
        seen_f = set()
        for cf in CORPORATE_FONTS:
            self.font_combo.addItem(cf)
            seen_f.add(cf.lower())
        for f_name, _fp in discover_available_fonts():
            if f_name.lower() not in seen_f:
                self.font_combo.addItem(f_name)
                seen_f.add(f_name.lower())
        self.font_combo.setCurrentText(str(settings.get("voucher_font", "Monadi")))
        self.font_combo.setToolTip("الخطوط المعتمدة (Monadi / AlHadari) + جميع الخطوط من D:\\Fonts وويندوز")
        self.sp_fsize = QDoubleSpinBox()
        self.sp_fsize.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self.sp_fsize.setRange(6.0, 48.0)
        self.sp_fsize.setSingleStep(0.5)
        self.sp_fsize.setValue(float(settings.get("voucher_font_size", 10.5)))
        self.sp_fsize.setSuffix(" pt")
        r_style.addWidget(self.color_edit)
        r_style.addWidget(b_col)
        r_style.addWidget(self.font_combo)
        r_style.addWidget(self.sp_fsize)

        r_prev = QHBoxLayout()
        self.cb_ar_digits = QCheckBox("أرقام عربية (٠١٢٣)")
        self.sample_lbl = QLabel("مثال الرقم: 000001")
        self.sample_lbl.setStyleSheet("font-weight: 700; color: #38bdf8;")
        r_prev.addWidget(self.cb_ar_digits)
        r_prev.addStretch()
        r_prev.addWidget(self.sample_lbl)

        f_num.addRow("النطاق:", r_range)
        f_num.addRow("التنسيق:", r_fmt)
        f_num.addRow("الدفاتر والتالف:", r_ncr)
        f_num.addRow("اللون والخط:", r_style)
        f_num.addRow(r_prev)
        ctrl.addWidget(g_num)

        # 3. Commercial Cut & Stack N-Up
        g_cs = QGroupBox("تخطيط القص والتكديس للمطابع (Cut & Stack N-Up)")
        f_cs = QFormLayout(g_cs)
        r_cs = QHBoxLayout()
        self.grid_combo = QComboBox()
        for k, (c_n, r_n) in CUT_STACK_LAYOUTS.items():
            lbl = "1×1 (سند واحد بالصفحة)" if k == "1x1" else f"{k} ({c_n * r_n} سندات بالورقة — Cut & Stack)"
            self.grid_combo.addItem(lbl, k)
        self.grid_combo.setToolTip(tr("tip_cut_stack"))
        self.sheet_combo = QComboBox()
        for ps in PAPER_SIZES:
            self.sheet_combo.addItem(ps, ps)
        self.cb_cs_crops = QCheckBox("علامات قص المقصلة")
        self.cb_cs_crops.setChecked(True)
        r_cs.addWidget(self.grid_combo, 1)
        r_cs.addWidget(self.sheet_combo)
        r_cs.addWidget(self.cb_cs_crops)
        f_cs.addRow("التوزيع:", r_cs)

        # Optional CSV VDP
        r_csv = QHBoxLayout()
        self.csv_lbl = QLabel("بدون ملف CSV (ترقيم تسلسلي فقط)")
        self.csv_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        b_csv = QPushButton("استيراد CSV...")
        b_csv.setToolTip("استيراد بيانات متغيرة (أسماء، فروع، أكواد) لطباعتها مع كل سند")
        b_csv.clicked.connect(self._import_csv)
        r_csv.addWidget(self.csv_lbl, 1)
        r_csv.addWidget(b_csv)
        f_cs.addRow("بيانات متغيرة:", r_csv)
        ctrl.addWidget(g_cs)

        # 4. Output
        g_out = QGroupBox("ملف الإخراج")
        f_out = QFormLayout(g_out)
        r_out = QHBoxLayout()
        self.out_edit = QLineEdit("")
        self.out_edit.setPlaceholderText("يُحفظ تلقائياً بجانب ملف القالب باسم احترافي")
        b_out = QPushButton("حفظ كـ...")
        b_out.clicked.connect(self._pick_output)
        r_out.addWidget(self.out_edit, 1)
        r_out.addWidget(b_out)

        r_out_chk = QHBoxLayout()
        self.cb_autoname = QCheckBox("تسمية تلقائية احترافية بجانب القالب")
        self.cb_autoname.setChecked(True)
        self.cb_autoopen = QCheckBox("فتح تلقائي بعد التوليد")
        self.cb_autoopen.setChecked(True)
        r_out_chk.addWidget(self.cb_autoname)
        r_out_chk.addWidget(self.cb_autoopen)

        f_out.addRow("المسار:", r_out)
        f_out.addRow(r_out_chk)
        ctrl.addWidget(g_out)
        ctrl.addStretch()

        # Right: Tabbed Interactive Placer + Rendered Live Preview
        self.right_tabs = QTabWidget()
        self.placer = VoucherPlacerWidget()
        self.placer.setToolTip(tr("tip_placer_canvas"))
        self.live_preview = PdfPreviewWidget("معاينة السند المرقّم الفعلي", mode="page")
        self.right_tabs.addTab(self.placer, "تحديد المواضع بالسحب (WYSIWYG)")
        self.right_tabs.addTab(self.live_preview, "معاينة السند الفعلي")

        splitter.addWidget(scroll)
        splitter.addWidget(self.right_tabs)
        splitter.setSizes([650, 480])

        # Pinned Bottom Bar
        bottom = QVBoxLayout()
        self.progress = QProgressBar()
        bottom.addWidget(self.progress)
        act = QHBoxLayout()
        self.status_lbl = QLabel("جاهز لتوليد السندات")
        self.status_lbl.setStyleSheet("color: #94a3b8;")
        act.addWidget(self.status_lbl, 1)

        self.btn_preview = QPushButton("معاينة أول سند")
        self.btn_preview.setObjectName("PrimaryBtn")
        self.btn_preview.clicked.connect(self.refresh_actual_preview)

        self.btn_gen = QPushButton("توليد ملف السندات")
        self.btn_gen.setObjectName("SuccessBtn")
        self.btn_gen.clicked.connect(self.start_generate)

        self.btn_cancel = QPushButton("إلغاء")
        self.btn_cancel.setObjectName("DangerBtn")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_generate)

        for b in (self.btn_preview, self.btn_gen, self.btn_cancel):
            act.addWidget(b)
        bottom.addLayout(act)
        root_lay.addLayout(bottom)

        # Wire live sample & auto-preview updates
        self._auto_preview_timer = QTimer(self)
        self._auto_preview_timer.setSingleShot(True)
        self._auto_preview_timer.setInterval(450)
        self._auto_preview_timer.timeout.connect(lambda: self.refresh_actual_preview(switch_tab=False, silent=True))

        for w in (self.sp_start, self.sp_digits):
            w.valueChanged.connect(self._update_sample)
        for ed in (self.prefix_edit, self.suffix_edit, self.color_edit):
            ed.textChanged.connect(self._update_sample)
        self.cb_ar_digits.stateChanged.connect(self._update_sample)
        self.sp_fsize.valueChanged.connect(self._update_sample)
        self.font_combo.currentIndexChanged.connect(lambda: self._auto_preview_timer.start())
        self.placer.fields_changed.connect(lambda: self._auto_preview_timer.start())

        if default_tpl:
            self._auto_detect_anchor()
        self._update_sample()

    def retranslate_ui(self, lang: str) -> None:
        ar = lang == "ar"
        self.cb_stub.setText("+ رقم الكعب (Stub)" if ar else "+ Stub Serial")
        self.cb_qr.setText("+ رمز QR تسلسلي" if ar else "+ Per-Serial QR")
        self.cb_ar_digits.setText("أرقام عربية (٠١٢٣)" if ar else "Arabic-Indic Digits (٠١٢٣)")
        self.cb_cs_crops.setText("علامات قص المقصلة" if ar else "Guillotine Crop Marks")
        self.cb_autoname.setText("تسمية تلقائية احترافية بجانب القالب" if ar else "Auto-Name Next to Template")
        self.cb_autoopen.setText("فتح تلقائي بعد التوليد" if ar else "Auto-Open After Export")
        self.right_tabs.setTabText(0, "تحديد المواضع بالسحب (WYSIWYG)" if ar else "Drag & Place Fields (WYSIWYG)")
        self.right_tabs.setTabText(1, "معاينة السند الفعلي" if ar else "Rendered Voucher Preview")
        self.btn_preview.setText("معاينة أول سند" if ar else "Preview First Voucher")
        self.btn_gen.setText("توليد ملف السندات" if ar else "Generate Vouchers PDF")
        self.btn_cancel.setText("إلغاء" if ar else "Cancel")
        self.live_preview.retranslate_ui(lang)

    @staticmethod
    def _find_default_template() -> Optional[Path]:
        app_dir = get_app_dir()
        for cand in (app_dir / "template.pdf", app_dir / "سند قبض" / "template.pdf"):
            if cand.is_file():
                return cand
        return None

    def _pick_template(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "اختر ملف قالب السند PDF", "", "PDF Files (*.pdf)")
        if p:
            self.tpl_edit.setText(p)
            self._auto_detect_anchor()

    def _pick_output(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, "حفظ ملف السندات", "سندات_قبض_الفتح.pdf", "PDF Files (*.pdf)")
        if p:
            self.out_edit.setText(p)
            self.cb_autoname.setChecked(False)

    def _pick_color(self) -> None:
        col = QColorDialog.getColor(parent=self, title="اختر لون الترقيم")
        if col.isValid():
            self.color_edit.setText(col.name())

    def _import_csv(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "اختر ملف CSV", "", "CSV Files (*.csv)")
        if not p:
            return
        try:
            self._csv_rows = load_csv_records(Path(p))
            cols = list(self._csv_rows[0].keys()) if self._csv_rows else []
            self.csv_lbl.setText(f"{Path(p).name} ({len(self._csv_rows)} سجل • أعمدة: {', '.join(cols[:4])})")
        except Exception as exc:
            QMessageBox.critical(self, "خطأ", f"تعذّر قراءة CSV:\n{exc}")

    def _auto_detect_anchor(self) -> None:
        tpl = Path(self.tpl_edit.text().strip())
        if not tpl.is_file():
            return
        ax, ay = detect_no_anchor(tpl)
        if not self._fields:
            self._fields = [SerialField(kind="serial", x=ax, y=ay)]
        else:
            self._fields[0].x = ax
            self._fields[0].y = ay
        self._sync_fields_list()
        self.status_lbl.setText(f"تم كشف موضع No: تلقائياً عند (X={ax}, Y={ay})")

    def _sync_fields_list(self) -> None:
        col = self.color_edit.text().strip() or DEFAULT_VOUCHER_COLOR
        fsz = self.sp_fsize.value()
        main_f = self._fields[0] if self._fields else SerialField(kind="serial")
        main_f.color_hex = col
        main_f.font_size = fsz

        existing_stub = next((f for f in self._fields if f.kind == "stub"), None)
        existing_qr = next((f for f in self._fields if f.kind == "qr"), None)

        new_fields = [main_f]
        if self.cb_stub.isChecked():
            stub = existing_stub or SerialField(kind="stub", x=max(60.0, main_f.x - 140.0), y=main_f.y)
            stub.color_hex = col
            stub.font_size = fsz
            new_fields.append(stub)
        if self.cb_qr.isChecked():
            qr = existing_qr or SerialField(kind="qr", x=main_f.x + 110.0, y=main_f.y + 40.0, qr_size=46.0)
            qr.color_hex = col
            new_fields.append(qr)

        self._fields = new_fields
        tpl = Path(self.tpl_edit.text().strip()) if self.tpl_edit.text().strip() else None
        self.placer.set_template_and_fields(tpl, self._fields, sample_text=self._sample_str())

    def _sample_str(self) -> str:
        return format_serial(
            self.sp_start.value(),
            self.sp_digits.value(),
            self.prefix_edit.text(),
            self.suffix_edit.text(),
            self.cb_ar_digits.isChecked(),
        )

    def _update_sample(self) -> None:
        s = self._sample_str()
        self.sample_lbl.setText(f"مثال الرقم: {s}")
        self._sync_fields_list()
        if hasattr(self, "_auto_preview_timer"):
            self._auto_preview_timer.start()

    def _build_job_config(self) -> VoucherJobConfig:
        tpl = Path(self.tpl_edit.text().strip())
        if not tpl.is_file():
            raise ValueError("يرجى اختيار ملف قالب PDF صالح أولاً.")
        start_n = self.sp_start.value()
        end_n = self.sp_end.value()
        if end_n < start_n:
            raise ValueError("رقم النهاية يجب أن يكون أكبر من أو يساوي رقم البداية.")
        digits = max(self.sp_digits.value(), len(str(end_n)))

        out_str = self.out_edit.text().strip()
        if self.cb_autoname.isChecked() or not out_str or "_MEI" in out_str:
            grid = self.grid_combo.currentData()
            grid_tag = f"_{grid}" if grid != "1x1" else ""
            out_path = tpl.parent / f"سندات_قبض_الفتح_{start_n:0{digits}d}_إلى_{end_n:0{digits}d}{grid_tag}.pdf"
            self.out_edit.setText(str(out_path))
        else:
            out_path = Path(out_str)

        return VoucherJobConfig(
            template_path=tpl,
            output_path=out_path,
            start_num=start_n,
            end_num=end_n,
            step=self.sp_step.value(),
            digits=digits,
            prefix=self.prefix_edit.text(),
            suffix=self.suffix_edit.text(),
            copies_per_serial=self.sp_copies.value(),
            spoilage_buffer=self.sp_spoilage.value(),
            font_name=self.font_combo.currentText(),
            arabic_digits=self.cb_ar_digits.isChecked(),
            cut_stack_grid=self.grid_combo.currentData(),
            sheet_size=self.sheet_combo.currentData(),
            crop_marks=self.cb_cs_crops.isChecked(),
            fields=list(self._fields),
            csv_rows=list(self._csv_rows),
        )

    def refresh_actual_preview(self, switch_tab: bool = True, silent: bool = False) -> None:
        try:
            cfg = self._build_job_config()
            pdf_bytes = render_voucher_preview_bytes(cfg)
            self.live_preview.load_pdf(pdf_bytes, info_text=f"معاينة أول سند: {self._sample_str()}", keep_page=True)
            if switch_tab:
                self.right_tabs.setCurrentIndex(1)
        except Exception as exc:
            if not silent:
                QMessageBox.critical(self, "خطأ", str(exc))

    def start_generate(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        try:
            cfg = self._build_job_config()
        except Exception as exc:
            QMessageBox.warning(self, "تنبيه", str(exc))
            return

        self.btn_gen.setEnabled(False)
        self.btn_preview.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setValue(0)
        self.status_lbl.setText("جاري توليد السندات...")

        self._worker = _VoucherWorker(cfg)
        self._worker.progress.connect(lambda d, t: self.progress.setValue(int(d * 100 / max(1, t))))
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def cancel_generate(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self.status_lbl.setText("جاري الإلغاء...")

    def _on_done(self, stats: dict) -> None:
        self.btn_gen.setEnabled(True)
        self.btn_preview.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(100)
        out = str(stats["output_path"])
        self.status_lbl.setText(f"تم توليد {stats['vouchers']:,} سند على {stats['sheets']:,} ورقة ({stats['layout']}).")
        if self.cb_autoopen.isChecked() and sys.platform == "win32":
            try:
                os.startfile(out)
            except Exception:
                pass
        QMessageBox.information(
            self, "تم التوليد بنجاح",
            f"عدد السندات: {stats['vouchers']:,}\nعدد الأوراق: {stats['sheets']:,} ({stats['layout']})\nالمحفوظ في:\n{out}",
        )

    def _on_failed(self, err: str) -> None:
        self.btn_gen.setEnabled(True)
        self.btn_preview.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        if err == "cancelled":
            self.status_lbl.setText("تم الإلغاء.")
        else:
            self.status_lbl.setText("حدث خطأ.")
            QMessageBox.critical(self, "خطأ", err)
