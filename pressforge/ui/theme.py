"""Modern Dark & Light Qt StyleSheets (QSS) for PressForge Studio."""

from __future__ import annotations

import sys
from pathlib import Path


def _asset_url(filename: str) -> str:
    """Resolve an asset file path for Qt QSS url(...) in both source and PyInstaller --onefile."""
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    candidates.append(Path(__file__).resolve().parents[2] / "assets" / filename)
    candidates.append(Path(sys.executable).parent / "assets" / filename)
    for c in candidates:
        if c.is_file():
            return c.as_posix()
    return f"assets/{filename}"


DARK_QSS = """
* {
    font-family: "Segoe UI", "Cairo", "Tahoma", sans-serif;
    font-size: 13px;
}
QMainWindow, QDialog, QWidget#ScrollContent {
    background-color: #0b1120;
    color: #e2e8f0;
}
QWidget {
    color: #e2e8f0;
    background-color: #0b1120;
}
QLabel, QCheckBox {
    background-color: transparent;
}
QTabWidget::pane {
    background-color: #0b1120;
    border: 1px solid #1e293b;
    border-radius: 8px;
}
QTabBar::tab {
    background-color: #111827;
    color: #94a3b8;
    border: 1px solid #1e293b;
    padding: 8px 16px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 4px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #1d4ed8;
    color: #ffffff;
    border-color: #1d4ed8;
}
QFrame#Sidebar {
    background-color: #0f172a;
    border-left: 1px solid #1e293b;
    border-right: 1px solid #1e293b;
}
QLabel#BrandTitle {
    font-size: 17px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#BrandSub {
    font-size: 11px;
    color: #94a3b8;
}
QPushButton#NavBtn {
    text-align: left;
    padding: 11px 14px;
    border-radius: 9px;
    border: none;
    background-color: transparent;
    color: #cbd5e1;
    font-weight: 600;
    font-size: 13px;
}
QPushButton#NavBtn:hover {
    background-color: #1e293b;
    color: #ffffff;
}
QPushButton#NavBtn[active="true"] {
    background-color: #1d4ed8;
    color: #ffffff;
}
QGroupBox {
    background-color: #111827;
    border: 1px solid #1e293b;
    border-radius: 10px;
    margin-top: 14px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
    color: #93c5fd;
}
QGroupBox::title {
    subcontrol-origin: margin;
    padding: 0 8px;
    color: #93c5fd;
    background-color: #0b1120;
}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 6px 9px;
    color: #f8fafc;
    selection-background-color: #2563eb;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #3b82f6;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #1e293b;
    color: #f8fafc;
    border: 1px solid #334155;
    selection-background-color: #2563eb;
}
QPushButton {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 7px 14px;
    color: #f1f5f9;
    font-weight: 600;
}
QPushButton#IconBtn {
    padding: 5px 10px;
    min-width: 32px;
    font-size: 12px;
    font-weight: 700;
}
QFrame#StepBanner {
    background-color: #111c33;
    border: 1px solid #1e3a5f;
    border-radius: 10px;
    padding: 6px 12px;
}
QLabel#HelperText {
    color: #94a3b8;
    font-size: 11px;
}
QSpinBox, QDoubleSpinBox {
    padding-right: 4px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 22px;
    background-color: #334155;
    border: 1px solid #475569;
    border-radius: 3px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background-color: #3b82f6;
}
QPushButton:hover {
    background-color: #334155;
}
QPushButton:disabled {
    background-color: #1e293b;
    color: #64748b;
    border-color: #1e293b;
}
QPushButton#PrimaryBtn {
    background-color: #2563eb;
    border: none;
    color: #ffffff;
    padding: 9px 18px;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1d4ed8;
}
QPushButton#SuccessBtn {
    background-color: #16a34a;
    border: none;
    color: #ffffff;
    padding: 9px 20px;
}
QPushButton#SuccessBtn:hover {
    background-color: #15803d;
}
QPushButton#DangerBtn {
    background-color: #dc2626;
    border: none;
    color: #ffffff;
    padding: 9px 16px;
}
QPushButton#DangerBtn:hover {
    background-color: #b91c1c;
}
QPushButton#AccentBtn {
    background-color: #79252A;
    border: none;
    color: #ffffff;
    padding: 8px 16px;
}
QPushButton#AccentBtn:hover {
    background-color: #962f35;
}
QCheckBox {
    spacing: 6px;
    padding: 2px 6px;
    color: #e2e8f0;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #1e293b;
}
QCheckBox::indicator:checked {
    background-color: #2563eb;
    border-color: #3b82f6;
}
QListWidget, QTableWidget {
    background-color: #0f172a;
    border: 1px solid #1e293b;
    border-radius: 8px;
    color: #f1f5f9;
    outline: none;
}
QListWidget::item {
    padding: 6px;
    border-radius: 6px;
}
QListWidget::item:selected {
    background-color: #1e3a8a;
    color: #ffffff;
}
QGraphicsView {
    background-color: #090e1a;
    border: 1px solid #1e293b;
    border-radius: 10px;
}
QScrollArea {
    border: none;
    background-color: transparent;
}
QScrollBar:vertical {
    background: #0f172a;
    width: 9px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #334155;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #475569;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #0f172a;
    height: 9px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal {
    background: #334155;
    border-radius: 4px;
    min-width: 28px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar {
    background-color: #1e293b;
    border: none;
    border-radius: 5px;
    height: 8px;
    text-align: center;
}
QProgressBar::chunk {
    background-color: #3b82f6;
    border-radius: 5px;
}
QToolTip {
    background-color: #0f172a;
    color: #f8fafc;
    border: 1px solid #3b82f6;
    border-radius: 6px;
    padding: 6px 9px;
    font-size: 12px;
}
QSplitter::handle {
    background-color: #1e293b;
    width: 2px;
}
"""


LIGHT_QSS = """
* {
    font-family: "Segoe UI", "Cairo", "Tahoma", sans-serif;
    font-size: 13px;
}
QMainWindow, QDialog {
    background-color: #f1f5f9;
    color: #0f172a;
}
QWidget {
    color: #0f172a;
    background-color: #f1f5f9;
}
QLabel, QCheckBox {
    background-color: transparent;
}
QTabWidget::pane {
    background-color: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
}
QTabBar::tab {
    background-color: #e2e8f0;
    color: #334155;
    border: 1px solid #cbd5e1;
    padding: 8px 16px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 4px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #1e3a5f;
    color: #ffffff;
    border-color: #1e3a5f;
}
QFrame#Sidebar {
    background-color: #1e3a5f;
    border: none;
}
QLabel#BrandTitle {
    font-size: 17px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#BrandSub {
    font-size: 11px;
    color: #cbd5e1;
}
QPushButton#NavBtn {
    text-align: left;
    padding: 11px 14px;
    border-radius: 9px;
    border: none;
    background-color: transparent;
    color: #e2e8f0;
    font-weight: 600;
}
QPushButton#NavBtn:hover {
    background-color: rgba(255, 255, 255, 0.12);
    color: #ffffff;
}
QPushButton#NavBtn[active="true"] {
    background-color: #ffffff;
    color: #1e3a5f;
}
QGroupBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    margin-top: 14px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
    color: #1e3a5f;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 8px;
    color: #1e3a5f;
}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    padding: 6px 9px;
    color: #0f172a;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #2563eb;
}
QPushButton {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    padding: 7px 14px;
    color: #0f172a;
    font-weight: 600;
}
QPushButton#IconBtn {
    padding: 5px 10px;
    min-width: 32px;
    font-size: 12px;
    font-weight: 700;
}
QFrame#StepBanner {
    background-color: #e0ecff;
    border: 1px solid #bfdbfe;
    border-radius: 10px;
    padding: 6px 12px;
}
QLabel#HelperText {
    color: #475569;
    font-size: 11px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 22px;
    background-color: #e2e8f0;
    border: 1px solid #cbd5e1;
    border-radius: 3px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background-color: #2563eb;
}
QPushButton:hover {
    background-color: #e2e8f0;
}
QPushButton#PrimaryBtn {
    background-color: #2563eb;
    border: none;
    color: #ffffff;
    padding: 9px 18px;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1d4ed8;
}
QPushButton#SuccessBtn {
    background-color: #16a34a;
    border: none;
    color: #ffffff;
    padding: 9px 20px;
}
QPushButton#SuccessBtn:hover {
    background-color: #15803d;
}
QPushButton#DangerBtn {
    background-color: #dc2626;
    border: none;
    color: #ffffff;
    padding: 9px 16px;
}
QPushButton#AccentBtn {
    background-color: #79252A;
    border: none;
    color: #ffffff;
    padding: 8px 16px;
}
QListWidget, QTableWidget {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
}
QListWidget::item:selected {
    background-color: #dbeafe;
    color: #1e3a8a;
}
QGraphicsView {
    background-color: #e2e8f0;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
}
QScrollArea {
    border: none;
    background-color: transparent;
}
QProgressBar {
    background-color: #e2e8f0;
    border: none;
    border-radius: 5px;
    height: 8px;
}
QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}
QToolTip {
    background-color: #1e293b;
    color: #ffffff;
    border: 1px solid #3b82f6;
    border-radius: 6px;
    padding: 6px 9px;
}
"""


def get_stylesheet(theme_name: str) -> str:
    if theme_name == "light":
        plus_u = _asset_url("plus_dark.png")
        minus_u = _asset_url("minus_dark.png")
        base = LIGHT_QSS
    else:
        plus_u = _asset_url("plus_light.png")
        minus_u = _asset_url("minus_light.png")
        base = DARK_QSS
    check_u = _asset_url("check_light.png")
    arrows_qss = f"""
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{plus_u}");
    width: 11px;
    height: 11px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{minus_u}");
    width: 11px;
    height: 11px;
}}
QCheckBox::indicator:checked {{
    image: url("{check_u}");
}}
"""
    return base + arrows_qss
