"""Settings persistence, portable mode, and built-in print-shop presets."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pressforge import DEFAULT_PAPER, DEFAULT_VOUCHER_COLOR


def get_app_dir() -> Path:
    """Return the persistent directory beside the .exe (frozen) or project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def get_settings_path() -> Path:
    """Support portable mode beside the app, or ~/.pressforge_studio with safe fallback."""
    app_dir = get_app_dir()
    portable = app_dir / "pressforge_settings.json"
    if portable.exists():
        return portable
    cfg_dir = Path.home() / ".pressforge_studio"
    try:
        cfg_dir.mkdir(parents=True, exist_ok=True)
        return cfg_dir / "settings.json"
    except OSError:
        return portable


BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "a5_booklet_on_a4": {
        "label_ar": "كتيّب A5 على ورق A4 (الأكثر شيوعاً)",
        "label_en": "A5 Booklet on A4 (Most Common)",
        "paper_size": "A4",
        "mode": "saddle_stitch",
        "signature_size": 0,
        "direction": "arabic",
        "spine_margin": 15.0,
        "creep": 0.0,
        "duplex_flip": "short_edge",
        "fold_line": True,
        "crop_marks": False,
        "blank_after_front_cover": True,
    },
    "thick_book_sig16": {
        "label_ar": "كتاب سميك — ملازم 16 صفحة + تعويض زحف",
        "label_en": "Thick Book — 16-Page Signatures + Creep",
        "paper_size": "A4",
        "mode": "signatures",
        "signature_size": 16,
        "direction": "arabic",
        "spine_margin": 18.0,
        "creep": 1.5,
        "duplex_flip": "short_edge",
        "fold_line": True,
        "crop_marks": True,
        "blank_after_front_cover": True,
    },
    "press_sra3_pro": {
        "label_ar": "مطبعة تجارية — SRA3 + علامات قص + تسييل 3mm",
        "label_en": "Commercial Print Shop — SRA3 + Crop Marks + 3mm Bleed",
        "paper_size": "SRA3",
        "mode": "saddle_stitch",
        "signature_size": 0,
        "direction": "arabic",
        "spine_margin": 14.0,
        "creep": 1.0,
        "bleed_mm": 3.0,
        "duplex_flip": "short_edge",
        "fold_line": True,
        "crop_marks": True,
        "reg_marks": True,
        "blank_after_front_cover": True,
    },
    "perfect_bound_a4": {
        "label_ar": "تجليد حراري (غراء) — Perfect Bound على A4",
        "label_en": "Perfect Bound (Glue) — 2-Up Sequential on A4",
        "paper_size": "A4",
        "mode": "perfect_bound",
        "signature_size": 0,
        "direction": "arabic",
        "spine_margin": 20.0,
        "creep": 0.0,
        "duplex_flip": "short_edge",
        "fold_line": False,
        "crop_marks": True,
        "blank_after_front_cover": True,
    },
    "alfath_vouchers": {
        "label_ar": "سندات قبض شركة الفتح (#79252A + خط Monadi)",
        "label_en": "Al-Fath Receipt Vouchers (#79252A + Monadi)",
        "voucher_color": DEFAULT_VOUCHER_COLOR,
        "voucher_font": "Monadi",
        "voucher_digits": 6,
        "voucher_auto_name": True,
        "voucher_cut_stack": "1x1",
    },
}


DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "ar",
    "theme": "dark",
    "geometry": "1280x820",
    "last_dir": "",
    "out_dir": "",
    # Booklet defaults
    "paper_size": DEFAULT_PAPER,
    "custom_width_mm": 297.0,
    "custom_height_mm": 210.0,
    "mode": "saddle_stitch",
    "signature_size": 0,
    "split_signatures": False,
    "direction": "arabic",
    "duplex_flip": "short_edge",
    "spine_margin": 15.0,
    "outer_margin": 5.0,
    "top_bottom_margin": 8.0,
    "creep": 0.0,
    "bleed_mm": 0.0,
    "fold_line": True,
    "crop_marks": False,
    "reg_marks": False,
    "auto_rotate": True,
    "merge_files": False,
    "chapter_right_start": False,
    "page_numbers": False,
    "page_number_start": 1,
    "page_number_format": "{n}",
    "page_number_position": "bottom_center",
    "page_number_arabic_digits": False,
    "skip_num_covers": True,
    "skip_num_blanks": True,
    "skip_num_pages": "",
    "blank_after_front_cover": True,
    "compress": False,
    "bookmarks": True,
    "auto_open": True,
    "password": "",
    "filename_template": "{name}_كتيب",
    # Cover defaults
    "cover_enabled": False,
    "cover_front": True,
    "cover_back": True,
    "cover_template": "classic",
    "cover_theme": "navy",
    "cover_title": "",
    "cover_subtitle": "",
    "cover_author": "",
    "cover_back_text": "",
    "cover_edition": "",
    "cover_date": "",
    "cover_isbn": "",
    "cover_logo": "",
    "cover_logo_pos": "top-center",
    "cover_qr": "",
    "cover_font": "",
    "cover_custom_pdf": "",
    "cover_bg_image": "",
    "cover_bg_opacity": 0.30,
    "cover_bg_color": "",
    "cover_text_color": "",
    "cover_accent_color": "",
    "cover_title_size": 28,
    "cover_subtitle_size": 15,
    "cover_author_size": 14,
    "cover_show_border": True,
    "cover_full_wrap": False,
    "cover_paper_gsm": "80 gsm (ورق طباعة قياسي / Standard)",
    # Voucher defaults
    "voucher_template": "",
    "voucher_start": 1,
    "voucher_end": 100,
    "voucher_step": 1,
    "voucher_digits": 6,
    "voucher_prefix": "",
    "voucher_suffix": "",
    "voucher_copies_per_serial": 1,
    "voucher_spoilage_buffer": 0,
    "voucher_color": DEFAULT_VOUCHER_COLOR,
    "voucher_font": "Monadi",
    "voucher_font_size": 10.5,
    "voucher_arabic_digits": False,
    "voucher_cut_stack": "1x1",
    "voucher_sheet_size": "A4",
    "voucher_crop_marks": True,
    "voucher_auto_name": True,
    "voucher_auto_open": True,
    "voucher_qr_enabled": False,
    "voucher_qr_prefix": "",
    "user_profiles": {},
}


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    path = get_settings_path()
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception:
            pass
    return data


def save_settings(settings: dict[str, Any]) -> None:
    path = get_settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(settings, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass
