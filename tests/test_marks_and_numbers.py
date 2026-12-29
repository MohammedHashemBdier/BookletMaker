"""Tests for page numbering, conflict-free font /F_PF_NUM, and exclusion rules."""

from __future__ import annotations

import pymupdf

from pressforge.engines.imposition import build_booklet_bytes
from pressforge.engines.marks import format_page_number


def _make_pdf_with_f1(num_pages: int) -> bytes:
    doc = pymupdf.open()
    for i in range(1, num_pages + 1):
        p = doc.new_page(width=420, height=595)
        p.insert_text((180, 300), f"BODY{i}", fontsize=18)
    data = doc.tobytes()
    doc.close()
    return data


def test_format_page_number_arabic_and_templates():
    assert format_page_number(5, 20, "{n} / {total}", arabic_digits=False) == "5 / 20"
    assert format_page_number(12, 20, "- {n} -", arabic_digits=True) == "- ١٢ -"


def test_page_numbering_exclusions_and_no_bang_collision():
    body = _make_pdf_with_f1(4)
    cfg = {
        "paper_size": "A4",
        "mode": "saddle_stitch",
        "direction": "arabic",
        "spine_margin": 12.0,
        "page_numbers": True,
        "page_number_start": 1,
        "page_number_format": "P{n}",
        "skip_num_covers": True,
        "skip_num_blanks": True,
        "skip_num_pages": "1,3",
        "blank_after_front_cover": False,
        "cover": None,
    }
    out_bytes, _stats = build_booklet_bytes(body, "test", cfg)
    doc = pymupdf.open(stream=out_bytes, filetype="pdf")
    txt = "\n".join(p.get_text() for p in doc)
    doc.close()

    # Pages 1 & 3 excluded -> P1 and P3 must NOT appear; P2 and P4 MUST appear cleanly (no '!')
    assert "P1" not in txt
    assert "P3" not in txt
    assert "P2" in txt
    assert "P4" in txt
    assert "!" not in txt
