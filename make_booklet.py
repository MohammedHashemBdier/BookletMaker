"""
Booklet Maker — Convert PDF(s) to print-ready A4 landscape booklets.
v2.1.0

Features:
- Page range, page numbers, compression, password, paper sizes.
- Creep compensation, signatures (split), auto-rotate, bookmarks.
- Cover templates (classic/minimal/modern), logo, metadata, QR code.
- Profiles, filename template, CLI mode, log file, portable mode.
- Window geometry persistence.
- Preview dialog before export (spread map + open in external viewer + quick export).
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import re
import shutil
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    TKINTERDND_OK = True
except Exception:
    DND_FILES = None
    TkinterDnD = None
    TKINTERDND_OK = False

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    IndirectObject,
    NameObject,
    StreamObject,
)

__version__ = "2.1.0"
APP_NAME = "BookletMaker"

# ── Constants ───────────────────────────────────────────────────────
PAPER_SIZES = {
    "A4": (841.89, 595.28),
    "A3": (1190.55, 841.89),
    "A5": (595.28, 419.53),
    "B5": (728.5, 515.9),
    "Letter": (792.0, 612.0),
}
DEFAULT_PAPER = "A4"

DEFAULT_SPINE_MARGIN = 15
MIN_SPINE_MARGIN = 0
MAX_SPINE_MARGIN = 50
MAX_CREEP = 10.0
OUTER_MARGIN = 5
TOP_BOTTOM_MARGIN = 8
BOTTOM_MARGIN_WITH_NUMBERS = 22

SIGNATURE_OPTIONS = ["تلقائي (كتيّب واحد)", "8", "16", "32"]

COVER_TEMPLATES = ["كلاسيكي", "بسيط", "عصري"]
DEFAULT_TEMPLATE = COVER_TEMPLATES[0]
TEMPLATE_KEYS = {
    "كلاسيكي": "classic",
    "بسيط": "minimal",
    "عصري": "modern",
}

LOGO_POSITIONS = [
    "أعلى الوسط", "أعلى اليسار", "أعلى اليمين",
    "الوسط", "أسفل الوسط",
]
LOGO_POS_KEYS = {
    "أعلى الوسط": "top-center",
    "أعلى اليسار": "top-left",
    "أعلى اليمين": "top-right",
    "الوسط": "center",
    "أسفل الوسط": "bottom-center",
}

THEMES = {
    "أزرق داكن": {"bg": "#f7f9fc", "accent": "#1f3a5f", "text": "#1f3a5f", "muted": "#5b6b82"},
    "أخضر زيتي": {"bg": "#f6f8f2", "accent": "#3e5c3a", "text": "#2f4529", "muted": "#6b7a63"},
    "عنابي": {"bg": "#fbf6f6", "accent": "#7a1f2b", "text": "#5a1620", "muted": "#8a6a70"},
    "ذهبي": {"bg": "#fffaf0", "accent": "#8a6d1f", "text": "#5c4a14", "muted": "#9b8a5a"},
    "رمادي": {"bg": "#f8f8f8", "accent": "#444444", "text": "#333333", "muted": "#777777"},
}
DEFAULT_THEME = next(iter(THEMES.keys()))
DEFAULT_FILENAME_TEMPLATE = "{name}_كتيب"

BG = "#f5f6fa"
FG_DARK = "#2f3640"
FG_MUTED = "#718093"
BLUE = "#0097e6"
BLUE_HOVER = "#0086c9"
GREEN = "#44bd32"
GREEN_HOVER = "#3aa62a"
RED = "#e84118"
RED_HOVER = "#c0341a"

# ── Optional dependencies ───────────────────────────────────────────
try:
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.lib.pagesizes import A4 as RL_A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader

    REPORTLAB_OK = True
except Exception:
    REPORTLAB_OK = False

try:
    import arabic_reshaper
    from bidi.algorithm import get_display as _bidi_get_display

    BIDI_OK = True
except Exception:
    BIDI_OK = False

try:
    import segno
    SEGNO_OK = True
except Exception:
    SEGNO_OK = False


# ── Logging ─────────────────────────────────────────────────────────
def _get_log_path() -> Optional[Path]:
    try:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).parent / "bookletmaker.log"
        return Path(__file__).parent / "bookletmaker.log"
    except Exception:
        return None


def _log(msg: str) -> None:
    p = _get_log_path()
    if not p:
        return
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except Exception:
        pass


# ── Portable mode / settings path ───────────────────────────────────
def _settings_path() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).parent
    else:
        exe_dir = Path(__file__).parent
    if (exe_dir / "portable.txt").exists():
        return exe_dir / "bookletmaker-settings.json"
    return Path.home() / ".bookletmaker.json"


def load_settings() -> dict:
    defaults = {
        "direction": "arabic",
        "paper_size": DEFAULT_PAPER,
        "fold_line": True,
        "spine_margin": DEFAULT_SPINE_MARGIN,
        "auto_rotate": False,
        "creep": 0.0,
        "page_numbers": False,
        "page_number_start": 1,
        "compress": False,
        "password": "",
        "bookmarks": False,
        "signature_size": 0,
        "filename_template": DEFAULT_FILENAME_TEMPLATE,
        "cover_enabled": False,
        "cover_template": DEFAULT_TEMPLATE,
        "cover_title": "",
        "cover_subtitle": "",
        "cover_author": "",
        "cover_back": "",
        "cover_edition": "",
        "cover_date": "",
        "cover_isbn": "",
        "cover_theme": DEFAULT_THEME,
        "cover_font": "",
        "cover_logo": "",
        "cover_logo_pos": LOGO_POSITIONS[0],
        "cover_qr": "",
        "out_dir": "",
        "last_dir": "",
        "geometry": "640x720",
        "profiles": {},
    }
    try:
        p = _settings_path()
        if p.exists():
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                defaults.update(data)
    except Exception:
        pass
    # التسمية تُعاد للتلقائي دائماً عند كل تشغيل
    defaults["filename_template"] = DEFAULT_FILENAME_TEMPLATE
    # نصوص الغلاف تُصفَّر عند كل تشغيل (إعدادات الشكل تبقى)
    for k in (
        "cover_title", "cover_subtitle", "cover_author", "cover_back",
        "cover_edition", "cover_date", "cover_isbn",
        "cover_logo", "cover_qr",
    ):
        defaults[k] = ""
    return defaults


def save_settings(s: dict) -> None:
    try:
        p = _settings_path()
        with open(p, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ── Native Windows Drag & Drop ──────────────────────────────────────
class WindowsDropTarget:
    def __init__(self, root: tk.Tk, callback: Callable[[list[str]], None]) -> None:
        self.root = root
        self.callback = callback
        self._wndproc = None
        self._old_proc = None
        self._hwnd = None
        if sys.platform != "win32":
            return
        try:
            self._install()
        except Exception:
            pass

    def _install(self) -> None:
        import ctypes
        from ctypes import wintypes

        self.root.update_idletasks()
        wid = self.root.winfo_id()
        if not wid:
            return

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32

        hwnd = user32.GetParent(wid) or wid
        self._hwnd = hwnd

        WM_DROPFILES = 0x0233
        GWLP_WNDPROC = -4
        WM_COPYDATA = 0x004A
        WM_COPYGLOBALDATA = 0x0049

        LRESULT = ctypes.c_ssize_t if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long

        WNDPROC = ctypes.WINFUNCTYPE(
            LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
        )

        shell32.DragQueryFileW.argtypes = [
            wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT,
        ]
        shell32.DragQueryFileW.restype = wintypes.UINT
        shell32.DragFinish.argtypes = [wintypes.HANDLE]
        shell32.DragFinish.restype = None
        user32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
        user32.DragAcceptFiles.restype = None

        if hasattr(user32, "ChangeWindowMessageFilterEx"):
            try:
                for m in (WM_DROPFILES, WM_COPYDATA, WM_COPYGLOBALDATA):
                    user32.ChangeWindowMessageFilterEx(hwnd, m, 1, None)
            except Exception:
                pass

        def extract_paths(hdrop):
            paths = []
            try:
                count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
                for i in range(count):
                    length = shell32.DragQueryFileW(hdrop, i, None, 0)
                    if length <= 0:
                        continue
                    buf = ctypes.create_unicode_buffer(length + 1)
                    shell32.DragQueryFileW(hdrop, i, buf, length + 1)
                    if buf.value:
                        paths.append(buf.value)
            finally:
                try:
                    shell32.DragFinish(hdrop)
                except Exception:
                    pass
            return paths

        def wnd_proc(hwnd_, msg, wparam, lparam):
            if msg == WM_DROPFILES:
                paths = extract_paths(wparam)
                if paths:
                    self.root.after(0, lambda p=paths: self.callback(p))
                return 0
            if self._old_proc:
                return user32.CallWindowProcW(self._old_proc, hwnd_, msg, wparam, lparam)
            return 0

        self._wndproc = WNDPROC(wnd_proc)

        if hasattr(user32, "SetWindowLongPtrW"):
            set_long = user32.SetWindowLongPtrW
        else:
            set_long = user32.SetWindowLongW

        set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        set_long.restype = ctypes.c_void_p
        user32.CallWindowProcW.argtypes = [
            ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
            wintypes.WPARAM, wintypes.LPARAM,
        ]
        user32.CallWindowProcW.restype = LRESULT

        proc_ptr = ctypes.cast(self._wndproc, ctypes.c_void_p)
        self._old_proc = set_long(hwnd, GWLP_WNDPROC, proc_ptr)
        user32.DragAcceptFiles(hwnd, True)


def get_clipboard_files() -> list[str]:
    """Return file paths from Windows clipboard (CF_HDROP) if available."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    CF_HDROP = 15
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    shell32.DragQueryFileW.argtypes = [
        wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT,
    ]
    shell32.DragQueryFileW.restype = wintypes.UINT

    if not user32.IsClipboardFormatAvailable(CF_HDROP):
        return []
    if not user32.OpenClipboard(None):
        return []
    paths: list[str] = []
    try:
        hdrop = user32.GetClipboardData(CF_HDROP)
        if hdrop:
            count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
            for i in range(count):
                length = shell32.DragQueryFileW(hdrop, i, None, 0)
                if length <= 0:
                    continue
                buf = ctypes.create_unicode_buffer(length + 1)
                shell32.DragQueryFileW(hdrop, i, buf, length + 1)
                if buf.value:
                    paths.append(buf.value)
    finally:
        user32.CloseClipboard()
    return paths


# ── Fonts / shaping ─────────────────────────────────────────────────
_FONT_CACHE: dict[str, str] = {}


def find_default_font() -> Optional[Path]:
    dirs = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass))
    try:
        dirs.append(Path(sys.executable).parent)
    except Exception:
        pass
    try:
        dirs.append(Path(__file__).parent)
    except Exception:
        pass

    for d in dirs:
        p = d / "cover_font.ttf"
        try:
            if p.exists():
                return p
        except Exception:
            pass

    windir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in ("tahoma.ttf", "dubai.ttf", "arial.ttf", "segoeui.ttf", "times.ttf"):
        p = windir / name
        try:
            if p.exists():
                return p
        except Exception:
            pass
    return None


def _register_cover_font(path: Path) -> str:
    key = str(path)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    name = f"CoverFont{len(_FONT_CACHE)}"
    pdfmetrics.registerFont(TTFont(name, key))
    _FONT_CACHE[key] = name
    return name


def _shape_text(text: str) -> str:
    if not text:
        return ""
    if BIDI_OK:
        try:
            return _bidi_get_display(arabic_reshaper.reshape(text))
        except Exception:
            return text
    return text


def _wrap_text(text: str, font_name: str, size: float, max_width: float) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    for para in str(text).split("\n"):
        words = para.split(" ")
        cur = ""
        for w in words:
            if w == "" and cur == "":
                continue
            cand = (cur + " " + w) if cur else w
            try:
                width = pdfmetrics.stringWidth(_shape_text(cand), font_name, size)
            except Exception:
                width = 0
            if width <= max_width or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    if all(l == "" for l in lines):
        return []
    return lines


def _draw_centered(c, text: str, cx: float, y: float, font_name: str,
                   size: float, color) -> None:
    if not text:
        return
    shaped = _shape_text(text)
    try:
        w = pdfmetrics.stringWidth(shaped, font_name, size)
    except Exception:
        w = 0
    c.setFillColor(color)
    c.setFont(font_name, size)
    c.drawString(cx - w / 2.0, y, shaped)


def _draw_diamond(c, cx: float, cy: float, r: float) -> None:
    p = c.beginPath()
    p.moveTo(cx, cy + r)
    p.lineTo(cx + r, cy)
    p.lineTo(cx, cy - r)
    p.lineTo(cx - r, cy)
    p.close()
    c.drawPath(p, fill=1, stroke=0)


def _draw_divider(c, cx: float, y: float, half_span: float, accent) -> None:
    c.setStrokeColor(accent)
    c.setLineWidth(1.0)
    c.line(cx - half_span, y, cx - 18, y)
    c.line(cx + 18, y, cx + half_span, y)
    c.setFillColor(accent)
    _draw_diamond(c, cx, y, 5)


# ── Cover templates ─────────────────────────────────────────────────
def _draw_cover_classic(c, theme, font_name, is_front, title, subtitle,
                        author, back_text, metadata):
    W, H = RL_A4
    bg = HexColor(theme["bg"])
    accent = HexColor(theme["accent"])
    text_col = HexColor(theme["text"])
    muted = HexColor(theme["muted"])

    c.setFillColor(bg)
    c.rect(0, 0, W, H, fill=1, stroke=0)

    c.setStrokeColor(accent)
    c.setLineWidth(2.2)
    c.rect(28, 28, W - 56, H - 56, fill=0, stroke=1)
    c.setLineWidth(0.8)
    c.rect(36, 36, W - 72, H - 72, fill=0, stroke=1)
    c.setFillColor(accent)
    for cx, cy in ((44, 44), (W - 44, 44), (44, H - 44), (W - 44, H - 44)):
        _draw_diamond(c, cx, cy, 4)

    max_w = W - 160
    if is_front:
        title = (title or "").strip()
        subtitle = (subtitle or "").strip()
        title_size = 34
        title_lines = []
        if title:
            while title_size >= 18:
                title_lines = _wrap_text(title, font_name, title_size, max_w)
                too_wide = any(
                    pdfmetrics.stringWidth(_shape_text(l), font_name, title_size) > max_w
                    for l in title_lines
                )
                if len(title_lines) <= 4 and not too_wide:
                    break
                title_size -= 2
            if not title_lines:
                title_lines = _wrap_text(title, font_name, title_size, max_w)
        sub_size = 16
        sub_lines = _wrap_text(subtitle, font_name, sub_size, max_w) if subtitle else []
        title_lh = title_size * 1.38
        sub_lh = sub_size * 1.45
        gap = 18 if (title_lines and sub_lines) else 0
        block_h = len(title_lines) * title_lh + gap + len(sub_lines) * sub_lh
        center_y = H * 0.50
        top_y = center_y + block_h / 2.0
        y_above = min(top_y + 28, H - 56)
        y_below = max(top_y - block_h - 28, 70)
        _draw_divider(c, W / 2, y_above, W / 2 - 110, accent)
        if block_h > 0:
            _draw_divider(c, W / 2, y_below, W / 2 - 130, accent)
        y_cursor = top_y
        for ln in title_lines:
            baseline = y_cursor - title_size * 0.80
            _draw_centered(c, ln, W / 2, baseline, font_name, title_size, text_col)
            y_cursor -= title_lh
        if sub_lines:
            y_cursor -= gap
            for ln in sub_lines:
                baseline = y_cursor - sub_size * 0.80
                _draw_centered(c, ln, W / 2, baseline, font_name, sub_size, muted)
                y_cursor -= sub_lh
        if author:
            _draw_centered(c, author, W / 2, 112, font_name, 14, text_col)
    else:
        body = (back_text or "").strip()
        body_size = 15
        body_lines = _wrap_text(body, font_name, body_size, W - 170) if body else []
        body_lh = body_size * 1.55
        block_h = len(body_lines) * body_lh
        center_y = H * 0.54
        top_y = center_y + block_h / 2.0
        y_above = min(top_y + 26, H - 60)
        _draw_divider(c, W / 2, y_above, W / 2 - 130, accent)
        y_cursor = top_y
        for ln in body_lines:
            baseline = y_cursor - body_size * 0.80
            _draw_centered(c, ln, W / 2, baseline, font_name, body_size, text_col)
            y_cursor -= body_lh
        if body_lines:
            y_below = max(top_y - block_h - 26, 150)
            _draw_divider(c, W / 2, y_below, W / 2 - 130, accent)
        _draw_cover_back_footer(c, theme, font_name, title, author, metadata)


def _draw_cover_minimal(c, theme, font_name, is_front, title, subtitle,
                        author, back_text, metadata):
    W, H = RL_A4
    bg = HexColor(theme["bg"])
    accent = HexColor(theme["accent"])
    text_col = HexColor(theme["text"])
    muted = HexColor(theme["muted"])

    c.setFillColor(bg)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    max_w = W - 180

    if is_front:
        title = (title or "").strip()
        subtitle = (subtitle or "").strip()
        title_size = 32
        title_lines = []
        if title:
            while title_size >= 18:
                title_lines = _wrap_text(title, font_name, title_size, max_w)
                if len(title_lines) <= 4:
                    break
                title_size -= 2
        sub_size = 14
        sub_lines = _wrap_text(subtitle, font_name, sub_size, max_w) if subtitle else []
        title_lh = title_size * 1.35
        sub_lh = sub_size * 1.45
        gap = 16 if (title_lines and sub_lines) else 0
        block_h = len(title_lines) * title_lh + gap + len(sub_lines) * sub_lh
        top_y = H * 0.50 + block_h / 2.0
        y_cursor = top_y
        for ln in title_lines:
            baseline = y_cursor - title_size * 0.80
            _draw_centered(c, ln, W / 2, baseline, font_name, title_size, text_col)
            y_cursor -= title_lh
        if sub_lines:
            y_cursor -= gap
            for ln in sub_lines:
                baseline = y_cursor - sub_size * 0.80
                _draw_centered(c, ln, W / 2, baseline, font_name, sub_size, muted)
                y_cursor -= sub_lh
        if author:
            _draw_centered(c, author, W / 2, 92, font_name, 13, text_col)
    else:
        body = (back_text or "").strip()
        body_size = 14
        body_lines = _wrap_text(body, font_name, body_size, W - 200) if body else []
        body_lh = body_size * 1.55
        block_h = len(body_lines) * body_lh
        top_y = H * 0.54 + block_h / 2.0
        y_cursor = top_y
        for ln in body_lines:
            baseline = y_cursor - body_size * 0.80
            _draw_centered(c, ln, W / 2, baseline, font_name, body_size, text_col)
            y_cursor -= body_lh
        _draw_cover_back_footer(c, theme, font_name, title, author, metadata)


def _draw_cover_modern(c, theme, font_name, is_front, title, subtitle,
                       author, back_text, metadata):
    W, H = RL_A4
    bg = HexColor(theme["bg"])
    accent = HexColor(theme["accent"])
    text_col = HexColor(theme["text"])
    muted = HexColor(theme["muted"])

    c.setFillColor(bg)
    c.rect(0, 0, W, H, fill=1, stroke=0)

    band_h = 90
    c.setFillColor(accent)
    c.rect(0, H - band_h, W, band_h, fill=1, stroke=0)
    c.setStrokeColor(accent)
    c.setLineWidth(1.5)
    c.line(50, H - band_h - 8, W - 50, H - band_h - 8)

    max_w = W - 140
    if is_front:
        title = (title or "").strip()
        subtitle = (subtitle or "").strip()
        title_size = 36
        title_lines = []
        if title:
            while title_size >= 20:
                title_lines = _wrap_text(title, font_name, title_size, max_w)
                if len(title_lines) <= 3:
                    break
                title_size -= 2
        sub_size = 16
        sub_lines = _wrap_text(subtitle, font_name, sub_size, max_w) if subtitle else []
        title_lh = title_size * 1.35
        sub_lh = sub_size * 1.45
        gap = 16 if (title_lines and sub_lines) else 0
        block_h = len(title_lines) * title_lh + gap + len(sub_lines) * sub_lh
        top_y = (H - band_h) * 0.55 + block_h / 2.0
        y_cursor = top_y
        for ln in title_lines:
            baseline = y_cursor - title_size * 0.80
            _draw_centered(c, ln, W / 2, baseline, font_name, title_size, text_col)
            y_cursor -= title_lh
        if sub_lines:
            y_cursor -= gap
            for ln in sub_lines:
                baseline = y_cursor - sub_size * 0.80
                _draw_centered(c, ln, W / 2, baseline, font_name, sub_size, muted)
                y_cursor -= sub_lh
        if author:
            _draw_centered(c, author, W / 2, 90, font_name, 15, text_col)
    else:
        body = (back_text or "").strip()
        body_size = 15
        body_lines = _wrap_text(body, font_name, body_size, W - 170) if body else []
        body_lh = body_size * 1.55
        block_h = len(body_lines) * body_lh
        top_y = (H - band_h) * 0.55 + block_h / 2.0
        y_cursor = top_y
        for ln in body_lines:
            baseline = y_cursor - body_size * 0.80
            _draw_centered(c, ln, W / 2, baseline, font_name, body_size, text_col)
            y_cursor -= body_lh
        _draw_cover_back_footer(c, theme, font_name, title, author, metadata)


def _draw_cover_back_footer(c, theme, font_name, title, author, metadata):
    W, H = RL_A4
    accent = HexColor(theme["accent"])
    muted = HexColor(theme["muted"])
    text_col = HexColor(theme["text"])

    edition = (metadata.get("edition") or "").strip() if metadata else ""
    date_str = (metadata.get("date") or "").strip() if metadata else ""
    isbn = (metadata.get("isbn") or "").strip() if metadata else ""

    y = 128
    if title:
        for ln in _wrap_text(title, font_name, 12, W - 170)[:2]:
            _draw_centered(c, ln, W / 2, y, font_name, 12, muted)
            y -= 16
    if author:
        _draw_centered(c, author, W / 2, y - 4, font_name, 11, muted)
        y -= 20

    c.setStrokeColor(accent)
    c.setLineWidth(0.8)
    if edition or date_str or isbn:
        c.line(W / 2 - 60, 72, W / 2 + 60, 72)

    footer_y = 54
    if edition:
        _draw_centered(c, edition, W / 2, footer_y, font_name, 10, text_col)
        footer_y -= 14
    if date_str:
        _draw_centered(c, date_str, W / 2, footer_y, font_name, 10, muted)
        footer_y -= 14
    if isbn:
        _draw_centered(c, f"ISBN: {isbn}", W / 2, footer_y, font_name, 9, muted)


def _draw_logo(c, logo_path: str, pos: str):
    if not logo_path or not REPORTLAB_OK:
        return
    p = Path(logo_path)
    if not p.exists():
        return
    try:
        img = ImageReader(str(p))
        img_w, img_h = img.getSize()
    except Exception:
        return
    if img_w <= 0 or img_h <= 0:
        return
    W, H = RL_A4
    max_dim = 90.0
    scale = min(max_dim / img_w, max_dim / img_h)
    dw = img_w * scale
    dh = img_h * scale

    if pos == "top-center":
        x = (W - dw) / 2.0
        y = H - 66 - dh
    elif pos == "top-left":
        x = 56
        y = H - 66 - dh
    elif pos == "top-right":
        x = W - 56 - dw
        y = H - 66 - dh
    elif pos == "bottom-center":
        x = (W - dw) / 2.0
        y = 55
    else:
        x = (W - dw) / 2.0
        y = (H - dh) / 2.0
    try:
        c.drawImage(img, x, y, width=dw, height=dh, mask="auto")
    except Exception:
        pass


def _draw_qr(c, data: str):
    if not data or not SEGNO_OK:
        return
    try:
        qr = segno.make(data, error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="png", scale=3, border=1)
        buf.seek(0)
        img = ImageReader(buf)
        W, H = RL_A4
        size = 70
        x = W - 56 - size
        y = 55
        c.drawImage(img, x, y, width=size, height=size, mask="auto")
    except Exception:
        pass


def _draw_cover(c, theme, font_name, is_front, template, title, subtitle,
                author, back_text, metadata, logo_path, logo_pos, qr_data):
    if template == "minimal":
        _draw_cover_minimal(c, theme, font_name, is_front, title, subtitle,
                            author, back_text, metadata)
    elif template == "modern":
        _draw_cover_modern(c, theme, font_name, is_front, title, subtitle,
                           author, back_text, metadata)
    else:
        _draw_cover_classic(c, theme, font_name, is_front, title, subtitle,
                            author, back_text, metadata)
    if is_front:
        _draw_logo(c, logo_path, logo_pos)
    else:
        _draw_qr(c, qr_data)
    if metadata and metadata.get("_show_border", True):
        c.saveState()
        c.setStrokeColor(HexColor(theme["accent"]))
        c.setLineWidth(2)
        c.rect(24, 24, RL_A4[0] - 48, RL_A4[1] - 48, fill=0, stroke=1)
        c.restoreState()


def generate_cover_pdf(title, subtitle, author, back_text, theme_key,
                       font_path, template="classic", metadata=None,
                       logo_path="", logo_pos="top-center", qr_data="",
                       bg_image_path="", bg_color="", text_color="",
                       title_size=0, author_size=0, show_border=True):
    if not REPORTLAB_OK:
        raise ValueError(
            "مكتبة reportlab غير مثبتة.\n"
            "نفّذ: pip install reportlab arabic-reshaper python-bidi"
        )
    fp = None
    if font_path:
        p = Path(font_path)
        if p.exists():
            fp = p
    if fp is None:
        fp = find_default_font()
    if fp is None or not fp.exists():
        raise ValueError("لم يتم العثور على خط TTF مناسب للغلاف.")
    font_name = _register_cover_font(fp)
    theme = dict(THEMES.get(theme_key) or THEMES[DEFAULT_THEME])
    if bg_color:
        theme["bg"] = bg_color
    if text_color:
        theme["text"] = text_color
        theme["sub"] = text_color
    metadata = dict(metadata or {})
    metadata["_bg_image_path"] = bg_image_path
    metadata["_title_size"] = title_size
    metadata["_author_size"] = author_size
    metadata["_show_border"] = show_border

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=RL_A4)
    _draw_cover(c, theme, font_name, True, template, title, subtitle,
                author, back_text, metadata, logo_path, logo_pos, qr_data)
    c.showPage()
    _draw_cover(c, theme, font_name, False, template, title, subtitle,
                author, back_text, metadata, logo_path, logo_pos, qr_data)
    c.showPage()
    c.save()
    return buf.getvalue()


def _apply_placeholders(text: str, stem: str, pages: int) -> str:
    if not text:
        return ""
    today = datetime.date.today().isoformat()
    return (
        str(text)
        .replace("{filename}", stem)
        .replace("{pages}", str(pages))
        .replace("{date}", today)
    )


# ── Page range parser ───────────────────────────────────────────────
def parse_page_range(spec: str, total: int) -> list[int]:
    """Parse '1-5,8,10-12' into 0-based page indices."""
    if not spec or not spec.strip():
        return list(range(total))
    pages: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            try:
                a, b = part.split("-", 1)
                start = int(a.strip()) - 1
                end = int(b.strip()) - 1
                start = max(0, min(start, total - 1))
                end = max(start, min(end, total - 1))
                pages.extend(range(start, end + 1))
            except ValueError:
                continue
        else:
            try:
                idx = int(part) - 1
                if 0 <= idx < total:
                    pages.append(idx)
            except ValueError:
                continue
    return pages or list(range(total))


# ── PDF helpers ─────────────────────────────────────────────────────
def _ensure_inherited(page, key: str) -> None:
    if key in page:
        return
    node = page
    for _ in range(16):
        if "/Parent" not in node:
            break
        parent = node["/Parent"]
        if parent is None:
            break
        node = parent
        if key in node:
            try:
                page[NameObject(key)] = node[key]
            except Exception:
                pass
            return


def _ensure_page_font(page, writer: PdfWriter) -> None:
    if "/Resources" in page:
        resources = page["/Resources"]
        try:
            resources = resources.get_object()
        except Exception:
            pass
    else:
        resources = DictionaryObject()
        page[NameObject("/Resources")] = resources

    if "/Font" in resources:
        fonts = resources["/Font"]
        try:
            fonts = fonts.get_object()
        except Exception:
            pass
    else:
        fonts = DictionaryObject()
        resources[NameObject("/Font")] = fonts

    if "/F_BM_NUM" not in fonts:
        helv = DictionaryObject()
        helv[NameObject("/Type")] = NameObject("/Font")
        helv[NameObject("/Subtype")] = NameObject("/Type1")
        helv[NameObject("/BaseFont")] = NameObject("/Helvetica")
        helv_ref = writer._add_object(helv)
        fonts[NameObject("/F_BM_NUM")] = helv_ref


def _append_content_stream(page, writer: PdfWriter, data: bytes) -> None:
    stream = DecodedStreamObject()
    stream.set_data(data)
    stream_ref = writer._add_object(stream)

    if "/Contents" not in page:
        page[NameObject("/Contents")] = ArrayObject([stream_ref])
        return

    raw = page.raw_get(NameObject("/Contents"))

    if isinstance(raw, IndirectObject):
        try:
            resolved = raw.get_object()
        except Exception:
            resolved = None
        if isinstance(resolved, ArrayObject):
            resolved.append(stream_ref)
            return

    if isinstance(raw, ArrayObject):
        raw.append(stream_ref)
    elif isinstance(raw, StreamObject):
        raw_ref = writer._add_object(raw)
        page[NameObject("/Contents")] = ArrayObject([raw_ref, stream_ref])
    else:
        page[NameObject("/Contents")] = ArrayObject([raw, stream_ref])


def _draw_fold_line(page, writer, half_width, height):
    cmd = (
        f"q 0.75 0.75 0.75 RG 0.6 w [4 4] 0 d "
        f"{half_width:.2f} 0 m {half_width:.2f} {height:.2f} l S Q\n"
    ).encode("ascii")
    _append_content_stream(page, writer, cmd)


def _draw_page_number(page, writer, cx, y, text):
    _ensure_page_font(page, writer)
    offset = -(len(text) * 4.5)
    tx = cx + offset
    cmd = (
        f"q 0 0 0 rg BT /F_BM_NUM 9 Tf "
        f"1 0 0 1 {tx:.2f} {y:.2f} Tm "
        f"({text}) Tj ET Q\n"
    ).encode("ascii")
    _append_content_stream(page, writer, cmd)


def _merge_source_page(target_page, src_page, x0, y0, x1, y1):
    _ensure_inherited(src_page, "/Resources")
    _ensure_inherited(src_page, "/MediaBox")
    _ensure_inherited(src_page, "/CropBox")

    try:
        rot = int(getattr(src_page, "rotation", 0) or 0) % 360
        if rot != 0 and hasattr(src_page, "transfer_rotation_to_content"):
            src_page.transfer_rotation_to_content()
    except Exception:
        pass

    mb = src_page.mediabox
    src_w = float(mb.width)
    src_h = float(mb.height)
    if src_w <= 0 or src_h <= 0:
        return

    target_w = x1 - x0
    target_h = y1 - y0
    if target_w <= 0 or target_h <= 0:
        return

    scale = min(target_w / src_w, target_h / src_h)
    new_w = src_w * scale
    new_h = src_h * scale

    dx = x0 + (target_w - new_w) / 2.0
    dy = y0 + (target_h - new_h) / 2.0

    ctm_tuple = (scale, 0.0, 0.0, scale, dx, dy)
    try:
        target_page.merge_transformed_page(src_page, ctm_tuple)
    except TypeError:
        trans = Transformation().translate(dx, dy).scale(scale, scale)
        target_page.merge_transformed_page(src_page, trans)


def _preprocess_auto_rotate(reader, page_indices):
    """Rotate landscape source pages to portrait if needed."""
    from pypdf.generic import NumberObject
    for idx in page_indices:
        try:
            page = reader.pages[idx]
            mb = page.mediabox
            if float(mb.width) > float(mb.height):
                cur = int(page.get("/Rotate", 0) or 0)
                page[NameObject("/Rotate")] = NumberObject((cur + 90) % 360)
                try:
                    page.transfer_rotation_to_content()
                except Exception:
                    pass
        except Exception:
            continue


def _creep_offsets(num_sheets: int, creep_amount: float):
    """Return (left_spine_extra, right_spine_extra) per sheet."""
    if creep_amount <= 0 or num_sheets <= 1:
        return [(0.0, 0.0)] * num_sheets
    offsets = []
    for i in range(num_sheets):
        pos_from_center = abs(i - (num_sheets - 1) / 2.0)
        extra = creep_amount * pos_from_center / max(1.0, (num_sheets - 1) / 2.0)
        offsets.append((extra, extra))
    return offsets


# ── Booklet builder (one signature) ─────────────────────────────────
def _build_booklet(
    reader, page_indices, output_pdf: Path, config: dict,
    progress_callback, cancel_check, source_name: str,
    add_front_cover: bool = True, add_back_cover: bool = True,
) -> dict:
    num_pages = len(page_indices)
    if num_pages == 0:
        raise ValueError("لا توجد صفحات صالحة للتحويل.")

    a4_width, a4_height = PAPER_SIZES.get(
        config["paper_size"], PAPER_SIZES[DEFAULT_PAPER]
    )
    half_width = a4_width / 2.0
    outer_margin = OUTER_MARGIN
    top_margin = TOP_BOTTOM_MARGIN
    if config["page_numbers"]:
        bottom_margin = BOTTOM_MARGIN_WITH_NUMBERS
    else:
        bottom_margin = TOP_BOTTOM_MARGIN

    spine_margin = max(0.0, min(float(config["spine_margin"]),
                                half_width - outer_margin))

    writer = PdfWriter()
    cover_reader = None
    cover_buf = None
    seq: list = []
    padded = 0

    cover_cfg = config.get("cover")
    if cover_cfg and cover_cfg.get("enabled"):
        if add_front_cover or add_back_cover:
            num_body_pages = num_pages
            title = _apply_placeholders(
                cover_cfg.get("title", "") or source_name, source_name, num_body_pages
            )
            subtitle = _apply_placeholders(
                cover_cfg.get("subtitle", ""), source_name, num_body_pages
            )
            author = _apply_placeholders(
                cover_cfg.get("author", ""), source_name, num_body_pages
            )
            back_text = _apply_placeholders(
                cover_cfg.get("back_text", ""), source_name, num_body_pages
            )
            edition = _apply_placeholders(
                cover_cfg.get("edition", ""), source_name, num_body_pages
            )
            date_str = _apply_placeholders(
                cover_cfg.get("date", ""), source_name, num_body_pages
            )
            isbn = _apply_placeholders(
                cover_cfg.get("isbn", ""), source_name, num_body_pages
            )
            qr_data = _apply_placeholders(
                cover_cfg.get("qr", ""), source_name, num_body_pages
            )
            metadata = {"edition": edition, "date": date_str, "isbn": isbn}
            template = TEMPLATE_KEYS.get(
                cover_cfg.get("template", DEFAULT_TEMPLATE), "classic"
            )
            custom_pdf = cover_cfg.get("custom_pdf", "")
            if custom_pdf and Path(custom_pdf).is_file():
                try:
                    cover_reader = PdfReader(custom_pdf)
                except Exception as exc:
                    raise ValueError(f"تعذّر قراءة ملف الغلاف المخصص: {exc}") from exc
            else:
                try:
                    cover_bytes = generate_cover_pdf(
                        title, subtitle, author, back_text,
                        cover_cfg.get("theme", DEFAULT_THEME),
                        cover_cfg.get("font_path", ""),
                        template=template,
                        metadata=metadata,
                        logo_path=cover_cfg.get("logo_path", ""),
                        logo_pos=LOGO_POS_KEYS.get(
                            cover_cfg.get("logo_pos", LOGO_POSITIONS[0]), "top-center"
                        ),
                        qr_data=qr_data,
                        bg_image_path=cover_cfg.get("bg_image_path", ""),
                        bg_color=cover_cfg.get("bg_color", ""),
                        text_color=cover_cfg.get("text_color", ""),
                        title_size=int(cover_cfg.get("title_size", 0) or 0),
                        author_size=int(cover_cfg.get("author_size", 0) or 0),
                        show_border=bool(cover_cfg.get("show_border", True)),
                    )
                    cover_buf = io.BytesIO(cover_bytes)
                    cover_reader = PdfReader(cover_buf)
                except Exception as exc:
                    raise ValueError(f"تعذّر توليد الغلاف: {exc}") from exc

    if cover_reader is not None and add_front_cover:
        seq.append((cover_reader, 0))
        seq.append(None)  # blank back of front cover for double-sided printing

    seq.extend((reader, idx) for idx in page_indices)

    if cover_reader is not None and add_back_cover:
        total_no_back = len(seq) + 1
        padded = total_no_back
        if padded % 4:
            padded += 4 - (padded % 4)
        seq.extend([None] * (padded - total_no_back))
        seq.append((cover_reader, 1))
    else:
        padded = num_pages
        if padded % 4:
            padded += 4 - (padded % 4)
        seq.extend([None] * (padded - num_pages))

    num_sheets = len(seq) // 4
    is_arabic = config["is_arabic"]
    add_fold_line = config["add_fold_line"]
    page_numbers = config["page_numbers"]
    page_number_start = config["page_number_start"]

    creep_offsets = _creep_offsets(num_sheets, config.get("creep", 0.0))

    try:
        for i in range(num_sheets):
            if cancel_check and cancel_check():
                raise InterruptedError("cancelled")

            creep_left, creep_right = creep_offsets[i]
            left_x0 = outer_margin
            left_x1 = half_width - spine_margin - creep_left
            right_x0 = half_width + spine_margin + creep_right
            right_x1 = a4_width - outer_margin
            bottom_y = bottom_margin
            top_y = a4_height - top_margin

            front_page = writer.add_blank_page(width=a4_width, height=a4_height)
            back_page = writer.add_blank_page(width=a4_width, height=a4_height)

            if is_arabic:
                p_front_left = 2 * i
                p_front_right = padded - 1 - 2 * i
                p_back_left = padded - 2 - 2 * i
                p_back_right = 2 * i + 1
            else:
                p_front_right = 2 * i
                p_front_left = padded - 1 - 2 * i
                p_back_right = padded - 2 - 2 * i
                p_back_left = 2 * i + 1

            def merge_at(target, pos, is_left):
                if 0 <= pos < len(seq):
                    item = seq[pos]
                    if item is not None:
                        r, idx = item
                        if is_left:
                            _merge_source_page(target, r.pages[idx],
                                               left_x0, bottom_y, left_x1, top_y)
                        else:
                            _merge_source_page(target, r.pages[idx],
                                               right_x0, bottom_y, right_x1, top_y)

            merge_at(front_page, p_front_left, True)
            merge_at(front_page, p_front_right, False)
            if add_fold_line:
                _draw_fold_line(front_page, writer, half_width, a4_height)

            merge_at(back_page, p_back_left, True)
            merge_at(back_page, p_back_right, False)
            if add_fold_line:
                _draw_fold_line(back_page, writer, half_width, a4_height)

            if page_numbers:
                skip_covers = config.get("skip_num_covers", True)
                skip_blanks = config.get("skip_num_blanks", True)
                skip_spec = config.get("skip_num_pages", "")
                skip_set = set(parse_page_range(skip_spec, len(seq))) if skip_spec.strip() else set()
                y_num = 5.0
                for pos, target, is_left in [
                    (p_front_left, front_page, True),
                    (p_front_right, front_page, False),
                    (p_back_left, back_page, True),
                    (p_back_right, back_page, False),
                ]:
                    if not (0 <= pos < len(seq)):
                        continue
                    item = seq[pos]
                    if item is None and skip_blanks:
                        continue
                    if item is not None and cover_reader is not None and item[0] is cover_reader and skip_covers:
                        continue
                    if pos in skip_set:
                        continue
                    book_page_num = pos + 1
                    display = page_number_start + book_page_num - 1
                    cx = (left_x0 + left_x1) / 2.0 if is_left else (right_x0 + right_x1) / 2.0
                    _draw_page_number(target, writer, cx, y_num, str(display))

            if progress_callback:
                progress_callback(i + 1, num_sheets)

        if config.get("bookmarks"):
            try:
                if cover_reader is not None and add_front_cover:
                    writer.add_outline_item("الغلاف الأمامي", 0)
                if cover_reader is not None and add_back_cover:
                    writer.add_outline_item("الغلاف الخلفي", num_sheets * 2 - 1)
            except Exception:
                pass

        if config.get("compress"):
            for p in writer.pages:
                try:
                    p.compress_content_streams()
                except Exception:
                    pass

        if config.get("password"):
            try:
                writer.encrypt(user_password=config["password"],
                               owner_password=config["password"])
            except Exception as exc:
                raise ValueError(f"تعذّر تشفير الملف: {exc}") from exc

        try:
            with open(output_pdf, "wb") as out_fh:
                writer.write(out_fh)
        except Exception:
            try:
                if output_pdf.exists():
                    output_pdf.unlink()
            except OSError:
                pass
            raise
    except Exception:
        try:
            if output_pdf.exists():
                output_pdf.unlink()
        except OSError:
            pass
        raise

    return {
        "input_pages": num_pages,
        "padded_pages": padded,
        "output_pages": num_sheets * 2,
        "sheets": num_sheets,
        "covers_added": cover_reader is not None,
    }


def process_file(input_pdf: Path, out_dir: Path, filename_template: str,
                 config: dict, progress_callback=None, cancel_check=None) -> list:
    """Process a single PDF file. Returns list of (output_path, stats)."""
    if not input_pdf.exists() or not input_pdf.is_file():
        raise FileNotFoundError(f"الملف غير موجود: {input_pdf}")
    if input_pdf.suffix.lower() != ".pdf":
        raise ValueError("الملف المختار ليس PDF.")

    results = []
    try:
        with open(input_pdf, "rb") as in_fh:
            reader = PdfReader(in_fh)

            if reader.is_encrypted:
                try:
                    ok = reader.decrypt("")
                except Exception as exc:
                    raise ValueError(f"تعذّر فك تشفير الملف: {exc}") from exc
                if not ok:
                    raise ValueError("ملف PDF محمي بكلمة سر.")

            total_pages = len(reader.pages)
            if total_pages == 0:
                raise ValueError("ملف PDF لا يحتوي على أي صفحات.")

            page_indices = parse_page_range(config.get("page_range", ""), total_pages)

            if config.get("auto_rotate"):
                _preprocess_auto_rotate(reader, page_indices)

            sig_size = int(config.get("signature_size", 0) or 0)
            stem = input_pdf.stem

            def make_name(extra: str = "") -> Path:
                try:
                    name = filename_template.format(
                        name=stem,
                        date=datetime.date.today().isoformat(),
                        pages=len(page_indices),
                        index=extra,
                    )
                except Exception:
                    name = f"{stem}_كتيب"
                return out_dir / f"{name}.pdf"

            def unique_path(base: Path) -> Path:
                if not base.exists():
                    return base
                n = 2
                while True:
                    cand = base.with_name(f"{base.stem}_{n}{base.suffix}")
                    if not cand.exists():
                        return cand
                    n += 1

            if sig_size <= 0 or sig_size >= len(page_indices):
                out_path = unique_path(make_name())
                stats = _build_booklet(
                    reader, page_indices, out_path, config,
                    progress_callback, cancel_check, stem,
                )
                results.append((out_path, stats))
            else:
                total_sigs = (len(page_indices) + sig_size - 1) // sig_size
                for sig_idx in range(total_sigs):
                    if cancel_check and cancel_check():
                        raise InterruptedError("cancelled")
                    start = sig_idx * sig_size
                    end = min(start + sig_size, len(page_indices))
                    sub_indices = page_indices[start:end]
                    out_path = unique_path(
                        out_dir / f"{stem}_كتيب_جاهز_sig{sig_idx + 1:02d}.pdf"
                    )
                    stats = _build_booklet(
                        reader, sub_indices, out_path, config,
                        progress_callback, cancel_check, stem,
                        add_front_cover=(sig_idx == 0),
                        add_back_cover=(sig_idx == total_sigs - 1),
                    )
                    results.append((out_path, stats))
    except Exception:
        for p, _ in results:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        raise
    return results


# ── CLI mode ────────────────────────────────────────────────────────
def run_cli(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="BookletMaker",
                                description="Convert PDFs to booklets")
    p.add_argument("inputs", nargs="*", help="Input PDF files")
    p.add_argument("--batch", help="Directory of PDFs")
    p.add_argument("--out", default="", help="Output directory")
    p.add_argument("--gui", action="store_true", help="Force GUI")
    p.add_argument("--cover", action="store_true", help="Enable cover")
    p.add_argument("--theme", default=DEFAULT_THEME)
    p.add_argument("--template", default=DEFAULT_TEMPLATE,
                   choices=list(TEMPLATE_KEYS.keys()))
    p.add_argument("--cover-title", default="")
    p.add_argument("--cover-subtitle", default="")
    p.add_argument("--cover-author", default="")
    p.add_argument("--cover-back", default="")
    p.add_argument("--cover-edition", default="")
    p.add_argument("--cover-date", default="")
    p.add_argument("--cover-isbn", default="")
    p.add_argument("--cover-logo", default="")
    p.add_argument("--cover-logo-pos", default=LOGO_POSITIONS[0])
    p.add_argument("--cover-qr", default="")
    p.add_argument("--paper", default=DEFAULT_PAPER, choices=list(PAPER_SIZES.keys()))
    p.add_argument("--direction", default="arabic",
                   choices=["arabic", "english"])
    p.add_argument("--fold", action="store_true", default=True)
    p.add_argument("--no-fold", dest="fold", action="store_false")
    p.add_argument("--margin", type=float, default=DEFAULT_SPINE_MARGIN)
    p.add_argument("--creep", type=float, default=0.0)
    p.add_argument("--compress", action="store_true")
    p.add_argument("--password", default="")
    p.add_argument("--page-numbers", action="store_true")
    p.add_argument("--page-number-start", type=int, default=1)
    p.add_argument("--auto-rotate", action="store_true")
    p.add_argument("--bookmarks", action="store_true")
    p.add_argument("--signature", type=int, default=0)
    p.add_argument("--page-range", default="")
    p.add_argument("--filename-template", default=DEFAULT_FILENAME_TEMPLATE)
    args = p.parse_args(argv)

    files: list[Path] = []
    for inp in args.inputs:
        fp = Path(inp)
        if fp.is_file() and fp.suffix.lower() == ".pdf":
            files.append(fp)
    if args.batch:
        bp = Path(args.batch)
        if bp.is_dir():
            files.extend(sorted(bp.glob("*.pdf")))
    if not files:
        print("No input files.", file=sys.stderr)
        return 1

    out_dir = Path(args.out) if args.out else files[0].parent
    out_dir.mkdir(parents=True, exist_ok=True)

    config = {
        "is_arabic": args.direction == "arabic",
        "add_fold_line": args.fold,
        "spine_margin": args.margin,
        "paper_size": args.paper,
        "creep": args.creep,
        "auto_rotate": args.auto_rotate,
        "bookmarks": args.bookmarks,
        "page_range": args.page_range,
        "page_numbers": args.page_numbers,
        "page_number_start": args.page_number_start,
        "compress": args.compress,
        "password": args.password,
        "signature_size": args.signature,
        "cover": {
            "enabled": args.cover,
            "template": args.template,
            "theme": args.theme,
            "title": args.cover_title,
            "subtitle": args.cover_subtitle,
            "author": args.cover_author,
            "back_text": args.cover_back,
            "edition": args.cover_edition,
            "date": args.cover_date,
            "isbn": args.cover_isbn,
            "logo_path": args.cover_logo,
            "logo_pos": args.cover_logo_pos,
            "qr": args.cover_qr,
            "font_path": "",
        } if args.cover else None,
    }

    ok = 0
    fail = 0
    for fp in files:
        try:
            results = process_file(
                fp, out_dir, args.filename_template, config,
                progress_callback=None, cancel_check=None,
            )
            for out_path, stats in results:
                print(f"✓ {fp.name} → {out_path.name} "
                      f"({stats['sheets']} sheets)")
            ok += len(results)
        except Exception as exc:
            print(f"✗ {fp.name}: {exc}", file=sys.stderr)
            fail += 1
    print(f"\nConverted: {ok} file(s), Failed: {fail}")
    return 0 if fail == 0 else 1


class ToolTip:
    """Lightweight hover tooltip for Tkinter widgets."""

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self._tip: Optional[tk.Toplevel] = None
        self._after_id: Optional[str] = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None) -> None:
        self._cancel()
        self._after_id = self.widget.after(350, self._show)

    def _cancel(self) -> None:
        if self._after_id:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self) -> None:
        if self._tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 16
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self._tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(
            tw, text=self.text, justify="right",
            background="#1e293b", foreground="#ffffff",
            relief="solid", borderwidth=1, padx=8, pady=4,
            font=("Segoe UI", 8),
        )
        lbl.pack()

    def _hide(self, _e=None) -> None:
        self._cancel()
        if self._tip:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


# ── GUI ─────────────────────────────────────────────────────────────
class BookletApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.files: list[Path] = []
        self.file_titles: dict[Path, str] = {}
        self.file_ranges: dict[Path, str] = {}
        self.out_dir: Optional[Path] = None
        self._settings = load_settings()
        self._processing = False
        self._cancel_requested = False
        self._close_after = False
        self._cover_font_path: Optional[Path] = None
        self._loading_per_file = False

        fp = self._settings.get("cover_font", "")
        if fp and Path(fp).exists():
            self._cover_font_path = Path(fp)
        od = self._settings.get("out_dir", "")
        if od and Path(od).is_dir():
            self.out_dir = Path(od)

        self._cover_widgets: list = []
        self._build_window()
        self._build_ui()
        self._refresh_file_list()
        self._update_out_dir_label()
        self._update_font_label()
        self._update_template_placeholder()
        self._toggle_cover_widgets()

        if TKINTERDND_OK:
            try:
                self.root.drop_target_register(DND_FILES)
                self.root.dnd_bind("<<Drop>>", self._on_tkdnd_drop)
            except Exception:
                self.root._drop_target = WindowsDropTarget(
                    self.root, self._handle_dropped_paths
                )
        else:
            self.root._drop_target = WindowsDropTarget(
                self.root, self._handle_dropped_paths
            )
        self._setup_clipboard_bindings()
        self._attach_global_tooltips()

    # ── Window ──
    def _build_window(self):
        self.root.title(f"صانع الكتيبات — Booklet Maker v{__version__}")
        geom = self._settings.get("geometry", "760x760")
        try:
            self.root.geometry(geom)
        except Exception:
            self.root.geometry("760x760")
        self.root.minsize(480, 420)
        self.root.resizable(True, True)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        try:
            base = Path(sys._MEIPASS) if getattr(sys, "_MEIPASS", None) else Path(__file__).parent
            icon = base / "icon.ico"
            if icon.exists():
                self.root.iconbitmap(str(icon))
        except Exception:
            pass

        self.root.bind("<Control-o>", lambda _e: self._add_files())
        self.root.bind("<Return>", lambda _e: self._export_all())
        self.root.bind("<F1>", lambda _e: self._show_help())
        self.root.bind("<Escape>", lambda _e: self._cancel_processing())
        self.root.bind("<F5>", lambda _e: self._preview_selected())
        self.root.bind("<Control-p>", lambda _e: self._preview_selected())

    def _build_ui(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            padding=(14, 7),
            font=("Segoe UI", 10, "bold"),
            background="#e2e8f0",
            foreground=FG_DARK,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#ffffff"), ("active", "#f1f5f9")],
            foreground=[("selected", "#1e3a5f")],
        )
        style.configure("TCombobox", padding=4)
        style.configure("Horizontal.TProgressbar", thickness=10)

        header = tk.Frame(self.root, bg="#1e3a5f", padx=16, pady=10)
        header.pack(fill="x")
        tk.Label(
            header,
            text="صانع الكتيبات — Booklet Maker",
            font=("Segoe UI", 14, "bold"),
            bg="#1e3a5f",
            fg="#ffffff",
        ).pack(side="right")
        tk.Label(
            header,
            text=f"v{__version__}  |  تحويل PDF إلى كتيّب جاهز للطباعة",
            font=("Segoe UI", 9),
            bg="#1e3a5f",
            fg="#cbd5e1",
        ).pack(side="left", pady=(4, 0))

        self.notebook = ttk.Notebook(self.root)

        self.files_tab_page = tk.Frame(self.notebook, bg=BG)
        self.layout_tab_page = tk.Frame(self.notebook, bg=BG)
        self.advanced_tab_page = tk.Frame(self.notebook, bg=BG)
        self.cover_tab_page = tk.Frame(self.notebook, bg=BG)

        self.notebook.add(self.files_tab_page, text=" الملفات ")
        self.notebook.add(self.layout_tab_page, text=" الكتيّب ")
        self.notebook.add(self.advanced_tab_page, text=" متقدم ")
        self.notebook.add(self.cover_tab_page, text=" الغلاف ")

        self.files_tab = self._make_scrollable(self.files_tab_page)
        self.layout_tab = self._make_scrollable(self.layout_tab_page)
        self.advanced_tab = self._make_scrollable(self.advanced_tab_page)
        self.cover_tab = self._make_scrollable(self.cover_tab_page)

        self._build_files_tab()
        self._build_layout_tab()
        self._build_advanced_tab()
        self._build_cover_tab()
        self._build_bottom()
        self.notebook.pack(fill="both", expand=True, padx=12, pady=(8, 6))

    def _make_scrollable(self, container: tk.Frame) -> tk.Frame:
        canvas = tk.Canvas(container, bg=BG, highlightthickness=0, borderwidth=0)
        vbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        hbar = ttk.Scrollbar(container, orient="horizontal", command=canvas.xview)
        inner = tk.Frame(canvas, bg=BG)

        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)

        vbar.pack(side="right", fill="y")
        hbar.pack(side="bottom", fill="x")
        canvas.pack(side="left", fill="both", expand=True)

        def _on_inner_configure(_e=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas_configure(event):
            canvas.itemconfigure(inner_id, width=max(event.width, inner.winfo_reqwidth()))

        def _on_mousewheel(event):
            if canvas.winfo_height() < inner.winfo_reqheight():
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def _on_shift_mousewheel(event):
            if canvas.winfo_width() < inner.winfo_reqwidth():
                canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")

        inner.bind("<Configure>", _on_inner_configure)
        canvas.bind("<Configure>", _on_canvas_configure)
        canvas.bind("<Enter>", lambda _e: (
            canvas.bind_all("<MouseWheel>", _on_mousewheel),
            canvas.bind_all("<Shift-MouseWheel>", _on_shift_mousewheel),
        ))
        canvas.bind("<Leave>", lambda _e: (
            canvas.unbind_all("<MouseWheel>"),
            canvas.unbind_all("<Shift-MouseWheel>"),
        ))
        return inner

    # ── Files tab ──
    def _build_files_tab(self):
        top = tk.Frame(self.files_tab, bg=BG)
        top.pack(fill="x", padx=12, pady=(8, 2))
        self.files_count_label = tk.Label(
            top, text="الملفات المختارة (0)", font=("Segoe UI", 9, "bold"),
            bg=BG, fg=FG_DARK,
        )
        self.files_count_label.pack(side="left")
        tk.Label(
            top, text="اسحب وأفلت ملفات PDF أو مجلدات هنا",
            font=("Segoe UI", 8), bg=BG, fg=BLUE,
        ).pack(side="right")

        list_frame = tk.Frame(self.files_tab, bg=BG)
        list_frame.pack(fill="both", expand=True, padx=12, pady=(2, 4))

        style = ttk.Style()
        try:
            style.configure("Treeview", font=("Segoe UI", 9), rowheight=22)
            style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        except Exception:
            pass

        self.file_tree = ttk.Treeview(
            list_frame, columns=("filename", "title", "range"),
            show="headings", selectmode="extended", height=6,
        )
        self.file_tree.heading("filename", text="الملف")
        self.file_tree.heading("title", text="عنوان الغلاف")
        self.file_tree.heading("range", text="نطاق الصفحات")
        self.file_tree.column("filename", width=230, anchor="w")
        self.file_tree.column("title", width=200, anchor="w")
        self.file_tree.column("range", width=110, anchor="w")

        scroll = tk.Scrollbar(list_frame, orient="vertical",
                              command=self.file_tree.yview)
        self.file_tree.config(yscrollcommand=scroll.set)
        self.file_tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.file_tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        per_frame = tk.Frame(self.files_tab, bg=BG)
        per_frame.pack(fill="x", padx=12, pady=(2, 4))

        tk.Label(per_frame, text="عنوان الغلاف:", font=("Segoe UI", 9),
                 bg=BG, fg=FG_DARK).pack(side="left")
        self.per_file_title_var = tk.StringVar()
        self.per_file_title_var.trace_add("write", self._on_per_field_changed)
        self.per_title_entry = tk.Entry(
            per_frame, textvariable=self.per_file_title_var,
            font=("Segoe UI", 9), width=24, state="disabled",
        )
        self.per_title_entry.pack(side="left", padx=(4, 8), fill="x", expand=True)

        tk.Label(per_frame, text="نطاق الصفحات:", font=("Segoe UI", 9),
                 bg=BG, fg=FG_DARK).pack(side="left")
        self.per_file_range_var = tk.StringVar()
        self.per_file_range_var.trace_add("write", self._on_per_field_changed)
        self.per_range_entry = tk.Entry(
            per_frame, textvariable=self.per_file_range_var,
            font=("Segoe UI", 9), width=14, state="disabled",
        )
        self.per_range_entry.pack(side="left", padx=(4, 0))

        tk.Label(
            self.files_tab,
            text="نطاق الصفحات أمثلة: 1-5، 8، 10-12 (اتركه فارغاً = كل الصفحات)",
            font=("Segoe UI", 8), bg=BG, fg=FG_MUTED,
        ).pack(anchor="w", padx=12, pady=(0, 4))

        btns = tk.Frame(self.files_tab, bg=BG)
        btns.pack(fill="x", padx=12, pady=(0, 6))
        self.add_btn = tk.Button(
            btns, text="إضافة PDF", font=("Segoe UI", 9, "bold"),
            bg=BLUE, fg="white", relief="flat", cursor="hand2",
            activebackground=BLUE_HOVER, command=self._add_files,
        )
        self.add_btn.pack(side="left", ipadx=10, ipady=4)
        self.remove_btn = tk.Button(
            btns, text="إزالة المحدد", font=("Segoe UI", 9),
            bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
            command=self._remove_selected,
        )
        self.remove_btn.pack(side="left", padx=(8, 0), ipadx=8, ipady=4)
        self.clear_btn = tk.Button(
            btns, text="مسح الكل", font=("Segoe UI", 9),
            bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
            command=self._clear_files,
        )
        self.clear_btn.pack(side="left", padx=(8, 0), ipadx=8, ipady=4)

        out_frame = tk.Frame(self.files_tab, bg=BG)
        out_frame.pack(fill="x", padx=12, pady=(0, 8))
        tk.Label(out_frame, text="مجلد الحفظ:", font=("Segoe UI", 9),
                 bg=BG, fg=FG_DARK).pack(side="left")
        self.out_label = tk.Label(
            out_frame, text="بجانب الملفات الأصلية", font=("Segoe UI", 8),
            bg=BG, fg=FG_MUTED, anchor="w",
        )
        self.out_label.pack(side="left", padx=(6, 0), fill="x", expand=True)
        self.out_btn = tk.Button(
            out_frame, text="تغيير...", font=("Segoe UI", 8),
            bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
            command=self._choose_out_dir,
        )
        self.out_btn.pack(side="right", padx=(6, 0), ipadx=6, ipady=2)
        self.out_reset_btn = tk.Button(
            out_frame, text="افتراضي", font=("Segoe UI", 8),
            bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
            command=self._reset_out_dir,
        )
        self.out_reset_btn.pack(side="right", padx=(6, 0), ipadx=6, ipady=2)

    # ── Layout tab ──
    def _build_layout_tab(self):
        frame = tk.LabelFrame(
            self.layout_tab, text=" إعدادات الكتيّب ",
            font=("Segoe UI", 10, "bold"), bg=BG, fg=FG_DARK,
            padx=15, pady=10,
        )
        frame.pack(fill="x", padx=12, pady=(10, 6))

        self.direction_var = tk.StringVar(value=self._settings.get("direction", "arabic"))
        self.paper_var = tk.StringVar(value=self._settings.get("paper_size", DEFAULT_PAPER))
        self.fold_line_var = tk.BooleanVar(value=bool(self._settings.get("fold_line", True)))
        self.margin_var = tk.StringVar(value=str(self._settings.get("spine_margin", DEFAULT_SPINE_MARGIN)))
        self.auto_rotate_var = tk.BooleanVar(value=bool(self._settings.get("auto_rotate", False)))
        self.creep_var = tk.StringVar(value=str(self._settings.get("creep", 0.0)))

        tk.Label(frame, text="اتجاه الكتيّب:", font=("Segoe UI", 9), bg=BG).grid(
            row=0, column=0, sticky="w", pady=3)
        tk.Radiobutton(frame, text="عربي (RTL)", variable=self.direction_var,
                       value="arabic", bg=BG).grid(row=0, column=1, sticky="w", padx=(10, 0))
        tk.Radiobutton(frame, text="إنجليزي (LTR)", variable=self.direction_var,
                       value="english", bg=BG).grid(row=1, column=1, sticky="w", padx=(10, 0))

        tk.Label(frame, text="حجم الورق:", font=("Segoe UI", 9), bg=BG).grid(
            row=2, column=0, sticky="w", pady=3)
        ttk.Combobox(frame, textvariable=self.paper_var, values=list(PAPER_SIZES.keys()),
                     state="readonly", width=15, font=("Segoe UI", 9)).grid(
            row=2, column=1, sticky="w", padx=(10, 0))

        tk.Checkbutton(frame, text="إضافة خط منقّط بالمنتصف للطي",
                       variable=self.fold_line_var, bg=BG).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 3))

        tk.Checkbutton(frame, text="تدوير تلقائي للصفحات الأفقية",
                       variable=self.auto_rotate_var, bg=BG).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=3)

        tk.Label(frame, text="هامش التدبيس (نقطة):", font=("Segoe UI", 9), bg=BG).grid(
            row=5, column=0, sticky="w", pady=3)
        tk.Spinbox(frame, from_=MIN_SPINE_MARGIN, to=MAX_SPINE_MARGIN, width=6,
                   font=("Segoe UI", 9), textvariable=self.margin_var).grid(
            row=5, column=1, sticky="w", padx=(10, 0))

        tk.Label(frame, text="Creep compensation (0-10):", font=("Segoe UI", 9), bg=BG).grid(
            row=6, column=0, sticky="w", pady=3)
        tk.Spinbox(frame, from_=0, to=MAX_CREEP, increment=0.5, width=6,
                   font=("Segoe UI", 9), textvariable=self.creep_var).grid(
            row=6, column=1, sticky="w", padx=(10, 0))

        tk.Label(
            self.layout_tab,
            text="Creep: انزياح الصفحات الداخلية للكتب السميكة (> 32 صفحة).",
            font=("Segoe UI", 8), bg=BG, fg=FG_MUTED,
        ).pack(anchor="w", padx=12, pady=(0, 4))

    # ── Advanced tab ──
    def _build_advanced_tab(self):
        frame1 = tk.LabelFrame(
            self.advanced_tab, text=" ترقيم وحماية ",
            font=("Segoe UI", 10, "bold"), bg=BG, fg=FG_DARK,
            padx=15, pady=8,
        )
        frame1.pack(fill="x", padx=12, pady=(10, 6))

        self.page_numbers_var = tk.BooleanVar(value=bool(self._settings.get("page_numbers", False)))
        self.page_number_start_var = tk.StringVar(value=str(self._settings.get("page_number_start", 1)))
        self.skip_num_covers_var = tk.BooleanVar(value=bool(self._settings.get("skip_num_covers", True)))
        self.skip_num_blanks_var = tk.BooleanVar(value=bool(self._settings.get("skip_num_blanks", True)))
        self.skip_num_pages_var = tk.StringVar(value=str(self._settings.get("skip_num_pages", "")))
        self.auto_open_var = tk.BooleanVar(value=bool(self._settings.get("auto_open", False)))
        self.compress_var = tk.BooleanVar(value=bool(self._settings.get("compress", False)))
        self.password_var = tk.StringVar(value=self._settings.get("password", ""))
        self.bookmarks_var = tk.BooleanVar(value=bool(self._settings.get("bookmarks", False)))

        tk.Checkbutton(frame1, text="إضافة ترقيم صفحات", variable=self.page_numbers_var,
                       bg=BG).grid(row=0, column=0, columnspan=2, sticky="w", pady=3)
        tk.Label(frame1, text="رقم البداية:", font=("Segoe UI", 9), bg=BG).grid(
            row=1, column=0, sticky="w", pady=3)
        tk.Spinbox(frame1, from_=1, to=999, width=6, font=("Segoe UI", 9),
                   textvariable=self.page_number_start_var).grid(
            row=1, column=1, sticky="w", padx=(10, 0))

        tk.Checkbutton(frame1, text="تجاهل الترقيم لصفحات الغلاف",
                       variable=self.skip_num_covers_var, bg=BG).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=2)
        tk.Checkbutton(frame1, text="تجاهل الترقيم للصفحات الفارغة",
                       variable=self.skip_num_blanks_var, bg=BG).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=2)
        tk.Label(frame1, text="تجاهل صفحات محددة:", font=("Segoe UI", 9), bg=BG).grid(
            row=4, column=0, sticky="w", pady=3)
        tk.Entry(frame1, textvariable=self.skip_num_pages_var, width=18,
                 font=("Segoe UI", 9)).grid(row=4, column=1, sticky="w", padx=(10, 0))

        tk.Checkbutton(frame1, text="ضغط المحتوى (أصغر حجماً)",
                       variable=self.compress_var, bg=BG).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=3)
        tk.Checkbutton(frame1, text="فتح الملف تلقائياً بعد التحويل",
                       variable=self.auto_open_var, bg=BG).grid(
            row=6, column=0, columnspan=2, sticky="w", pady=3)

        tk.Checkbutton(frame1, text="إضافة Bookmarks (غلاف أمامي/خلفي)",
                       variable=self.bookmarks_var, bg=BG).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=3)

        tk.Label(frame1, text="كلمة سر (اختياري):", font=("Segoe UI", 9), bg=BG).grid(
            row=4, column=0, sticky="w", pady=3)
        tk.Entry(frame1, textvariable=self.password_var, show="•", width=24,
                 font=("Segoe UI", 9)).grid(
            row=4, column=1, sticky="w", padx=(10, 0))

        frame2 = tk.LabelFrame(
            self.advanced_tab, text=" Signature وتسمية الملف ",
            font=("Segoe UI", 10, "bold"), bg=BG, fg=FG_DARK,
            padx=15, pady=8,
        )
        frame2.pack(fill="x", padx=12, pady=(0, 6))

        self.signature_var = tk.StringVar()
        cur_sig = int(self._settings.get("signature_size", 0) or 0)
        if cur_sig == 0:
            self.signature_var.set(SIGNATURE_OPTIONS[0])
        else:
            self.signature_var.set(str(cur_sig))

        tk.Label(frame2, text="Signatures:", font=("Segoe UI", 9), bg=BG).grid(
            row=0, column=0, sticky="w", pady=3)
        ttk.Combobox(frame2, textvariable=self.signature_var,
                     values=SIGNATURE_OPTIONS, state="readonly", width=20,
                     font=("Segoe UI", 9)).grid(row=0, column=1, sticky="w", padx=(10, 0))

        tk.Label(frame2, text="قالب التسمية:", font=("Segoe UI", 9), bg=BG).grid(
            row=1, column=0, sticky="w", pady=3)
        self.filename_template_var = tk.StringVar(
            value=self._settings.get("filename_template", DEFAULT_FILENAME_TEMPLATE))
        tk.Entry(frame2, textvariable=self.filename_template_var, width=26,
                 font=("Segoe UI", 9)).grid(row=1, column=1, sticky="w", padx=(10, 0))
        tk.Label(frame2, text="{name} {date} {pages}",
                 font=("Segoe UI", 8), bg=BG, fg=FG_MUTED).grid(
            row=2, column=1, sticky="w", padx=(10, 0))

        frame3 = tk.LabelFrame(
            self.advanced_tab, text=" Profiles ",
            font=("Segoe UI", 10, "bold"), bg=BG, fg=FG_DARK,
            padx=15, pady=8,
        )
        frame3.pack(fill="x", padx=12, pady=(0, 6))

        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(
            frame3, textvariable=self.profile_var, values=self._profile_names(),
            state="readonly", width=20, font=("Segoe UI", 9),
        )
        self.profile_combo.grid(row=0, column=0, sticky="w", pady=3)
        tk.Button(frame3, text="تحميل", font=("Segoe UI", 8),
                  bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
                  command=self._load_profile).grid(
            row=0, column=1, sticky="w", padx=(6, 0), ipadx=6, ipady=2)
        tk.Button(frame3, text="حفظ", font=("Segoe UI", 8, "bold"),
                  bg=BLUE, fg="white", relief="flat", cursor="hand2",
                  command=self._save_profile).grid(
            row=0, column=2, sticky="w", padx=(6, 0), ipadx=6, ipady=2)
        tk.Button(frame3, text="حذف", font=("Segoe UI", 8),
                  bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
                  command=self._delete_profile).grid(
            row=0, column=3, sticky="w", padx=(6, 0), ipadx=6, ipady=2)

    def _profile_names(self):
        try:
            return sorted((self._settings.get("profiles") or {}).keys())
        except Exception:
            return []

    def _save_profile(self):
        name = self._safe_ask_string("حفظ Profile", "اسم الـ Profile:", "")
        if not name:
            return
        profiles = dict(self._settings.get("profiles") or {})
        profiles[name] = self._collect_current_config()
        self._settings["profiles"] = profiles
        save_settings(self._settings)
        self.profile_combo.config(values=self._profile_names())
        self.profile_var.set(name)

    def _load_profile(self):
        name = self.profile_var.get()
        if not name:
            return
        profiles = self._settings.get("profiles") or {}
        if name not in profiles:
            return
        cfg = profiles[name]
        self._apply_config(cfg)

    def _delete_profile(self):
        name = self.profile_var.get()
        if not name:
            return
        if not self._safe_askyesno("حذف", f"حذف الـ Profile «{name}»؟"):
            return
        profiles = dict(self._settings.get("profiles") or {})
        profiles.pop(name, None)
        self._settings["profiles"] = profiles
        save_settings(self._settings)
        self.profile_combo.config(values=self._profile_names())
        self.profile_var.set("")

    def _collect_current_config(self) -> dict:
        sig_val = self.signature_var.get()
        try:
            sig_size = 0 if sig_val == SIGNATURE_OPTIONS[0] else int(sig_val)
        except ValueError:
            sig_size = 0
        try:
            margin = float(self.margin_var.get())
        except ValueError:
            margin = DEFAULT_SPINE_MARGIN
        try:
            creep = float(self.creep_var.get())
        except ValueError:
            creep = 0.0
        try:
            pn_start = int(self.page_number_start_var.get())
        except ValueError:
            pn_start = 1
        return {
            "direction": self.direction_var.get(),
            "paper_size": self.paper_var.get(),
            "fold_line": bool(self.fold_line_var.get()),
            "spine_margin": margin,
            "auto_rotate": bool(self.auto_rotate_var.get()),
            "creep": creep,
            "page_numbers": bool(self.page_numbers_var.get()),
            "page_number_start": pn_start,
            "compress": bool(self.compress_var.get()),
            "password": self.password_var.get(),
            "bookmarks": bool(self.bookmarks_var.get()),
            "signature_size": sig_size,
            "filename_template": self.filename_template_var.get(),
            "cover_enabled": bool(self.cover_enabled_var.get()),
            "cover_template": self.template_var.get(),
            "cover_theme": self.theme_var.get(),
            "cover_title": self.cover_title_var.get(),
            "cover_subtitle": self.cover_subtitle_var.get(),
            "cover_author": self.cover_author_var.get(),
            "cover_back": self.back_text.get("1.0", "end").strip(),
            "cover_edition": self.cover_edition_var.get(),
            "cover_date": self.cover_date_var.get(),
            "cover_isbn": self.cover_isbn_var.get(),
            "cover_logo": self.logo_path_var.get(),
            "cover_logo_pos": self.logo_pos_var.get(),
            "cover_qr": self.qr_var.get(),
            "cover_font": str(self._cover_font_path) if self._cover_font_path else "",
        }

    def _apply_config(self, cfg: dict):
        try:
            if "direction" in cfg: self.direction_var.set(cfg["direction"])
            if "paper_size" in cfg: self.paper_var.set(cfg["paper_size"])
            if "fold_line" in cfg: self.fold_line_var.set(bool(cfg["fold_line"]))
            if "spine_margin" in cfg: self.margin_var.set(str(cfg["spine_margin"]))
            if "auto_rotate" in cfg: self.auto_rotate_var.set(bool(cfg["auto_rotate"]))
            if "creep" in cfg: self.creep_var.set(str(cfg["creep"]))
            if "page_numbers" in cfg: self.page_numbers_var.set(bool(cfg["page_numbers"]))
            if "page_number_start" in cfg: self.page_number_start_var.set(str(cfg["page_number_start"]))
            if "compress" in cfg: self.compress_var.set(bool(cfg["compress"]))
            if "password" in cfg: self.password_var.set(cfg["password"])
            if "bookmarks" in cfg: self.bookmarks_var.set(bool(cfg["bookmarks"]))
            if "signature_size" in cfg:
                s = int(cfg["signature_size"])
                self.signature_var.set(SIGNATURE_OPTIONS[0] if s == 0 else str(s))
            if "filename_template" in cfg:
                self.filename_template_var.set(cfg["filename_template"])
            if "cover_enabled" in cfg: self.cover_enabled_var.set(bool(cfg["cover_enabled"]))
            if "cover_template" in cfg: self.template_var.set(cfg["cover_template"])
            if "cover_theme" in cfg: self.theme_var.set(cfg["cover_theme"])
            if "cover_title" in cfg: self.cover_title_var.set(cfg["cover_title"])
            if "cover_subtitle" in cfg: self.cover_subtitle_var.set(cfg["cover_subtitle"])
            if "cover_author" in cfg: self.cover_author_var.set(cfg["cover_author"])
            if "cover_back" in cfg:
                self.back_text.delete("1.0", "end")
                self.back_text.insert("1.0", cfg["cover_back"])
            if "cover_edition" in cfg: self.cover_edition_var.set(cfg["cover_edition"])
            if "cover_date" in cfg: self.cover_date_var.set(cfg["cover_date"])
            if "cover_isbn" in cfg: self.cover_isbn_var.set(cfg["cover_isbn"])
            if "cover_logo" in cfg: self.logo_path_var.set(cfg["cover_logo"])
            if "cover_logo_pos" in cfg: self.logo_pos_var.set(cfg["cover_logo_pos"])
            if "cover_qr" in cfg: self.qr_var.set(cfg["cover_qr"])
            if "cover_font" in cfg:
                fp = cfg["cover_font"]
                if fp and Path(fp).exists():
                    self._cover_font_path = Path(fp)
                else:
                    self._cover_font_path = None
                self._update_font_label()
            self._toggle_cover_widgets()
        except Exception:
            pass

    # ── Cover tab ──
    def _build_cover_tab(self):
        self.cover_enabled_var = tk.BooleanVar(
            value=bool(self._settings.get("cover_enabled", False)))
        self.cover_enabled_cb = tk.Checkbutton(
            self.cover_tab, text="إضافة غلاف أمامي وخلفي",
            variable=self.cover_enabled_var,
            command=self._toggle_cover_widgets, bg=BG,
            font=("Segoe UI", 9, "bold"),
        )
        self.cover_enabled_cb.pack(anchor="w", padx=12, pady=(8, 4))

        f1 = tk.LabelFrame(
            self.cover_tab, text=" نصوص الغلاف ",
            font=("Segoe UI", 10, "bold"), bg=BG, fg=FG_DARK,
            padx=10, pady=6,
        )
        f1.pack(fill="x", padx=12, pady=(0, 4))

        self.cover_title_var = tk.StringVar(value=self._settings.get("cover_title", ""))
        self.cover_subtitle_var = tk.StringVar(value=self._settings.get("cover_subtitle", ""))
        self.cover_author_var = tk.StringVar(value=self._settings.get("cover_author", ""))
        self.cover_edition_var = tk.StringVar(value=self._settings.get("cover_edition", ""))
        self.cover_date_var = tk.StringVar(value=self._settings.get("cover_date", ""))
        self.cover_isbn_var = tk.StringVar(value=self._settings.get("cover_isbn", ""))
        self.template_var = tk.StringVar(value=self._settings.get("cover_template", DEFAULT_TEMPLATE))
        self.theme_var = tk.StringVar(value=self._settings.get("cover_theme", DEFAULT_THEME))
        self.logo_path_var = tk.StringVar(value=self._settings.get("cover_logo", ""))
        self.logo_pos_var = tk.StringVar(value=self._settings.get("cover_logo_pos", LOGO_POSITIONS[0]))
        self.qr_var = tk.StringVar(value=self._settings.get("cover_qr", ""))

        def field(row, label, var, width=32):
            tk.Label(f1, text=label, font=("Segoe UI", 9), bg=BG).grid(
                row=row, column=0, sticky="w", pady=2)
            e = tk.Entry(f1, textvariable=var, width=width, font=("Segoe UI", 9))
            e.grid(row=row, column=1, sticky="w", padx=(8, 0), pady=2)
            return e

        e_title = field(0, "العنوان:", self.cover_title_var)
        e_sub = field(1, "عنوان فرعي:", self.cover_subtitle_var)
        e_author = field(2, "المؤلف/إعداد:", self.cover_author_var)

        tk.Label(f1, text="نص الغلاف الخلفي:", font=("Segoe UI", 9), bg=BG).grid(
            row=3, column=0, sticky="nw", pady=2)
        self.back_text = tk.Text(f1, width=32, height=2, font=("Segoe UI", 9),
                                 wrap="word", relief="solid", bd=1)
        self.back_text.grid(row=3, column=1, sticky="w", padx=(8, 0), pady=2)
        self.back_text.insert("1.0", self._settings.get("cover_back", ""))

        e_edition = field(4, "الطبعة:", self.cover_edition_var)
        e_date = field(5, "التاريخ:", self.cover_date_var)
        e_isbn = field(6, "ISBN:", self.cover_isbn_var)

        f2 = tk.LabelFrame(
            self.cover_tab, text=" الشكل ",
            font=("Segoe UI", 10, "bold"), bg=BG, fg=FG_DARK,
            padx=10, pady=6,
        )
        f2.pack(fill="x", padx=12, pady=(0, 4))

        tk.Label(f2, text="قالب:", font=("Segoe UI", 9), bg=BG).grid(
            row=0, column=0, sticky="w", pady=2)
        cb_template = ttk.Combobox(
            f2, textvariable=self.template_var, values=COVER_TEMPLATES,
            state="readonly", width=15, font=("Segoe UI", 9),
        )
        cb_template.grid(row=0, column=1, sticky="w", padx=(8, 0))

        tk.Label(f2, text="نمط اللون:", font=("Segoe UI", 9), bg=BG).grid(
            row=0, column=2, sticky="w", padx=(20, 0))
        cb_theme = ttk.Combobox(
            f2, textvariable=self.theme_var, values=list(THEMES.keys()),
            state="readonly", width=15, font=("Segoe UI", 9),
        )
        cb_theme.grid(row=0, column=3, sticky="w", padx=(8, 0))

        font_row = tk.Frame(f2, bg=BG)
        font_row.grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))
        tk.Label(font_row, text="خط الغلاف:", font=("Segoe UI", 9),
                 bg=BG).pack(side="left")
        self.font_label = tk.Label(font_row, text="تلقائي",
                                   font=("Segoe UI", 8), bg=BG, fg=FG_MUTED)
        self.font_label.pack(side="left", padx=(6, 0))
        font_btn = tk.Button(
            font_row, text="اختر خط...", font=("Segoe UI", 8),
            bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
            command=self._choose_cover_font,
        )
        font_btn.pack(side="left", padx=(6, 0), ipadx=6, ipady=2)
        auto_font_btn = tk.Button(
            font_row, text="تلقائي", font=("Segoe UI", 8),
            bg="#dfe4ea", fg=FG_DARK, relief="flat", cursor="hand2",
            command=self._auto_cover_font,
        )
        auto_font_btn.pack(side="left", padx=(6, 0), ipadx=6, ipady=2)

        f3 = tk.LabelFrame(
            self.cover_tab, text=" شعار و QR ",
            font=("Segoe UI", 10, "bold"), bg=BG, fg=FG_DARK,
            padx=10, pady=6,
        )
        f3.pack(fill="x", padx=12, pady=(0, 4))

        tk.Label(f3, text="الشعار:", font=("Segoe UI", 9), bg=BG).grid(
            row=0, column=0, sticky="w", pady=2)
        e_logo = tk.Entry(f3, textvariable=self.logo_path_var,
                          width=26, font=("Segoe UI", 9))
        e_logo.grid(row=0, column=1, sticky="w", padx=(8, 0))
        logo_btn = tk.Button(
            f3, text="...", font=("Segoe UI", 8), bg="#dfe4ea", fg=FG_DARK,
            relief="flat", cursor="hand2",
            command=self._choose_logo,
        )
        logo_btn.grid(row=0, column=2, padx=(6, 0), ipadx=4, ipady=2)

        tk.Label(f3, text="موقع:", font=("Segoe UI", 9), bg=BG).grid(
            row=0, column=3, sticky="w", padx=(12, 0))
        cb_logo_pos = ttk.Combobox(
            f3, textvariable=self.logo_pos_var, values=LOGO_POSITIONS,
            state="readonly", width=12, font=("Segoe UI", 9),
        )
        cb_logo_pos.grid(row=0, column=4, sticky="w", padx=(6, 0))

        tk.Label(f3, text="QR (URL):", font=("Segoe UI", 9), bg=BG).grid(
            row=1, column=0, sticky="w", pady=2)
        e_qr = tk.Entry(f3, textvariable=self.qr_var, width=36,
                        font=("Segoe UI", 9))
        e_qr.grid(row=1, column=1, columnspan=3, sticky="w", padx=(8, 0))

        f4 = tk.LabelFrame(
            self.cover_tab, text=" تخصيص إضافي للغلاف ",
            font=("Segoe UI", 9, "bold"), bg=BG, fg=FG_DARK, padx=8, pady=6,
        )
        f4.pack(fill="x", padx=12, pady=(2, 6))

        self.custom_cover_pdf_var = tk.StringVar(
            value=self._settings.get("cover_custom_pdf", "")
        )
        self.cover_bg_color_var = tk.StringVar(
            value=self._settings.get("cover_bg_color", "")
        )
        self.cover_text_color_var = tk.StringVar(
            value=self._settings.get("cover_text_color", "")
        )
        self.cover_show_border_var = tk.BooleanVar(
            value=bool(self._settings.get("cover_show_border", True))
        )

        tk.Label(f4, text="غلاف PDF جاهز:", font=("Segoe UI", 9), bg=BG).grid(
            row=0, column=0, sticky="w", pady=2
        )
        e_custom_pdf = tk.Entry(
            f4, textvariable=self.custom_cover_pdf_var, width=28, font=("Segoe UI", 9)
        )
        e_custom_pdf.grid(row=0, column=1, columnspan=2, sticky="w", padx=(6, 4))

        def _pick_custom_cover_pdf():
            p = filedialog.askopenfilename(
                title="اختر ملف PDF للغلاف",
                filetypes=[("PDF Files", "*.pdf"), ("All Files", "*.*")],
            )
            if p:
                self.custom_cover_pdf_var.set(p)

        custom_pdf_btn = tk.Button(
            f4, text="اختيار...", font=("Segoe UI", 8),
            command=_pick_custom_cover_pdf,
        )
        custom_pdf_btn.grid(row=0, column=3, padx=(2, 0))

        def _pick_color(var: tk.StringVar, title: str):
            from tkinter import colorchooser
            res = colorchooser.askcolor(title=title, initialcolor=var.get() or "#1e3a5f")
            if res and res[1]:
                var.set(res[1])

        tk.Label(f4, text="لون الخلفية:", font=("Segoe UI", 9), bg=BG).grid(
            row=1, column=0, sticky="w", pady=2
        )
        e_bg_col = tk.Entry(
            f4, textvariable=self.cover_bg_color_var, width=10, font=("Segoe UI", 9)
        )
        e_bg_col.grid(row=1, column=1, sticky="w", padx=(6, 4))
        bg_col_btn = tk.Button(
            f4, text="لون...", font=("Segoe UI", 8),
            command=lambda: _pick_color(self.cover_bg_color_var, "اختر لون الخلفية"),
        )
        bg_col_btn.grid(row=1, column=2, sticky="w")

        tk.Label(f4, text="لون النص:", font=("Segoe UI", 9), bg=BG).grid(
            row=2, column=0, sticky="w", pady=2
        )
        e_txt_col = tk.Entry(
            f4, textvariable=self.cover_text_color_var, width=10, font=("Segoe UI", 9)
        )
        e_txt_col.grid(row=2, column=1, sticky="w", padx=(6, 4))
        txt_col_btn = tk.Button(
            f4, text="لون...", font=("Segoe UI", 8),
            command=lambda: _pick_color(self.cover_text_color_var, "اختر لون النص"),
        )
        txt_col_btn.grid(row=2, column=2, sticky="w")

        cb_border = tk.Checkbutton(
            f4, text="إظهار إطار للغلاف", variable=self.cover_show_border_var,
            font=("Segoe UI", 9), bg=BG,
        )
        cb_border.grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))

        def _eyedropper_theme():
            from PIL import ImageGrab
            self.root.iconify()
            overlay = tk.Toplevel(self.root)
            overlay.attributes("-fullscreen", True)
            overlay.attributes("-topmost", True)
            overlay.attributes("-alpha", 0.01)
            overlay.configure(cursor="crosshair")

            def _on_click(event):
                x, y = event.x_root, event.y_root
                overlay.destroy()
                try:
                    img = ImageGrab.grab(bbox=(x, y, x + 1, y + 1))
                    r, g, b = img.getpixel((0, 0))[:3]
                    hex_bg = f"#{r:02x}{g:02x}{b:02x}"
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                    hex_fg = "#ffffff" if lum < 140 else "#111827"
                    self.cover_bg_color_var.set(hex_bg)
                    self.cover_text_color_var.set(hex_fg)
                    if hasattr(self, "status_label"):
                        self.status_label.config(
                            text=f"تم التقاط اللون {hex_bg} وتوليد ثيم الغلاف تلقائياً"
                        )
                except Exception:
                    pass
                finally:
                    self.root.deiconify()

            overlay.bind("<Button-1>", _on_click)
            overlay.bind("<Escape>", lambda _e: (overlay.destroy(), self.root.deiconify()))

        eyedrop_btn = tk.Button(
            f4, text="قطّارة لون من PDF / الشاشة", font=("Segoe UI", 8, "bold"),
            bg="#0f766e", fg="white", relief="flat", cursor="hand2",
            command=_eyedropper_theme,
        )
        eyedrop_btn.grid(row=3, column=2, columnspan=2, sticky="e", pady=(4, 0), ipadx=6, ipady=2)

        ToolTip(e_custom_pdf, "اختر ملف PDF جاهز ليُستخدم كغلاف بدلاً من الغلاف المُولّد")
        ToolTip(e_bg_col, "لون خلفية الغلاف بصيغة Hex مثل #1e3a5f (اتركه فارغاً لاستخدام الثيم)")
        ToolTip(e_txt_col, "لون نصوص الغلاف بصيغة Hex مثل #ffffff")
        ToolTip(cb_border, "إظهار أو إخفاء الإطار المحيط بصفحة الغلاف")
        ToolTip(eyedrop_btn, "انقر لالتقاط أي لون من ملف PDF مفتوح أو من الشاشة وتوليد ثيم كامل تلقائياً")

        tk.Label(
            self.cover_tab,
            text="يمكن استخدام {filename} و {pages} و {date} في أي حقل نصي.",
            font=("Segoe UI", 8), bg=BG, fg=FG_MUTED,
        ).pack(anchor="w", padx=12, pady=(0, 4))

        self._cover_widgets = [
            e_title, e_sub, e_author, self.back_text, e_edition, e_date, e_isbn,
            cb_template, cb_theme, font_btn, auto_font_btn,
            e_logo, logo_btn, cb_logo_pos, e_qr,
            e_custom_pdf, custom_pdf_btn, e_bg_col, bg_col_btn,
            e_txt_col, txt_col_btn, cb_border,
        ]

    def _build_bottom(self):
        btn_frame = tk.Frame(self.root, bg=BG)
        btn_frame.pack(side="bottom", pady=(2, 8))

        self.preview_btn = tk.Button(
            btn_frame, text="معاينة  (F5)",
            font=("Segoe UI", 10, "bold"),
            bg=BLUE, fg="white", relief="flat", cursor="hand2",
            activebackground=BLUE_HOVER, command=self._preview_selected,
        )
        self.preview_btn.pack(side="left", padx=(0, 8), ipadx=15, ipady=5)

        self.export_btn = tk.Button(
            btn_frame, text="تحويل الكل", font=("Segoe UI", 11, "bold"),
            bg=GREEN, fg="white", relief="flat", cursor="hand2",
            activebackground=GREEN_HOVER, command=self._export_all,
        )
        self.export_btn.pack(side="left", ipadx=25, ipady=5)

        self.cancel_btn = tk.Button(
            btn_frame, text="إلغاء", font=("Segoe UI", 10, "bold"),
            bg=RED, fg="white", relief="flat", cursor="hand2",
            activebackground=RED_HOVER, command=self._cancel_processing,
            state="disabled",
        )
        self.cancel_btn.pack(side="left", padx=(10, 0), ipadx=15, ipady=5)

        self.progress = ttk.Progressbar(
            self.root, orient="horizontal", length=560, mode="determinate",
        )
        self.progress.pack(padx=25, pady=(0, 3))
        self.status_label = tk.Label(
            self.root, text="", font=("Segoe UI", 8), bg=BG, fg=BLUE,
        )
        self.status_label.pack(pady=(0, 4))

    # ── Tree / per-file editor ──
    def _on_tree_select(self, _event=None):
        sel = self.file_tree.selection()
        if not sel:
            self.per_title_entry.config(state="disabled")
            self.per_range_entry.config(state="disabled")
            self._loading_per_file = True
            self.per_file_title_var.set("")
            self.per_file_range_var.set("")
            self._loading_per_file = False
            return
        self.per_title_entry.config(state="normal")
        self.per_range_entry.config(state="normal")
        first = Path(sel[0])
        self._loading_per_file = True
        self.per_file_title_var.set(self.file_titles.get(first, ""))
        self.per_file_range_var.set(self.file_ranges.get(first, ""))
        self._loading_per_file = False

    def _on_per_field_changed(self, *_args):
        if self._loading_per_file:
            return
        title_val = self.per_file_title_var.get()
        range_val = self.per_file_range_var.get()
        sel = self.file_tree.selection()
        for iid in sel:
            p = Path(iid)
            self.file_titles[p] = title_val
            self.file_ranges[p] = range_val
            if self.file_tree.exists(iid):
                vals = self.file_tree.item(iid, "values")
                fname = vals[0] if vals else p.name
                self.file_tree.item(iid, values=(fname, title_val, range_val))

    # ── Cover / list helpers ──
    def _toggle_cover_widgets(self):
        enabled = bool(self.cover_enabled_var.get())
        for w in self._cover_widgets:
            try:
                if isinstance(w, ttk.Combobox):
                    w.config(state="readonly" if enabled else "disabled")
                else:
                    w.config(state="normal" if enabled else "disabled")
            except Exception:
                pass

    def _update_font_label(self):
        if self._cover_font_path and self._cover_font_path.exists():
            self.font_label.config(text=self._cover_font_path.name, fg=FG_DARK)
        else:
            self.font_label.config(text="تلقائي", fg=FG_MUTED)

    def _update_template_placeholder(self):
        pass

    def _choose_cover_font(self):
        if not self.cover_enabled_var.get():
            return
        path = filedialog.askopenfilename(
            title="اختر خط TTF",
            filetypes=[("TrueType Font", "*.ttf"), ("All Files", "*.*")],
        )
        if path:
            self._cover_font_path = Path(path)
            self._update_font_label()

    def _auto_cover_font(self):
        if not self.cover_enabled_var.get():
            return
        self._cover_font_path = None
        self._update_font_label()

    def _choose_logo(self):
        if not self.cover_enabled_var.get():
            return
        path = filedialog.askopenfilename(
            title="اختر شعاراً",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.gif"), ("All Files", "*.*")],
        )
        if path:
            self.logo_path_var.set(path)

    # ── Files / output ──
    def _refresh_file_list(self):
        self.file_tree.delete(*self.file_tree.get_children())
        for p in self.files:
            t = self.file_titles.get(p, "")
            r = self.file_ranges.get(p, "")
            iid = str(p)
            if not self.file_tree.exists(iid):
                self.file_tree.insert("", "end", iid=iid, values=(p.name, t, r))
        self.files_count_label.config(text=f"الملفات المختارة ({len(self.files)})")

    def _add_paths(self, paths, update_last_dir=True):
        added = 0
        for p in paths:
            try:
                if p.is_dir():
                    for sub in sorted(p.glob("*.pdf")):
                        if sub.is_file() and sub not in self.files:
                            self.files.append(sub)
                            self.file_titles.setdefault(sub, "")
                            self.file_ranges.setdefault(sub, "")
                            added += 1
                elif p.is_file() and p.suffix.lower() == ".pdf":
                    if p not in self.files:
                        self.files.append(p)
                        self.file_titles.setdefault(p, "")
                        self.file_ranges.setdefault(p, "")
                        added += 1
            except Exception:
                continue
        if added:
            self._refresh_file_list()
        if update_last_dir and self.files:
            try:
                self._settings["last_dir"] = str(self.files[0].parent)
            except Exception:
                pass
        return added

    def _on_tkdnd_drop(self, event):
        try:
            paths = list(self.root.tk.splitlist(event.data))
        except Exception:
            paths = [event.data] if event.data else []
        if paths:
            self._handle_dropped_paths(paths)

    def _handle_dropped_paths(self, raw_paths):
        if self._processing:
            return
        pdf_paths = []
        for raw in raw_paths:
            try:
                p = Path(raw)
                if p.is_dir():
                    pdf_paths.extend(sorted(p.glob("*.pdf")))
                elif p.is_file() and p.suffix.lower() == ".pdf":
                    pdf_paths.append(p)
            except Exception:
                continue
        if not pdf_paths:
            self._safe_warning("تنبيه", "لم يتم العثور على PDF في العناصر المُسقطة.")
            return
        self._add_paths(pdf_paths)
        self.notebook.select(self.files_tab_page)

    def _setup_clipboard_bindings(self):
        self.root.bind_all("<Control-KeyPress>", self._on_ctrl_keypress, add="+")
        for cls in ("Entry", "TEntry", "TCombobox", "Text"):
            self.root.bind_class(cls, "<Button-3>", self._show_text_context_menu, add="+")

    def _attach_global_tooltips(self):
        tips_by_text = {
            "إضافة ملفات": "اختيار ملف واحد أو أكثر من ملفات PDF لإضافتها إلى قائمة التحويل (أو اسحبها وأفلتها هنا).",
            "إضافة مجلد": "اختيار مجلد كامل لإضافة جميع ملفات PDF الموجودة بداخله.",
            "إزالة المحدد": "حذف الملف المحدد حالياً من القائمة.",
            "مسح الكل": "إفراغ قائمة الملفات بالكامل.",
            "تحويل الكل": "بدء تحويل جميع الملفات في القائمة إلى كتيّبات جاهزة للطباعة.",
            "معاينة  (F5)": "عرض معاينة لترتيب صفحات الكتيّب قبل التصدير النهائي.",
            "إلغاء": "إيقاف عملية التحويل الجارية فوراً.",
            "إضافة ترقيم صفحات": "إضافة أرقام صفحات تلقائية أسفل كل صفحة داخل الكتيّب.",
            "تجاهل الترقيم لصفحات الغلاف": "عدم طباعة رقم الصفحة على الغلاف الأمامي والخلفي.",
            "تجاهل الترقيم للصفحات الفارغة": "عدم طباعة رقم الصفحة على الصفحات البيضاء الفارغة.",
            "ضغط المحتوى (أصغر حجماً)": "تقليل حجم ملف PDF الناتج عبر ضغط الجداول والصور.",
            "فتح الملف تلقائياً بعد التحويل": "فتح الكتيّب الناتج تلقائياً في عارض PDF الافتراضي بعد انتهاء التحويل.",
            "إشارات مرجعية (Bookmarks)": "إضافة فهرس إشارات مرجعية للغلاف وبداية التوقيعات داخل ملف PDF.",
            "خط الطيّ": "رسم خط منقّط في منتصف الورقة لتسهيل الطيّ والقص.",
            "تدوير تلقائي": "تدوير الصفحات العمودية/الأفقية تلقائياً لتناسب تخطيط الكتيّب.",
            "إضافة غلاف": "توليد غلاف أمامي وخلفي للكتيّب (مع إضافة صفحة بيضاء بعد الغلاف الأمامي للطباعة على الوجهين).",
            "غلاف أمامي": "تضمين صفحة الغلاف الأمامي في بداية الكتيّب.",
            "غلاف خلفي": "تضمين صفحة الغلاف الخلفي في نهاية الكتيّب.",
            "إظهار إطار للغلاف": "رسم إطار أنيق حول محتوى صفحة الغلاف.",
        }

        def _walk(widget):
            for child in widget.winfo_children():
                try:
                    if isinstance(child, (tk.Button, tk.Checkbutton, tk.Radiobutton)):
                        txt = str(child.cget("text")).strip()
                        if txt in tips_by_text:
                            ToolTip(child, tips_by_text[txt])
                        elif txt:
                            ToolTip(child, f"خيار / زر: {txt}")
                    elif isinstance(child, ttk.Combobox):
                        ToolTip(child, "قائمة منسدلة لاختيار القيمة المناسبة لهذا الإعداد.")
                    elif isinstance(child, tk.Spinbox):
                        ToolTip(child, "أدخل رقماً أو استخدم الأسهم لزيادة أو تقليل القيمة.")
                    elif isinstance(child, tk.Listbox):
                        ToolTip(child, "قائمة ملفات PDF المختارة — يمكنك سحب الملفات وإفلاتها هنا أو لصقها بـ Ctrl+V.")
                except Exception:
                    pass
                _walk(child)

        _walk(self.root)

    @staticmethod
    def _is_text_widget(widget) -> bool:
        return isinstance(widget, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text))

    def _on_ctrl_keypress(self, event):
        code = getattr(event, "keycode", 0)
        widget = event.widget
        is_text = self._is_text_widget(widget)

        if code == 67:  # C
            if is_text:
                widget.event_generate("<<Copy>>")
                return "break"
        elif code == 88:  # X
            if is_text:
                widget.event_generate("<<Cut>>")
                return "break"
        elif code == 65:  # A
            if isinstance(widget, (tk.Entry, ttk.Entry, ttk.Combobox)):
                widget.select_range(0, tk.END)
                widget.icursor(tk.END)
                return "break"
            if isinstance(widget, tk.Text):
                widget.tag_add(tk.SEL, "1.0", tk.END)
                return "break"
        elif code == 86:  # V
            if is_text:
                try:
                    self.root.clipboard_get()
                    widget.event_generate("<<Paste>>")
                    return "break"
                except tk.TclError:
                    pass
            if self._paste_files_from_clipboard():
                return "break"

    def _paste_files_from_clipboard(self) -> bool:
        paths = get_clipboard_files()
        if not paths:
            try:
                text = self.root.clipboard_get().strip()
            except tk.TclError:
                text = ""
            if text:
                candidates = [
                    line.strip().strip('"')
                    for line in text.splitlines()
                    if line.strip()
                ]
                paths = [c for c in candidates if Path(c).exists()]
        if not paths:
            return False
        self._handle_dropped_paths(paths)
        return True

    def _show_text_context_menu(self, event):
        widget = event.widget
        if not self._is_text_widget(widget):
            return
        widget.focus_set()
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="قص", command=lambda: widget.event_generate("<<Cut>>"))
        menu.add_command(label="نسخ", command=lambda: widget.event_generate("<<Copy>>"))
        menu.add_command(label="لصق", command=lambda: widget.event_generate("<<Paste>>"))
        menu.add_separator()
        if isinstance(widget, tk.Text):
            menu.add_command(
                label="تحديد الكل",
                command=lambda: widget.tag_add(tk.SEL, "1.0", tk.END),
            )
        else:
            menu.add_command(
                label="تحديد الكل",
                command=lambda: (widget.select_range(0, tk.END), widget.icursor(tk.END)),
            )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _add_files(self):
        if self._processing:
            return
        initial = self._settings.get("last_dir", "") or None
        paths = filedialog.askopenfilenames(
            title="اختر ملفات PDF", initialdir=initial,
            filetypes=[("PDF Files", "*.pdf"), ("All Files", "*.*")],
        )
        if paths:
            self._add_paths([Path(x) for x in paths])

    def _remove_selected(self):
        if self._processing:
            return
        sel = list(self.file_tree.selection())
        if not sel:
            return
        sel_set = {Path(iid) for iid in sel}
        self.files = [p for p in self.files if p not in sel_set]
        for p in sel_set:
            self.file_titles.pop(p, None)
            self.file_ranges.pop(p, None)
        self._refresh_file_list()

    def _clear_files(self):
        if self._processing:
            return
        self.files.clear()
        self.file_titles.clear()
        self.file_ranges.clear()
        self._refresh_file_list()
        self._on_tree_select()

    def _choose_out_dir(self):
        if self._processing:
            return
        initial = str(self.out_dir) if self.out_dir else (
            self._settings.get("last_dir", "") or None
        )
        path = filedialog.askdirectory(title="اختر مجلد الحفظ", initialdir=initial)
        if path:
            self.out_dir = Path(path)
            self._update_out_dir_label()

    def _reset_out_dir(self):
        if self._processing:
            return
        self.out_dir = None
        self._update_out_dir_label()

    def _update_out_dir_label(self):
        if self.out_dir:
            self.out_label.config(text=str(self.out_dir), fg=FG_DARK)
        else:
            self.out_label.config(text="بجانب الملفات الأصلية", fg=FG_MUTED)

    # ── Safe dialogs ──
    def _safe_warning(self, title, msg):
        try: messagebox.showwarning(title, msg)
        except Exception: pass

    def _safe_error(self, title, msg):
        try: messagebox.showerror(title, msg)
        except Exception: pass

    def _safe_info(self, title, msg):
        try: messagebox.showinfo(title, msg)
        except Exception: pass

    def _safe_askyesno(self, title, msg):
        try: return bool(messagebox.askyesno(title, msg))
        except Exception: return False

    def _safe_ask_string(self, title, prompt, default=""):
        from tkinter import simpledialog
        try:
            return simpledialog.askstring(title, prompt, initialvalue=default)
        except Exception:
            return None

    # ── Preview feature ──
    def _validate_config(self, cfg: dict) -> bool:
        try:
            if not (MIN_SPINE_MARGIN <= cfg["spine_margin"] <= MAX_SPINE_MARGIN):
                raise ValueError
        except Exception:
            self._safe_error("خطأ", "هامش التدبيس خارج النطاق.")
            return False

        if cfg["cover_enabled"]:
            if not REPORTLAB_OK:
                self._safe_error("خطأ", "reportlab غير مثبتة.")
                return False
            if not BIDI_OK:
                self._safe_error("خطأ", "arabic-reshaper/python-bidi غير مثبتة.")
                return False
            if not (self._cover_font_path or find_default_font()):
                self._safe_error("خطأ", "لم يتم العثور على خط TTF.")
                return False
        return True

    def _build_effective_cfg(self, base_cfg: dict, per_title: str,
                             per_range: str) -> dict:
        cfg = dict(base_cfg)
        cfg["page_range"] = per_range or ""
        cfg["is_arabic"] = cfg["direction"] == "arabic"
        cfg["add_fold_line"] = cfg["fold_line"]
        cfg["skip_num_covers"] = bool(self.skip_num_covers_var.get())
        cfg["skip_num_blanks"] = bool(self.skip_num_blanks_var.get())
        cfg["skip_num_pages"] = self.skip_num_pages_var.get().strip()
        cfg["auto_open"] = bool(self.auto_open_var.get())
        if cfg["cover_enabled"]:
            cfg["cover"] = {
                "enabled": True,
                "template": cfg["cover_template"],
                "theme": cfg["cover_theme"],
                "title": per_title or cfg["cover_title"] or "{filename}",
                "subtitle": cfg["cover_subtitle"],
                "author": cfg["cover_author"],
                "back_text": cfg["cover_back"],
                "edition": cfg["cover_edition"],
                "date": cfg["cover_date"],
                "isbn": cfg["cover_isbn"],
                "logo_path": cfg["cover_logo"],
                "logo_pos": cfg["cover_logo_pos"],
                "qr": cfg["cover_qr"],
                "font_path": cfg["cover_font"],
                "custom_pdf": self.custom_cover_pdf_var.get().strip(),
                "bg_color": self.cover_bg_color_var.get().strip(),
                "text_color": self.cover_text_color_var.get().strip(),
                "show_border": self.cover_show_border_var.get(),
            }
        else:
            cfg["cover"] = None
        return cfg

    def _preview_selected(self):
        if self._processing:
            return
        if not self.files:
            self._safe_warning("تنبيه", "أضف ملفاً واحداً على الأقل!")
            return

        sel = list(self.file_tree.selection())
        preview_src = Path(sel[0]) if sel else self.files[0]

        if not preview_src.exists():
            self._safe_warning("تنبيه", "الملف المحدد غير موجود.")
            return

        cfg = self._collect_current_config()
        if not self._validate_config(cfg):
            return

        temp_dir = None
        try:
            temp_dir = Path(tempfile.mkdtemp(prefix="BookletMaker_preview_"))
            per_title = self.file_titles.get(preview_src, "")
            per_range = self.file_ranges.get(preview_src, "")
            eff_cfg = self._build_effective_cfg(cfg, per_title, per_range)

            self._processing = True
            self.status_label.config(text="جاري توليد المعاينة...", fg=BLUE)
            self.root.update()

            try:
                results = process_file(
                    preview_src, temp_dir, cfg["filename_template"], eff_cfg,
                    progress_callback=None, cancel_check=None,
                )
            finally:
                self._processing = False
                self.status_label.config(text="", fg=BLUE)
                self.root.update()

            if not results:
                raise ValueError("لم يتم توليد أي ملف.")

            self._show_preview_dialog(
                temp_dir=temp_dir,
                results=results,
                src_file=preview_src,
                cfg=eff_cfg,
                per_range=per_range,
            )
        except Exception as exc:
            if temp_dir and temp_dir.exists():
                try:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                except Exception:
                    pass
            self._safe_error("خطأ", f"فشل توليد المعاينة:\n{exc}")

    def _compute_spread_preview(self, src_file: Path, cfg: dict,
                                per_range: str) -> str:
        lines = []
        try:
            with open(src_file, "rb") as fh:
                reader = PdfReader(fh)
                if reader.is_encrypted:
                    try:
                        reader.decrypt("")
                    except Exception:
                        pass
                total = len(reader.pages)

            page_indices = parse_page_range(per_range or "", total)
            num_pages = len(page_indices)
            is_arabic = cfg.get("is_arabic", True)
            cover_on = bool(cfg.get("cover") and cfg["cover"].get("enabled"))

            seq = []
            if cover_on:
                seq.append("COVER_FRONT")
            for idx in page_indices:
                seq.append(idx + 1)

            if cover_on:
                total_no_back = len(seq) + 1
                padded = total_no_back
                if padded % 4:
                    padded += 4 - (padded % 4)
                seq.extend([None] * (padded - total_no_back))
                seq.append("COVER_BACK")
            else:
                padded = num_pages
                if padded % 4:
                    padded += 4 - (padded % 4)
                seq.extend([None] * (padded - num_pages))

            num_sheets = len(seq) // 4

            def fmt(v):
                if v is None:
                    return "(فارغ)"
                if v == "COVER_FRONT":
                    return "غلاف أمامي"
                if v == "COVER_BACK":
                    return "غلاف خلفي"
                return f"ص{v}"

            lines.append(f"إجمالي الصفحات المدخلة: {num_pages}")
            lines.append(f"عدد الأوراق: {num_sheets}  ({num_sheets * 2} صفحة إخراج)")
            lines.append("الاتجاه: " + ("عربي (RTL)" if is_arabic else "إنجليزي (LTR)"))
            if cover_on:
                lines.append("الغلاف: ✓ مفعّل (أمامي + خلفي)")
            lines.append("")
            lines.append("ترتيب الأوراق (أول 4 أوراق):")
            lines.append("")

            def get(pos):
                if 0 <= pos < len(seq):
                    return seq[pos]
                return None

            max_show = min(4, num_sheets)
            for i in range(max_show):
                if is_arabic:
                    p_front_left = 2 * i
                    p_front_right = padded - 1 - 2 * i
                    p_back_left = padded - 2 - 2 * i
                    p_back_right = 2 * i + 1
                else:
                    p_front_right = 2 * i
                    p_front_left = padded - 1 - 2 * i
                    p_back_right = padded - 2 - 2 * i
                    p_back_left = 2 * i + 1

                fl = get(p_front_left)
                fr = get(p_front_right)
                bl = get(p_back_left)
                br = get(p_back_right)

                lines.append(f"  الورقة {i+1}:")
                lines.append(f"    الأمام: يسار = {fmt(fl):<10}  |  يمين = {fmt(fr)}")
                lines.append(f"    الخلف: يسار = {fmt(bl):<10}  |  يمين = {fmt(br)}")
                lines.append("")

            if num_sheets > max_show:
                lines.append(f"  ... و {num_sheets - max_show} ورقة أخرى")
        except Exception as exc:
            lines.append(f"(تعذّر حساب التوزيع: {exc})")
        return "\n".join(lines)

    def _show_preview_dialog(self, temp_dir: Path, results: list,
                             src_file: Path, cfg: dict, per_range: str):
        dlg = tk.Toplevel(self.root)
        dlg.title(f"معاينة الكتيّب — {src_file.name}")
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.configure(bg=BG)
        dlg.geometry("700x600")
        dlg.resizable(False, False)

        tk.Label(
            dlg, text="معاينة قبل التصدير",
            font=("Segoe UI", 12, "bold"), bg=BG, fg=FG_DARK,
        ).pack(pady=(12, 4))

        info_frame = tk.Frame(dlg, bg=BG)
        info_frame.pack(fill="x", padx=15, pady=(0, 4))

        info_lines = []
        for out_path, stats in results:
            info_lines.append(f"الملف الناتج: {out_path.name}")
            info_lines.append(
                f"الصفحات: {stats['input_pages']} → {stats['sheets']} أوراق "
                f"({stats['output_pages']} صفحة إخراج)"
            )
            if stats.get("covers_added"):
                info_lines.append("الغلاف: ✓ أمامي + خلفي")
            info_lines.append("")

        info_text = tk.Text(info_frame, height=5, font=("Segoe UI", 9),
                            wrap="word", relief="solid", bd=1)
        info_text.pack(fill="x")
        info_text.insert("1.0", "\n".join(info_lines))
        info_text.config(state="disabled")

        tk.Label(
            dlg, text="ترتيب الأوراق (الصفحات كمصدر):",
            font=("Segoe UI", 9, "bold"), bg=BG, fg=FG_DARK,
        ).pack(anchor="w", padx=15, pady=(6, 2))

        spread_text_widget = tk.Text(dlg, height=15, font=("Consolas", 9),
                                     wrap="word", relief="solid", bd=1)
        spread_text_widget.pack(fill="both", expand=True, padx=15, pady=(0, 8))
        spread_content = self._compute_spread_preview(src_file, cfg, per_range)
        spread_text_widget.insert("1.0", spread_content)
        spread_text_widget.config(state="disabled")

        btn_frame = tk.Frame(dlg, bg=BG)
        btn_frame.pack(pady=(0, 12))

        temp_files = [str(p) for p, _ in results]

        def open_viewer():
            for p in temp_files:
                try:
                    os.startfile(p)
                except Exception:
                    pass

        def do_export():
            export_dir = self.out_dir if self.out_dir else src_file.parent
            try:
                export_dir.mkdir(parents=True, exist_ok=True)
                exported = []
                for temp_path, stats in results:
                    dest = export_dir / temp_path.name
                    if dest.exists():
                        n = 2
                        while True:
                            cand = export_dir / f"{temp_path.stem}_{n}{temp_path.suffix}"
                            if not cand.exists():
                                dest = cand
                                break
                            n += 1
                    shutil.copy2(temp_path, dest)
                    exported.append(str(dest))

                self._safe_info(
                    "تم التصدير",
                    f"تم تصدير {len(exported)} ملف(ات) إلى:\n{export_dir}",
                )
                on_close()
                try:
                    os.startfile(str(export_dir))
                except Exception:
                    pass
            except Exception as exc:
                self._safe_error("خطأ", f"فشل التصدير:\n{exc}")

        def on_close():
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass
            dlg.destroy()

        dlg.protocol("WM_DELETE_WINDOW", on_close)

        tk.Button(
            btn_frame, text="فتح في العارض",
            font=("Segoe UI", 10, "bold"),
            bg=BLUE, fg="white", relief="flat", cursor="hand2",
            activebackground=BLUE_HOVER, command=open_viewer,
        ).pack(side="left", padx=(0, 8), ipadx=15, ipady=5)

        tk.Button(
            btn_frame, text="تصدير هذا الملف",
            font=("Segoe UI", 10, "bold"),
            bg=GREEN, fg="white", relief="flat", cursor="hand2",
            activebackground=GREEN_HOVER, command=do_export,
        ).pack(side="left", padx=(0, 8), ipadx=15, ipady=5)

        tk.Button(
            btn_frame, text="إغلاق",
            font=("Segoe UI", 10, "bold"),
            bg=RED, fg="white", relief="flat", cursor="hand2",
            activebackground=RED_HOVER, command=on_close,
        ).pack(side="left", ipadx=15, ipady=5)

    # ── Export ──
    def _export_all(self):
        if self._processing:
            return
        if not self.files:
            self._safe_warning("تنبيه", "أضف ملفاً واحداً على الأقل!")
            return

        cfg = self._collect_current_config()
        if not self._validate_config(cfg):
            return

        if cfg["cover_enabled"] and cfg["cover_qr"] and not SEGNO_OK:
            self._safe_warning(
                "QR غير متاح",
                "مكتبة segno غير مثبتة، سيتم تجاهل QR.\n"
                "نفّذ: pip install segno",
            )

        if self.out_dir:
            try:
                self.out_dir.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                self._safe_error("خطأ", f"تعذّر إنشاء مجلد الحفظ:\n{exc}")
                return

        jobs = []
        for src in list(self.files):
            if not src.exists():
                continue
            jobs.append((
                src,
                self.file_titles.get(src, ""),
                self.file_ranges.get(src, ""),
            ))
        if not jobs:
            self._safe_warning("تنبيه", "لا توجد ملفات صالحة.")
            return

        self._save_settings_to_disk()
        self._run_batch(jobs, cfg)

    def _save_settings_to_disk(self):
        try:
            cfg = self._collect_current_config()
            self._settings.update(cfg)
            self._settings["out_dir"] = str(self.out_dir) if self.out_dir else ""
            # لا نحفظ قالب التسمية — سيعود للتلقائي عند الفتح القادم
            # ولا نحفظ نصوص الغلاف — تُصفَّر عند كل فتح
            for k in (
                "filename_template",
                "cover_title", "cover_subtitle", "cover_author", "cover_back",
                "cover_edition", "cover_date", "cover_isbn",
                "cover_logo", "cover_qr",
            ):
                self._settings.pop(k, None)
            save_settings(self._settings)
        except Exception:
            pass

    def _run_batch(self, jobs, base_cfg):
        total_files = len(jobs)
        self._processing = True
        self._cancel_requested = False
        self._close_after = False

        for w in (self.export_btn, self.preview_btn, self.add_btn,
                  self.remove_btn, self.clear_btn,
                  self.out_btn, self.out_reset_btn):
            try: w.config(state="disabled")
            except Exception: pass
        self.cancel_btn.config(state="normal")
        self.progress["value"] = 0
        self.status_label.config(text="جاري المعالجة...", fg=BLUE)
        self.root.update()

        successes = 0
        failures: list[tuple[str, str]] = []
        cancelled = False
        _log(f"Batch start: {total_files} file(s)")

        try:
            for idx, (src, per_title, per_range) in enumerate(jobs, 1):
                if self._cancel_requested:
                    cancelled = True
                    break
                self.status_label.config(text=f"ملف {idx}/{total_files}: {src.name}", fg=BLUE)
                self.root.update()

                cfg = self._build_effective_cfg(base_cfg, per_title, per_range)

                out_dir = self.out_dir if self.out_dir else src.parent
                try:
                    out_dir.mkdir(parents=True, exist_ok=True)
                except Exception as exc:
                    failures.append((src.name, f"تعذّر إنشاء مجلد الحفظ: {exc}"))
                    continue

                def make_cb(file_idx):
                    def cb(cur, tot):
                        file_pct = (cur / tot * 100.0) if tot else 100.0
                        overall = ((file_idx - 1) + file_pct / 100.0) / total_files * 100.0
                        self.progress["value"] = overall
                        self.status_label.config(
                            text=f"ملف {file_idx}/{total_files} ({cur}/{tot})",
                            fg=BLUE,
                        )
                        self.root.update()
                    return cb

                try:
                    results = process_file(
                        src, out_dir, cfg["filename_template"], cfg,
                        progress_callback=make_cb(idx),
                        cancel_check=lambda: self._cancel_requested,
                    )
                    successes += len(results)
                    _log(f"OK: {src.name} → {len(results)} output(s)")
                except InterruptedError:
                    cancelled = True
                    break
                except Exception as exc:
                    failures.append((src.name, str(exc)))
                    _log(f"FAIL: {src.name}: {exc}")
        finally:
            self._reset_ui_state()

        if self._close_after:
            self._save_settings_to_disk()
            try: self.root.destroy()
            except Exception: pass
            return

        if cancelled:
            self.progress["value"] = 0
            self.status_label.config(text="تم الإلغاء", fg=FG_MUTED)
            return

        if failures:
            self.status_label.config(text="انتهى مع أخطاء", fg=RED)
            msg = f"نجح: {successes} • فشل: {len(failures)}\n\n"
            msg += "\n".join(f"• {n}: {e}" for n, e in failures[:5])
            if len(failures) > 5:
                msg += "\n..."
            self._safe_error("انتهى مع أخطاء", msg)
        else:
            self.progress["value"] = 100
            self.status_label.config(text="تم بنجاح ✓", fg=GREEN)
            folder = self.out_dir if self.out_dir else jobs[0][0].parent
            if self._safe_askyesno(
                "تم بنجاح",
                f"تم تحويل {successes} ملف(ات).\n\nمجلد الحفظ:\n{folder}\n\nفتح المجلد؟",
            ):
                try: os.startfile(str(folder))
                except Exception: pass

    def _reset_ui_state(self):
        self._processing = False
        self._cancel_requested = False
        for w in (self.export_btn, self.preview_btn, self.add_btn,
                  self.remove_btn, self.clear_btn,
                  self.out_btn, self.out_reset_btn):
            try: w.config(state="normal")
            except Exception: pass
        self.cancel_btn.config(state="disabled")

    def _cancel_processing(self):
        if self._processing:
            self._cancel_requested = True
            self.status_label.config(text="جاري الإلغاء...", fg=FG_MUTED)

    def _show_help(self):
        self._safe_info(
            "مساعدة",
            f"Booklet Maker v{__version__}\n\n"
            "الملفات: اسحب وأفلت PDFs أو مجلدات.\n"
            "لكل ملف: عنوان غلاف مخصص + نطاق صفحات (مثال: 1-5,8,10-12).\n\n"
            "الكتيّب: اتجاه، حجم ورق، خط طي، تدوير، Creep.\n"
            "متقدم: ترقيم، ضغط، كلمة سر، Bookmarks، Signatures، قالب تسمية، Profiles.\n"
            "الغلاف: قوالب (كلاسيكي/بسيط/عصري)، شعار، QR، ISBN.\n\n"
            "اختصارات:\n"
            "• Ctrl+O: إضافة ملفات\n"
            "• F5 / Ctrl+P: معاينة قبل التصدير\n"
            "• Enter: تحويل الكل\n"
            "• Esc: إلغاء\n"
            "• F1: هذه المساعدة\n\n"
            "CLI:\n"
            "  BookletMaker.exe input.pdf --out DIR --cover --theme \"أزرق داكن\"\n"
            "  BookletMaker.exe --batch DIR --out DIR --paper A4",
        )

    def _on_close(self):
        if self._processing:
            if not self._safe_askyesno("تأكيد", "هناك عملية جارية. إلغاء وإغلاق؟"):
                return
            self._cancel_requested = True
            self._close_after = True
            return
        try:
            self._settings["geometry"] = (
                f"{self.root.winfo_width()}x{self.root.winfo_height()}"
                f"+{self.root.winfo_x()}+{self.root.winfo_y()}"
            )
        except Exception:
            pass
        self._save_settings_to_disk()
        self.root.destroy()


def main():
    argv = sys.argv[1:]
    if argv and "--gui" not in argv:
        try:
            return run_cli([a for a in argv if a != "--gui"])
        except SystemExit as e:
            return e.code if isinstance(e.code, int) else 0
        except Exception as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = TkinterDnD.Tk() if TKINTERDND_OK else tk.Tk()
    BookletApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)