"""Mathematically verified PDF imposition engine: Saddle-Stitch, Signatures, Perfect Bound, N-Up, Cut & Stack."""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Callable, Optional

from pypdf import PdfReader, PdfWriter

from pressforge import DEFAULT_PAPER, MM_TO_PT, PAPER_SIZES
from pressforge.core.page_range import parse_exclusion_set, parse_page_range
from pressforge.core.pdf_utils import (
    apply_placeholders,
    auto_rotate_landscape_pages,
    find_default_arabic_font,
    merge_pdfs_to_bytes,
    merge_source_page_into_box,
)
from pressforge.engines.cover_engine import generate_cover_pdf
from pressforge.engines.marks import (
    draw_crop_marks,
    draw_fold_line,
    draw_page_number,
    draw_registration_marks,
    format_page_number,
)


def compute_creep_shifts(num_sheets: int, creep_mm: float) -> list[float]:
    """Return horizontal inward creep shift (in pt) per sheet (0..num_sheets-1).

    In true saddle-stitch imposition:
      - Sheet 0 (outermost sheet) has 0.0 pt shift.
      - Sheet num_sheets - 1 (innermost centerfold sheet) has full creep_mm * MM_TO_PT shift.
    Inner sheets shift TOWARD the spine (+shift on left half, -shift on right half)
    without distorting page scale.
    """
    if creep_mm <= 0.0 or num_sheets <= 1:
        return [0.0] * max(0, num_sheets)
    max_pt = float(creep_mm) * MM_TO_PT
    denom = float(num_sheets - 1)
    return [max_pt * (i / denom) for i in range(num_sheets)]


def plan_saddle_stitch_sheets(padded_len: int, is_arabic: bool = True) -> list[tuple[int, int, int, int]]:
    """Plan (front_left, front_right, back_left, back_right) 0-based page indices for each sheet.

    padded_len MUST be a multiple of 4.
    """
    if padded_len <= 0 or padded_len % 4 != 0:
        raise ValueError(f"padded_len must be a positive multiple of 4, got {padded_len}")
    num_sheets = padded_len // 4
    sheets: list[tuple[int, int, int, int]] = []
    for i in range(num_sheets):
        if is_arabic:
            # Arabic RTL: Front cover (0) is on the LEFT of sheet 0 front; Back cover (N-1) is on the RIGHT.
            fl = 2 * i
            fr = padded_len - 1 - 2 * i
            bl = padded_len - 2 - 2 * i
            br = 2 * i + 1
        else:
            # English LTR: Front cover (0) is on the RIGHT of sheet 0 front; Back cover (N-1) is on the LEFT.
            fr = 2 * i
            fl = padded_len - 1 - 2 * i
            br = padded_len - 2 - 2 * i
            bl = 2 * i + 1
        sheets.append((fl, fr, bl, br))
    return sheets


def plan_perfect_bound_sheets(padded_len: int, is_arabic: bool = True) -> list[tuple[int, int, int, int]]:
    """Plan sequential 2-up double-sided sheets for Perfect Binding (cut & glue)."""
    if padded_len <= 0 or padded_len % 4 != 0:
        raise ValueError(f"padded_len must be a positive multiple of 4, got {padded_len}")
    num_sheets = padded_len // 4
    sheets: list[tuple[int, int, int, int]] = []
    for i in range(num_sheets):
        base = i * 4
        if is_arabic:
            sheets.append((base + 2, base + 0, base + 1, base + 3))
        else:
            sheets.append((base + 0, base + 2, base + 3, base + 1))
    return sheets


def plan_cut_and_stack(total_items: int, cols: int, rows: int) -> list[list[Optional[int]]]:
    """Commercial Cut & Stack imposition planner.

    Returns a list of sheets; each sheet is a list of `cols * rows` item indices (or None).
    When printed sequentially and cut on a guillotine into `cols * rows` piles,
    Pile 0 contains [0..S-1], Pile 1 contains [S..2S-1], etc. — zero manual collating!
    """
    if total_items <= 0:
        return []
    per_sheet = max(1, int(cols) * int(rows))
    num_sheets = math.ceil(total_items / per_sheet)
    sheets: list[list[Optional[int]]] = []
    for s in range(num_sheets):
        row_items: list[Optional[int]] = []
        for pos in range(per_sheet):
            item_idx = pos * num_sheets + s
            row_items.append(item_idx if item_idx < total_items else None)
        sheets.append(row_items)
    return sheets


def _resolve_sheet_size(config: dict) -> tuple[float, float]:
    ps = config.get("paper_size", DEFAULT_PAPER)
    if ps == "Custom":
        w = max(100.0, float(config.get("custom_width_mm", 297.0)) * MM_TO_PT)
        h = max(100.0, float(config.get("custom_height_mm", 210.0)) * MM_TO_PT)
        return (w, h)
    return PAPER_SIZES.get(ps, PAPER_SIZES[DEFAULT_PAPER])


def _prepare_cover_reader(cover_cfg: dict, source_name: str, num_body_pages: int) -> Optional[PdfReader]:
    if not cover_cfg or not cover_cfg.get("enabled"):
        return None
    custom_pdf = str(cover_cfg.get("custom_pdf", "") or "").strip()
    if custom_pdf and Path(custom_pdf).is_file():
        r = PdfReader(custom_pdf)
        if r.is_encrypted:
            try:
                r.decrypt("")
            except Exception:
                pass
        return r

    resolved = dict(cover_cfg)
    for k in ("title", "subtitle", "author", "back_text", "edition", "date", "isbn", "qr"):
        raw = resolved.get(k, "")
        if k == "title" and not raw:
            raw = source_name
        resolved[k] = apply_placeholders(raw, source_name, num_body_pages)

    cover_bytes = generate_cover_pdf(resolved)
    return PdfReader(io.BytesIO(cover_bytes))


def _build_sequence(
    reader: PdfReader,
    page_indices: list[int],
    cover_reader: Optional[PdfReader],
    add_front: bool,
    add_back: bool,
    blank_after_front: bool,
) -> list[Optional[tuple[PdfReader, int]]]:
    """Assemble ordered sequence of (reader, page_idx) or None, guaranteed multiple of 4."""
    seq: list[Optional[tuple[PdfReader, int]]] = []
    if cover_reader is not None and add_front and len(cover_reader.pages) >= 1:
        seq.append((cover_reader, 0))
        if blank_after_front:
            seq.append(None)  # Clean inside front cover for double-sided printing

    seq.extend((reader, idx) for idx in page_indices)

    has_back_page = cover_reader is not None and add_back and len(cover_reader.pages) >= 2
    if has_back_page:
        total_with_back = len(seq) + 1
        padded = total_with_back + ((4 - total_with_back % 4) % 4)
        seq.extend([None] * (padded - total_with_back))
        seq.append((cover_reader, 1))
    else:
        # FIXED: always pad based on len(seq), NOT len(page_indices)!
        padded = len(seq) + ((4 - len(seq) % 4) % 4)
        seq.extend([None] * (padded - len(seq)))

    return seq


def _render_booklet_writer(
    seq: list[Optional[tuple[PdfReader, int]]],
    cover_reader: Optional[PdfReader],
    config: dict,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> tuple[PdfWriter, dict]:
    sheet_w, sheet_h = _resolve_sheet_size(config)
    half_w = sheet_w / 2.0

    bleed_pt = max(0.0, float(config.get("bleed_mm", 0.0)) * MM_TO_PT)
    mark_pad = 14.0 if (config.get("crop_marks") or config.get("reg_marks")) else 0.0
    outer_m = float(config.get("outer_margin", 5.0)) + mark_pad + bleed_pt
    top_m = float(config.get("top_bottom_margin", 8.0)) + mark_pad + bleed_pt
    page_numbers = bool(config.get("page_numbers", False))
    bottom_m = max(top_m, 22.0 + mark_pad) if page_numbers else top_m
    spine_m = max(0.0, min(float(config.get("spine_margin", 15.0)), half_w - outer_m - 10.0))

    mode = config.get("mode", "saddle_stitch")
    is_arabic = config.get("direction", "arabic") == "arabic"
    duplex_flip = config.get("duplex_flip", "short_edge")
    sig_size = int(config.get("signature_size", 0) or 0)

    # Split into signatures if mode == "signatures" or sig_size >= 4
    chunks: list[list[Optional[tuple[PdfReader, int]]]] = []
    if sig_size >= 4 and sig_size % 4 == 0 and mode in ("signatures", "saddle_stitch"):
        for start in range(0, len(seq), sig_size):
            chunk = list(seq[start:start + sig_size])
            rem = len(chunk) % 4
            if rem:
                chunk.extend([None] * (4 - rem))
            chunks.append(chunk)
    else:
        chunks = [seq]

    writer = PdfWriter()
    total_sheets = sum(len(ch) // 4 for ch in chunks)
    done_sheets = 0

    skip_covers = bool(config.get("skip_num_covers", True))
    skip_blanks = bool(config.get("skip_num_blanks", True))
    skip_set = parse_exclusion_set(str(config.get("skip_num_pages", "")), len(seq))
    num_start = int(config.get("page_number_start", 1) or 1)
    num_fmt = str(config.get("page_number_format", "{n}") or "{n}")
    num_pos = str(config.get("page_number_position", "bottom_center") or "bottom_center")
    num_ar = bool(config.get("page_number_arabic_digits", False))
    ar_font = find_default_arabic_font() if num_ar else None

    global_offset = 0
    for sig_idx, chunk in enumerate(chunks):
        n_sheets = len(chunk) // 4
        if mode == "perfect_bound":
            plan = plan_perfect_bound_sheets(len(chunk), is_arabic=is_arabic)
            creep_shifts = [0.0] * n_sheets
        else:
            plan = plan_saddle_stitch_sheets(len(chunk), is_arabic=is_arabic)
            creep_shifts = compute_creep_shifts(n_sheets, float(config.get("creep", 0.0)))

        if config.get("bookmarks") and len(chunks) > 1:
            try:
                writer.add_outline_item(f"ملزمة {sig_idx + 1}", len(writer.pages))
            except Exception:
                pass

        for i, (fl, fr, bl, br) in enumerate(plan):
            if cancel_check and cancel_check():
                raise InterruptedError("cancelled")

            shift = creep_shifts[i]
            left_x0 = outer_m
            left_x1 = half_w - spine_m
            right_x0 = half_w + spine_m
            right_x1 = sheet_w - outer_m
            y0 = bottom_m
            y1 = sheet_h - top_m

            front_page = writer.add_blank_page(width=sheet_w, height=sheet_h)
            back_page = writer.add_blank_page(width=sheet_w, height=sheet_h)

            def _place(target, pos: int, is_left: bool) -> None:
                if 0 <= pos < len(chunk):
                    item = chunk[pos]
                    if item is not None:
                        r, idx = item
                        if is_left:
                            merge_source_page_into_box(target, r.pages[idx], left_x0, y0, left_x1, y1, shift_x=+shift)
                        else:
                            merge_source_page_into_box(target, r.pages[idx], right_x0, y0, right_x1, y1, shift_x=-shift)

            _place(front_page, fl, True)
            _place(front_page, fr, False)
            _place(back_page, bl, True)
            _place(back_page, br, False)

            for p_obj in (front_page, back_page):
                if config.get("fold_line"):
                    draw_fold_line(p_obj, writer, half_w, sheet_h)
                if config.get("crop_marks"):
                    draw_crop_marks(p_obj, writer, outer_m - bleed_pt, y0 - bleed_pt, sheet_w - outer_m + bleed_pt, y1 + bleed_pt)
                if config.get("reg_marks"):
                    draw_registration_marks(p_obj, writer, sheet_w, sheet_h)

            if page_numbers:
                for pos, target, is_left in [
                    (fl, front_page, True),
                    (fr, front_page, False),
                    (bl, back_page, True),
                    (br, back_page, False),
                ]:
                    gpos = global_offset + pos
                    if not (0 <= pos < len(chunk)):
                        continue
                    item = chunk[pos]
                    if item is None and skip_blanks:
                        continue
                    if item is not None and cover_reader is not None and item[0] is cover_reader and skip_covers:
                        continue
                    if gpos in skip_set:
                        continue
                    display = format_page_number(num_start + gpos, len(seq), fmt=num_fmt, arabic_digits=num_ar)
                    if num_pos == "bottom_outer":
                        cx = (left_x0 + 18.0) if is_left else (right_x1 - 18.0)
                        ny = max(6.0, mark_pad + 6.0)
                    elif num_pos == "top_outer":
                        cx = (left_x0 + 18.0) if is_left else (right_x1 - 18.0)
                        ny = sheet_h - max(14.0, mark_pad + 12.0)
                    else:
                        cx = (left_x0 + left_x1) / 2.0 if is_left else (right_x0 + right_x1) / 2.0
                        ny = max(6.0, mark_pad + 6.0)
                    draw_page_number(target, writer, cx, ny, display, arabic_font_path=ar_font)

            if duplex_flip == "long_edge":
                back_page.rotate(180)

            done_sheets += 1
            if progress_cb:
                progress_cb(done_sheets, total_sheets)

        global_offset += len(chunk)

    if config.get("bookmarks") and cover_reader is not None:
        try:
            writer.add_outline_item("الغلاف الأمامي", 0)
            if len(writer.pages) >= 2:
                writer.add_outline_item("الغلاف الخلفي", len(writer.pages) - 1)
        except Exception:
            pass

    if config.get("compress"):
        for p_obj in writer.pages:
            try:
                p_obj.compress_content_streams()
            except Exception:
                pass

    if config.get("password"):
        writer.encrypt(user_password=config["password"], owner_password=config["password"])

    stats = {
        "padded_pages": len(seq),
        "sheets": total_sheets,
        "output_pages": len(writer.pages),
        "signatures": len(chunks),
        "covers_added": cover_reader is not None,
    }
    return writer, stats


def build_booklet_bytes(
    input_source: Path | bytes,
    source_name: str,
    config: dict,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> tuple[bytes, dict]:
    """Build an imposed booklet PDF in memory (ideal for instant live preview & tests)."""
    reader = PdfReader(io.BytesIO(input_source)) if isinstance(input_source, bytes) else PdfReader(str(input_source))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            pass
    if config.get("auto_rotate"):
        auto_rotate_landscape_pages(reader)

    indices = parse_page_range(str(config.get("page_range", "")), len(reader.pages))
    if not indices:
        raise ValueError("لا توجد صفحات صالحة للتحويل.")

    cover_cfg = config.get("cover")
    cover_reader = _prepare_cover_reader(cover_cfg, source_name, len(indices)) if cover_cfg else None
    add_front = bool(cover_cfg.get("front", True)) if cover_cfg else False
    add_back = bool(cover_cfg.get("back", True)) if cover_cfg else False
    blank_after = bool(config.get("blank_after_front_cover", True))

    seq = _build_sequence(reader, indices, cover_reader, add_front, add_back, blank_after)
    writer, stats = _render_booklet_writer(seq, cover_reader, config, progress_cb=progress_cb, cancel_check=cancel_check)
    stats["input_pages"] = len(indices)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue(), stats


def export_booklet_file(
    input_paths: list[Path],
    out_dir: Optional[Path],
    config: dict,
    per_file_titles: Optional[dict[Path, str]] = None,
    per_file_ranges: Optional[dict[Path, str]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> list[tuple[Path, dict]]:
    """Export one merged booklet or batch of booklets to disk."""
    if not input_paths:
        raise ValueError("قائمة الملفات فارغة.")

    per_file_titles = per_file_titles or {}
    per_file_ranges = per_file_ranges or {}
    tpl = str(config.get("filename_template", "{name}_كتيب") or "{name}_كتيب")
    results: list[tuple[Path, dict]] = []

    if config.get("merge_files") and len(input_paths) > 1:
        merged_bytes = merge_pdfs_to_bytes(
            input_paths,
            page_ranges=per_file_ranges,
            start_each_on_odd=bool(config.get("chapter_right_start", False)),
        )
        stem = f"{input_paths[0].stem}_مدمج"
        eff_cfg = dict(config)
        eff_cfg["page_range"] = ""
        pdf_bytes, stats = build_booklet_bytes(merged_bytes, stem, eff_cfg, progress_cb=progress_cb, cancel_check=cancel_check)
        dest_dir = out_dir if out_dir else input_paths[0].parent
        dest_dir.mkdir(parents=True, exist_ok=True)
        out_name = apply_placeholders(tpl, stem, stats["input_pages"]) + ".pdf"
        out_path = _unique_path(dest_dir / out_name)
        out_path.write_bytes(pdf_bytes)
        results.append((out_path, stats))
        return results

    for src in input_paths:
        eff_cfg = dict(config)
        eff_cfg["page_range"] = per_file_ranges.get(src, "")
        if eff_cfg.get("cover") and per_file_titles.get(src):
            eff_cfg["cover"] = dict(eff_cfg["cover"])
            eff_cfg["cover"]["title"] = per_file_titles[src]
        pdf_bytes, stats = build_booklet_bytes(src, src.stem, eff_cfg, progress_cb=progress_cb, cancel_check=cancel_check)
        dest_dir = out_dir if out_dir else src.parent
        dest_dir.mkdir(parents=True, exist_ok=True)
        out_name = apply_placeholders(tpl, src.stem, stats["input_pages"]) + ".pdf"
        out_path = _unique_path(dest_dir / out_name)
        out_path.write_bytes(pdf_bytes)
        results.append((out_path, stats))

    return results


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    n = 2
    while True:
        cand = path.with_name(f"{path.stem}_{n}{path.suffix}")
        if not cand.exists():
            return cand
        n += 1
