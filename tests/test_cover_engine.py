"""Tests for Smart Cover Studio (6 templates, Full-Wrap Cover, and PDF Palette extraction)."""

from __future__ import annotations

import pymupdf
import pytest

from pressforge import MM_TO_PT
from pressforge.core.palette import build_theme_from_color, extract_theme_from_pdf
from pressforge.engines.cover_engine import (
    COVER_TEMPLATES,
    generate_cover_pdf,
    generate_full_wrap_cover_pdf,
)


@pytest.mark.parametrize("tpl_key,_ar,_en", COVER_TEMPLATES)
def test_all_six_cover_templates_render(tpl_key: str, _ar: str, _en: str):
    cfg = {
        "template": tpl_key,
        "theme": "burgundy",
        "title": "دليل الطباعة الاحترافية",
        "subtitle": "الإصدار الثالث",
        "author": "شركة الفتح",
        "back_text": "ملخص تعريفي على الغلاف الخلفي للكتاب.",
        "edition": "الطبعة الأولى",
        "date": "2026",
        "isbn": "978-0-00-000000-0",
        "qr": "https://github.com/MohammedHashemBdier",
        "title_size": 30,
        "author_size": 14,
        "show_border": True,
    }
    pdf_bytes = generate_cover_pdf(cfg)
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    assert len(doc) == 2
    doc.close()


def test_full_wrap_cover_geometry():
    trim_w, trim_h = 420.0, 595.0
    spine_mm = 12.0
    bleed_mm = 3.0
    pdf_bytes = generate_full_wrap_cover_pdf(
        {"template": "modern", "theme": "navy", "title": "كتاب كامل"},
        trim_w_pt=trim_w,
        trim_h_pt=trim_h,
        spine_mm=spine_mm,
        bleed_mm=bleed_mm,
        is_arabic=True,
    )
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    assert len(doc) == 1
    rect = doc[0].rect
    expected_w = trim_w * 2.0 + spine_mm * MM_TO_PT + 2.0 * (bleed_mm * MM_TO_PT + 18.0)
    assert rect.width == pytest.approx(expected_w, abs=0.5)
    doc.close()


def test_palette_extraction_and_theme_synthesis():
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=200)
    page.draw_rect(pymupdf.Rect(10, 10, 190, 190), color=(0.47, 0.15, 0.16), fill=(0.47, 0.15, 0.16))
    pdf_bytes = doc.tobytes()
    doc.close()

    theme = extract_theme_from_pdf(pdf_bytes)
    assert theme is not None
    assert theme["accent"].startswith("#")
    synth = build_theme_from_color("#79252A")
    assert synth["on_seed"] == "#ffffff"
