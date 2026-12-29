"""Tests for Voucher Serial Engine (1-up, Cut & Stack 2x2, NCR copies, spoilage, preflight)."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from pressforge.core.preflight import analyze_pdf, calculate_spine_mm
from pressforge.engines.voucher_engine import (
    SerialField,
    VoucherJobConfig,
    build_serial_sequence,
    detect_no_anchor,
    generate_vouchers_pdf,
)


def _make_voucher_template(path: Path) -> Path:
    doc = pymupdf.open()
    p = doc.new_page(width=420, height=297)
    p.insert_text((160, 100), "No:", fontsize=12)
    p.insert_text((280, 100), ":", fontsize=12)
    doc.save(str(path))
    doc.close()
    return path


def test_serial_sequence_ncr_and_spoilage(tmp_path: Path):
    tpl = _make_voucher_template(tmp_path / "tpl.pdf")
    cfg = VoucherJobConfig(
        template_path=tpl,
        output_path=tmp_path / "out.pdf",
        start_num=1,
        end_num=3,
        digits=4,
        prefix="F-",
        copies_per_serial=2,
        spoilage_buffer=1,
    )
    seq = build_serial_sequence(cfg)
    # 1..3 + 1 spoilage = 4 numbers * 2 NCR copies = 8 pages
    assert [t for _n, t, _r in seq] == [
        "F-0001", "F-0001", "F-0002", "F-0002",
        "F-0003", "F-0003", "F-0004", "F-0004",
    ]


def test_voucher_1up_and_cut_and_stack_2x2(tmp_path: Path):
    tpl = _make_voucher_template(tmp_path / "tpl.pdf")
    ax, ay = detect_no_anchor(tpl)
    assert ax > 160

    out_2x2 = tmp_path / "cutstack.pdf"
    cfg = VoucherJobConfig(
        template_path=tpl,
        output_path=out_2x2,
        start_num=1,
        end_num=8,
        digits=6,
        cut_stack_grid="2x2",
        sheet_size="A4",
        crop_marks=True,
        fields=[SerialField(kind="serial", x=ax, y=ay)],
    )
    stats = generate_vouchers_pdf(cfg)
    assert stats["vouchers"] == 8
    assert stats["sheets"] == 2

    doc = pymupdf.open(str(out_2x2))
    assert len(doc) == 2
    s1_txt = doc[0].get_text()
    s2_txt = doc[1].get_text()
    doc.close()
    # Cut & Stack 8 items on 2x2 (2 sheets):
    # Sheet 1 holds items 1, 3, 5, 7 (pile tops); Sheet 2 holds 2, 4, 6, 8 (pile bottoms)!
    for num in ("000001", "000003", "000005", "000007"):
        assert num in s1_txt
    for num in ("000002", "000004", "000006", "000008"):
        assert num in s2_txt


def test_preflight_and_spine_calculator(tmp_path: Path):
    tpl = _make_voucher_template(tmp_path / "sample.pdf")
    rep = analyze_pdf(tpl, has_cover=True, blank_after_front=True)
    assert rep.page_count == 1
    assert rep.sheets_needed == 1  # 1 cover + 1 blank + 1 body + 1 back = 4 -> 1 sheet
    assert calculate_spine_mm(100) > 5.0
