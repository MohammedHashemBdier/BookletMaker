"""Pre-Press Preflight Analyzer & Paper/Spine Calculator View."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pressforge import PAPER_CALIPER_MM
from pressforge.core.preflight import analyze_pdf, calculate_spine_mm


class _StatCard(QFrame):
    def __init__(self, title: str, value: str = "—") -> None:
        super().__init__()
        self.setStyleSheet(
            "QFrame { background-color: #111827; border: 1px solid #1e293b; border-radius: 10px; padding: 10px; }"
        )
        lay = QVBoxLayout(self)
        t = QLabel(title)
        t.setStyleSheet("color: #94a3b8; font-size: 11px; border: none;")
        self.val_lbl = QLabel(value)
        self.val_lbl.setStyleSheet("color: #38bdf8; font-size: 20px; font-weight: 700; border: none;")
        lay.addWidget(t)
        lay.addWidget(self.val_lbl)


class PreflightView(QWidget):
    """Pre-Press PDF diagnostics, DPI check, paper sheet estimator, and spine thickness calculator."""

    def __init__(self, get_active_pdf: Callable[[], Optional[Path]], parent=None) -> None:
        super().__init__(parent)
        self._get_active_pdf = get_active_pdf
        self._current_pdf: Optional[Path] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)

        top = QHBoxLayout()
        self.file_lbl = QLabel("اختر ملف PDF لفحصه قبل الطباعة")
        self.file_lbl.setStyleSheet("font-weight: 700; font-size: 14px;")
        b_active = QPushButton("فحص الملف المحدد حالياً")
        b_active.setObjectName("PrimaryBtn")
        b_active.clicked.connect(self.analyze_active)
        b_pick = QPushButton("اختيار ملف PDF...")
        b_pick.clicked.connect(self._pick_and_analyze)
        top.addWidget(self.file_lbl, 1)
        top.addWidget(b_active)
        top.addWidget(b_pick)
        lay.addLayout(top)

        # Metric cards grid
        grid = QGridLayout()
        self.c_pages = _StatCard("عدد الصفحات")
        self.c_sheets = _StatCard("أوراق الطباعة المطلوبة")
        self.c_spine = _StatCard("سماكة الكعب (mm)")
        self.c_size = _StatCard("حجم الملف")
        self.c_fonts = _StatCard("الخطوط المدمجة")
        self.c_dpi = _StatCard("صور أقل من 150 DPI")
        grid.addWidget(self.c_pages, 0, 0)
        grid.addWidget(self.c_sheets, 0, 1)
        grid.addWidget(self.c_spine, 0, 2)
        grid.addWidget(self.c_size, 1, 0)
        grid.addWidget(self.c_fonts, 1, 1)
        grid.addWidget(self.c_dpi, 1, 2)
        lay.addLayout(grid)

        # Quick Spine & Paper Cost Calculator
        g_calc = QGroupBox("حاسبة سماكة الكعب وعدد الأوراق (للكتب والكتيّبات)")
        calc_row = QHBoxLayout(g_calc)
        self.sp_calc_pages = QSpinBox()
        self.sp_calc_pages.setRange(4, 2000)
        self.sp_calc_pages.setValue(100)
        self.gsm_combo = QComboBox()
        for gsm in PAPER_CALIPER_MM:
            self.gsm_combo.addItem(gsm)
        self.calc_res_lbl = QLabel("")
        self.calc_res_lbl.setStyleSheet("font-weight: 700; color: #34d399; font-size: 13px;")
        calc_row.addWidget(QLabel("عدد الصفحات:"))
        calc_row.addWidget(self.sp_calc_pages)
        calc_row.addWidget(QLabel("نوع الورق:"))
        calc_row.addWidget(self.gsm_combo)
        calc_row.addWidget(self.calc_res_lbl, 1)
        lay.addWidget(g_calc)

        # Preflight Issues Report
        g_rep = QGroupBox("تقرير فحص ما قبل الطباعة (Pre-Press Report)")
        rep_lay = QVBoxLayout(g_rep)
        self.issues_list = QListWidget()
        rep_lay.addWidget(self.issues_list)
        lay.addWidget(g_rep, 1)

        self.sp_calc_pages.valueChanged.connect(self._update_calc)
        self.gsm_combo.currentIndexChanged.connect(self._update_calc)
        self._update_calc()

    def _update_calc(self) -> None:
        pages = self.sp_calc_pages.value()
        gsm = self.gsm_combo.currentText()
        spine = calculate_spine_mm(pages, gsm)
        padded = pages + ((4 - pages % 4) % 4)
        self.calc_res_lbl.setText(f"  ←  سماكة الكعب: {spine:.2f} mm  |  الأوراق: {padded // 4} ورقة")

    def analyze_active(self) -> None:
        p = self._get_active_pdf()
        if p and p.is_file():
            self.run_analysis(p)

    def _pick_and_analyze(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "اختر ملف PDF للفحص", "", "PDF Files (*.pdf)")
        if p:
            self.run_analysis(Path(p))

    def run_analysis(self, pdf_path: Path) -> None:
        self._current_pdf = pdf_path
        self.file_lbl.setText(f"تقرير الفحص: {pdf_path.name}")
        rep = analyze_pdf(pdf_path, paper_gsm_key=self.gsm_combo.currentText())
        self.c_pages.val_lbl.setText(str(rep.page_count))
        self.c_sheets.val_lbl.setText(str(rep.sheets_needed))
        self.c_spine.val_lbl.setText(f"{rep.spine_thickness_mm:.2f} mm")
        self.c_size.val_lbl.setText(f"{rep.file_size_mb:.2f} MB")
        self.c_fonts.val_lbl.setText(str(rep.font_count))
        self.c_dpi.val_lbl.setText(str(rep.low_dpi_images))
        self.sp_calc_pages.setValue(max(4, rep.page_count))

        self.issues_list.clear()
        icons = {"info": "ℹ️", "warning": "⚠️", "error": "❌"}
        for iss in rep.issues:
            self.issues_list.addItem(QListWidgetItem(f"{icons.get(iss.severity, '•')}  {iss.message_ar}"))
