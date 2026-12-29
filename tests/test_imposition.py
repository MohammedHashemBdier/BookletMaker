"""Unit & integration tests for imposition math, creep, Cut & Stack, and booklet builder."""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
import pytest
from pypdf import PdfReader

from pressforge import MM_TO_PT
from pressforge.core.page_range import parse_exclusion_set, parse_page_range
from pressforge.engines.imposition import (
    build_booklet_bytes,
    compute_creep_shifts,
    plan_cut_and_stack,
    plan_perfect_bound_sheets,
    plan_saddle_stitch_sheets,
)


def _make_sample_pdf(num_pages: int) -> bytes:
    doc = pymupdf.open()
    for i in range(1, num_pages + 1):
        p = doc.new_page(width=420, height=595)
        p.insert_text((180, 300), f"PAGE_{i}", fontsize=24)
    data = doc.tobytes()
    doc.close()
    return data


def test_parse_page_range_and_exclusions():
    assert parse_page_range("1-3, 5, 8-end", 10) == [0, 1, 2, 4, 7, 8, 9]
    assert parse_page_range("", 4) == [0, 1, 2, 3]
    assert parse_exclusion_set("1,2,5-7", 10) == {0, 1, 4, 5, 6}
    with pytest.raises(ValueError):
        parse_page_range("5-2", 10)


def test_saddle_stitch_rtl_and_ltr():
    # 8-page booklet (2 sheets)
    rtl = plan_saddle_stitch_sheets(8, is_arabic=True)
    assert rtl == [(0, 7, 6, 1), (2, 5, 4, 3)]
    ltr = plan_saddle_stitch_sheets(8, is_arabic=False)
    assert ltr == [(7, 0, 1, 6), (5, 2, 3, 4)]


def test_perfect_bound_plan():
    rtl = plan_perfect_bound_sheets(8, is_arabic=True)
    assert len(rtl) == 2
    assert set(rtl[0]) == {0, 1, 2, 3}
    assert set(rtl[1]) == {4, 5, 6, 7}


def test_creep_shifts_monotonically_increasing():
    shifts = compute_creep_shifts(5, creep_mm=2.0)
    assert len(shifts) == 5
    assert shifts[0] == pytest.approx(0.0)
    assert shifts[-1] == pytest.approx(2.0 * MM_TO_PT)
    assert all(shifts[i] < shifts[i + 1] for i in range(4))


def test_cut_and_stack_exact_guillotine_order():
    # 100 items on 2x2 grid -> 25 sheets, 4 piles
    plan = plan_cut_and_stack(100, cols=2, rows=2)
    assert len(plan) == 25
    piles = [[sheet[pos] for sheet in plan if sheet[pos] is not None] for pos in range(4)]
    assert piles[0] == list(range(0, 25))
    assert piles[1] == list(range(25, 50))
    assert piles[2] == list(range(50, 75))
    assert piles[3] == list(range(75, 100))

    # Non-exact multiple: 7 items on 2x2 -> 2 sheets
    plan7 = plan_cut_and_stack(7, cols=2, rows=2)
    assert len(plan7) == 2
    piles7 = [[sheet[pos] for sheet in plan7 if sheet[pos] is not None] for pos in range(4)]
    assert piles7 == [[0, 1], [2, 3], [4, 5], [6]]


def test_front_cover_only_padding_regression(tmp_path: Path):
    """Regression test for bug #1 & #3: front cover only + blank back + 1-page custom cover must NOT drop pages or crash."""
    body_bytes = _make_sample_pdf(5)
    one_page_cover = tmp_path / "cover1.pdf"
    one_page_cover.write_bytes(_make_sample_pdf(1))

    cfg = {
        "paper_size": "A4",
        "mode": "saddle_stitch",
        "direction": "arabic",
        "duplex_flip": "long_edge",
        "spine_margin": 15.0,
        "creep": 1.0,
        "fold_line": True,
        "crop_marks": True,
        "reg_marks": True,
        "blank_after_front_cover": True,
        "page_numbers": False,
        "cover": {
            "enabled": True,
            "front": True,
            "back": True,  # Custom PDF has only 1 page -> must gracefully skip back without IndexError!
            "custom_pdf": str(one_page_cover),
        },
    }
    out_bytes, stats = build_booklet_bytes(body_bytes, "sample", cfg)
    # 1 front cover + 1 blank + 5 body = 7 -> padded to 8 (2 sheets, 4 output pages)
    assert stats["padded_pages"] == 8
    assert stats["sheets"] == 2
    assert stats["output_pages"] == 4

    reader = PdfReader(io.BytesIO(out_bytes))
    assert len(reader.pages) == 4
    # Long-edge duplex rotates back pages (odd indices) by 180
    assert int(reader.pages[1].get("/Rotate", 0)) == 180
    assert int(reader.pages[3].get("/Rotate", 0)) == 180

    # Verify all 5 body pages survived (none dropped!)
    doc = pymupdf.open(stream=out_bytes, filetype="pdf")
    full_text = "\n".join(p.get_text() for p in doc)
    doc.close()
    for i in range(1, 6):
        assert f"PAGE_{i}" in full_text
