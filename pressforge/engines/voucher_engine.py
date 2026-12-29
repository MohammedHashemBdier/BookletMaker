"""High-speed Variable Data Printing (VDP) Voucher & Serial Numbering Engine with Cut & Stack N-Up."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from pressforge import DEFAULT_PAPER, DEFAULT_VOUCHER_COLOR, PAPER_SIZES
from pressforge.core.palette import hex_to_rgb
from pressforge.core.pdf_utils import PYMUPDF_OK, find_font_by_name, shape_arabic, to_arabic_digits
from pressforge.engines.imposition import plan_cut_and_stack

if PYMUPDF_OK:
    import pymupdf

try:
    import segno
    SEGNO_OK = True
except Exception:
    SEGNO_OK = False


CUT_STACK_LAYOUTS: dict[str, tuple[int, int]] = {
    "1x1": (1, 1),
    "1x2": (1, 2),
    "2x1": (2, 1),
    "1x3": (1, 3),
    "2x2": (2, 2),
    "2x3": (2, 3),
}


@dataclass
class SerialField:
    """One placed text or QR field on the voucher template (PDF point coordinates)."""

    kind: str = "serial"  # "serial" | "stub" | "csv" | "qr"
    x: float = 232.0      # Center X in PDF points
    y: float = 228.0      # Baseline Y in PDF points
    font_size: float = 10.5
    color_hex: str = DEFAULT_VOUCHER_COLOR
    csv_column: str = ""
    qr_size: float = 48.0


@dataclass
class VoucherJobConfig:
    template_path: Path
    output_path: Path
    start_num: int = 1
    end_num: int = 100
    step: int = 1
    digits: int = 6
    prefix: str = ""
    suffix: str = ""
    copies_per_serial: int = 1
    spoilage_buffer: int = 0
    font_name: str = "Monadi"
    arabic_digits: bool = False
    cut_stack_grid: str = "1x1"
    sheet_size: str = DEFAULT_PAPER
    crop_marks: bool = True
    fields: list[SerialField] = field(default_factory=list)
    csv_rows: list[dict[str, str]] = field(default_factory=list)


def detect_no_anchor(template_path: Path) -> tuple[float, float]:
    """Auto-detect exact center point between 'No:' and Arabic 'الرقم:' on a voucher template."""
    if not PYMUPDF_OK or not template_path.is_file():
        return (232.0, 228.0)
    doc = pymupdf.open(str(template_path))
    try:
        page0 = doc[0]
        no_rects = page0.search_for("No:")
        colon_rects = page0.search_for(":")
        if no_rects:
            space_left = no_rects[0].x1
            y = no_rects[0].y1 - 1.5
            right_colons = [
                r.x0
                for r in colon_rects
                if abs(r.y0 - no_rects[0].y0) < 5 and r.x0 > space_left + 15
            ]
            if right_colons:
                space_right = min(right_colons) - 28.0
                center_x = (space_left + space_right) / 2.0
            else:
                center_x = space_left + 28.0
            return (round(center_x, 2), round(y, 2))
    except Exception:
        pass
    finally:
        doc.close()
    return (232.0, 228.0)


def load_csv_records(csv_path: Path) -> list[dict[str, str]]:
    """Read UTF-8/UTF-8-SIG CSV variable data rows for voucher personalization."""
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def format_serial(
    num: int,
    digits: int,
    prefix: str = "",
    suffix: str = "",
    arabic_digits: bool = False,
) -> str:
    core = f"{num:0{digits}d}"
    text = f"{prefix}{core}{suffix}"
    return to_arabic_digits(text) if arabic_digits else text


def build_serial_sequence(cfg: VoucherJobConfig) -> list[tuple[int, str, dict[str, str]]]:
    """Build exact sequence of (serial_number, formatted_text, csv_row) respecting step, copies, & spoilage."""
    step = max(1, int(cfg.step))
    copies = max(1, int(cfg.copies_per_serial))
    spoilage = max(0, int(cfg.spoilage_buffer))

    effective_end = cfg.end_num + spoilage * step
    digits = max(int(cfg.digits), len(str(abs(effective_end))))
    seq: list[tuple[int, str, dict[str, str]]] = []
    rec_idx = 0
    for n in range(cfg.start_num, effective_end + 1, step):
        text = format_serial(n, digits, cfg.prefix, cfg.suffix, cfg.arabic_digits)
        row = cfg.csv_rows[rec_idx] if rec_idx < len(cfg.csv_rows) else {}
        for _ in range(copies):
            seq.append((n, text, row))
        rec_idx += 1
    return seq


def _stamp_fields_on_page(
    page,
    serial_text: str,
    csv_row: dict[str, str],
    fields: list[SerialField],
    font_file: Optional[Path],
) -> None:
    font_key = "F_VDP" if font_file else "hebo"
    if font_file:
        page.insert_font(fontname=font_key, fontfile=str(font_file))

    for fld in fields:
        r, g, b = hex_to_rgb(fld.color_hex)
        rgb = (r / 255.0, g / 255.0, b / 255.0)
        if fld.kind == "qr" and SEGNO_OK:
            try:
                qr = segno.make(serial_text, error="m")
                buf = io.BytesIO()
                qr.save(buf, kind="png", scale=4, border=1, dark=fld.color_hex, light="#ffffff")
                half = fld.qr_size / 2.0
                rect = pymupdf.Rect(fld.x - half, fld.y - half, fld.x + half, fld.y + half)
                page.insert_image(rect, stream=buf.getvalue())
            except Exception:
                pass
            continue

        if fld.kind == "csv" and fld.csv_column:
            val = shape_arabic(str(csv_row.get(fld.csv_column, "")))
        else:
            val = serial_text

        if not val:
            continue

        try:
            if font_file:
                tw = pymupdf.Font(fontfile=str(font_file)).text_length(val, fontsize=fld.font_size)
            else:
                tw = pymupdf.get_text_length(val, fontname=font_key, fontsize=fld.font_size)
        except Exception:
            tw = len(val) * fld.font_size * 0.52

        x_draw = fld.x - (tw / 2.0)
        page.insert_text(
            (x_draw, fld.y),
            val,
            fontsize=fld.font_size,
            fontname=font_key,
            color=rgb,
        )


def render_voucher_preview_bytes(cfg: VoucherJobConfig) -> bytes:
    """Render a 1-page live preview PDF with the first serial stamped."""
    if not PYMUPDF_OK:
        raise RuntimeError("PyMuPDF (pymupdf) is required.")
    tpl = pymupdf.open(str(cfg.template_path))
    out = pymupdf.open()
    try:
        out.insert_pdf(tpl, from_page=0, to_page=0)
        fields = cfg.fields or [SerialField(*("serial", *detect_no_anchor(cfg.template_path)))]
        font_file = find_font_by_name(cfg.font_name, extra_dirs=[cfg.template_path.parent])
        digits = max(int(cfg.digits), len(str(abs(cfg.end_num))))
        sample = format_serial(cfg.start_num, digits, cfg.prefix, cfg.suffix, cfg.arabic_digits)
        row = cfg.csv_rows[0] if cfg.csv_rows else {}
        _stamp_fields_on_page(out[0], sample, row, fields, font_file)
        return out.tobytes()
    finally:
        out.close()
        tpl.close()


def generate_vouchers_pdf(
    cfg: VoucherJobConfig,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> dict:
    """Generate numbered vouchers (1-up OR commercial Cut & Stack N-Up with crop marks)."""
    if not PYMUPDF_OK:
        raise RuntimeError("مكتبة pymupdf غير مثبتة.")
    if not cfg.template_path.is_file():
        raise FileNotFoundError(f"ملف القالب غير موجود: {cfg.template_path}")

    seq = build_serial_sequence(cfg)
    if not seq:
        raise ValueError("نطاق الترقيم فارغ.")

    fields = cfg.fields
    if not fields:
        ax, ay = detect_no_anchor(cfg.template_path)
        fields = [SerialField(kind="serial", x=ax, y=ay)]

    font_file = find_font_by_name(cfg.font_name, extra_dirs=[cfg.template_path.parent])
    cols, rows = CUT_STACK_LAYOUTS.get(cfg.cut_stack_grid, (1, 1))

    tpl_doc = pymupdf.open(str(cfg.template_path))
    flat_doc = pymupdf.open()
    try:
        total = len(seq)
        for idx, (_n, serial_text, csv_row) in enumerate(seq, start=1):
            if cancel_check and cancel_check():
                raise InterruptedError("cancelled")
            flat_doc.insert_pdf(tpl_doc, from_page=0, to_page=0)
            _stamp_fields_on_page(flat_doc[-1], serial_text, csv_row, fields, font_file)
            if progress_cb and (idx % 25 == 0 or idx == total):
                progress_cb(idx, total)

        cfg.output_path.parent.mkdir(parents=True, exist_ok=True)

        if cols == 1 and rows == 1:
            # 1-up direct save with object deduplication (fast + tiny even for 1M pages!)
            flat_doc.save(str(cfg.output_path), garbage=3, deflate=True)
            return {"vouchers": total, "sheets": total, "layout": "1x1", "output_path": cfg.output_path}

        # Cut & Stack N-Up imposition!
        sheet_w, sheet_h = PAPER_SIZES.get(cfg.sheet_size, PAPER_SIZES[DEFAULT_PAPER])
        plan = plan_cut_and_stack(total, cols, rows)
        imposed = pymupdf.open()
        margin = 18.0 if cfg.crop_marks else 8.0
        cell_w = (sheet_w - 2.0 * margin) / cols
        cell_h = (sheet_h - 2.0 * margin) / rows

        try:
            for s_idx, slot_indices in enumerate(plan, start=1):
                if cancel_check and cancel_check():
                    raise InterruptedError("cancelled")
                sheet = imposed.new_page(width=sheet_w, height=sheet_h)
                for pos, item_idx in enumerate(slot_indices):
                    if item_idx is None:
                        continue
                    r_i = pos // cols
                    c_i = pos % cols
                    rx0 = margin + c_i * cell_w
                    ry0 = margin + r_i * cell_h
                    rect = pymupdf.Rect(rx0, ry0, rx0 + cell_w, ry0 + cell_h)
                    sheet.show_pdf_page(rect, flat_doc, item_idx, keep_proportion=True)

                if cfg.crop_marks:
                    shape = sheet.new_shape()
                    for c_i in range(cols + 1):
                        gx = margin + c_i * cell_w
                        shape.draw_line((gx, 4), (gx, margin - 3))
                        shape.draw_line((gx, sheet_h - margin + 3), (gx, sheet_h - 4))
                    for r_i in range(rows + 1):
                        gy = margin + r_i * cell_h
                        shape.draw_line((4, gy), (margin - 3, gy))
                        shape.draw_line((sheet_w - margin + 3, gy), (sheet_w - 4, gy))
                    shape.finish(color=(0, 0, 0), width=0.5)
                    shape.commit()

                if progress_cb and (s_idx % 10 == 0 or s_idx == len(plan)):
                    progress_cb(s_idx, len(plan))

            imposed.save(str(cfg.output_path), garbage=3, deflate=True)
            return {
                "vouchers": total,
                "sheets": len(plan),
                "layout": cfg.cut_stack_grid,
                "output_path": cfg.output_path,
            }
        finally:
            imposed.close()
    finally:
        flat_doc.close()
        tpl_doc.close()
