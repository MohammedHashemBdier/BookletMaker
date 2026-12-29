"""Main Window Shell for PressForge Studio (Unified Suite + Standalone Receipt Mode)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pressforge import APP_NAME, __version__
from pressforge.config.i18n import tr
from pressforge.config.settings import get_app_dir, load_settings, save_settings
from pressforge.core.pdf_utils import get_pdf_page_count
from pressforge.ui.theme import get_stylesheet
from pressforge.ui.views.booklet_view import BookletStudioView
from pressforge.ui.views.cover_view import CoverStudioView
from pressforge.ui.views.preflight_view import PreflightView
from pressforge.ui.views.voucher_view import VoucherStudioView


class PressForgeMainWindow(QMainWindow):
    """Flagship responsive MainWindow with sidebar navigation, Dark/Light & AR/EN switching."""

    def __init__(self, standalone_mode: str = "full") -> None:
        super().__init__()
        self._mode = standalone_mode  # "full" | "receipts"
        self._settings = load_settings()
        self._lang = self._settings.get("language", "ar")
        self._theme = self._settings.get("theme", "dark")

        if self._mode == "receipts":
            self.setWindowTitle(f"مولّد سندات القبض المرقّمة — شركة الفتح v{__version__}")
            self.resize(1240, 780)
        else:
            self.setWindowTitle(f"{APP_NAME} v{__version__} — استوديو الطباعة والكتيّبات")
            self.resize(1380, 840)
        self.setMinimumSize(860, 580)

        self._load_icon()
        self._apply_theme_and_direction()

        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QHBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        if self._mode == "receipts":
            self.voucher_view = VoucherStudioView(self._settings)
            main_lay.addWidget(self.voucher_view, 1)
            return

        # Sidebar Navigation
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(215)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(12, 16, 12, 14)
        sb_lay.setSpacing(6)

        brand = QLabel("PressForge Studio")
        brand.setObjectName("BrandTitle")
        sub = QLabel(f"v{__version__}  •  Print & Imposition")
        sub.setObjectName("BrandSub")
        sb_lay.addWidget(brand)
        sb_lay.addWidget(sub)
        sb_lay.addSpacing(14)

        # Build Views
        self.stack = QStackedWidget()
        self.cover_view = CoverStudioView(
            self._settings,
            get_active_pdf=self._get_active_pdf,
            get_active_page_count=self._get_active_pages,
        )
        self.booklet_view = BookletStudioView(
            self._settings,
            get_cover_config=self.cover_view.get_cover_config,
            get_blank_after_cover=lambda: self.cover_view.cb_blank_after.isChecked(),
        )
        self.cover_view.config_changed.connect(self.booklet_view.schedule_auto_preview)
        self.voucher_view = VoucherStudioView(self._settings)
        self.preflight_view = PreflightView(get_active_pdf=self._get_active_pdf)

        self.stack.addWidget(self.booklet_view)   # 0
        self.stack.addWidget(self.cover_view)     # 1
        self.stack.addWidget(self.voucher_view)   # 2
        self.stack.addWidget(self.preflight_view) # 3

        self._nav_buttons: list[QPushButton] = []
        nav_items = [
            (0, "📘  الكتيّبات والكتب", "nav_booklet"),
            (1, "🎨  استوديو الأغلفة", "nav_cover"),
            (2, "🧾  السندات والفواتير", "nav_voucher"),
            (3, "🔍  فحص وحاسبة الطباعة", "nav_preflight"),
        ]
        for idx, text, _key in nav_items:
            btn = QPushButton(text)
            btn.setObjectName("NavBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=idx: self.switch_tab(i))
            sb_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_lay.addStretch()

        self.theme_btn = QPushButton()
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.clicked.connect(self._toggle_theme)
        sb_lay.addWidget(self.theme_btn)

        self.lang_btn = QPushButton()
        self.lang_btn.setCursor(Qt.PointingHandCursor)
        self.lang_btn.clicked.connect(self._toggle_language)
        sb_lay.addWidget(self.lang_btn)

        main_lay.addWidget(sidebar)
        main_lay.addWidget(self.stack, 1)

        # Keyboard shortcuts
        QShortcut(QKeySequence("F5"), self).activated.connect(self._shortcut_preview)

        self.switch_tab(0)
        self._refresh_toggle_labels()

    def _load_icon(self) -> None:
        for cand in (get_app_dir() / "icon.ico", get_app_dir() / "assets" / "icon.ico"):
            if cand.is_file():
                self.setWindowIcon(QIcon(str(cand)))
                return

    def _get_active_pdf(self) -> Optional[Path]:
        if hasattr(self, "booklet_view"):
            return self.booklet_view.file_queue.selected_file()
        return None

    def _get_active_pages(self) -> int:
        p = self._get_active_pdf()
        return get_pdf_page_count(p) if p else 0

    def switch_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 1:
            self.cover_view.refresh_live_preview()
        elif index == 3:
            self.preflight_view.analyze_active()

    def _shortcut_preview(self) -> None:
        cur = self.stack.currentIndex()
        if cur == 0:
            self.booklet_view.refresh_live_preview()
        elif cur == 1:
            self.cover_view.refresh_live_preview()
        elif cur == 2:
            self.voucher_view.refresh_actual_preview()

    def _apply_theme_and_direction(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(get_stylesheet(self._theme))
            app.setLayoutDirection(Qt.RightToLeft if self._lang == "ar" else Qt.LeftToRight)

    def _toggle_theme(self) -> None:
        self._theme = "light" if self._theme == "dark" else "dark"
        self._settings["theme"] = self._theme
        self._apply_theme_and_direction()
        self._refresh_toggle_labels()

    def _toggle_language(self) -> None:
        self._lang = "en" if self._lang == "ar" else "ar"
        self._settings["language"] = self._lang
        self._apply_theme_and_direction()
        self._retranslate_all()
        self._refresh_toggle_labels()

    def _retranslate_all(self) -> None:
        ar = self._lang == "ar"
        if self._mode == "receipts":
            self.setWindowTitle(
                f"مولّد سندات القبض المرقّمة — شركة الفتح v{__version__}"
                if ar else
                f"ReceiptMaker — Al-Fath Serial Voucher Studio v{__version__}"
            )
            self.voucher_view.retranslate_ui(self._lang)
            return

        self.setWindowTitle(
            f"{APP_NAME} v{__version__} — استوديو الطباعة والكتيّبات"
            if ar else
            f"{APP_NAME} v{__version__} — Professional Print & Imposition Studio"
        )
        labels = (
            ["📘  الكتيّبات والكتب", "🎨  استوديو الأغلفة", "🧾  السندات والفواتير", "🔍  فحص وحاسبة الطباعة"]
            if ar else
            ["📘  Booklets & Books", "🎨  Cover Studio", "🧾  Vouchers & Serials", "🔍  Preflight & Cost"]
        )
        for btn, txt in zip(self._nav_buttons, labels):
            btn.setText(txt)
        self.booklet_view.retranslate_ui(self._lang)
        self.cover_view.retranslate_ui(self._lang)
        self.voucher_view.retranslate_ui(self._lang)

    def _refresh_toggle_labels(self) -> None:
        if hasattr(self, "theme_btn"):
            ar = self._lang == "ar"
            if self._theme == "dark":
                self.theme_btn.setText("☀️  الوضع الفاتح" if ar else "☀️  Light Mode")
            else:
                self.theme_btn.setText("🌙  الوضع الداكن" if ar else "🌙  Dark Mode")
            self.lang_btn.setText(tr("lang_toggle", self._lang))

    def closeEvent(self, event) -> None:
        save_settings(self._settings)
        super().closeEvent(event)
