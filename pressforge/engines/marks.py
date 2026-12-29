"""Prepress marks (crop, registration, fold) and conflict-free PDF page numbering."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject

from pressforge.core.pdf_utils import append_content_stream, shape_arabic, to_arabic_digits

try:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas as rl_canvas
    REPORTLAB_OK = True
except Exception:
    REPORTLAB_OK = False

_REGISTERED_NUM_FONTS: dict[str, str] = {}


def _ensure_unique_number_font(page, writer: PdfWriter) -> None:
    """Register a guaranteed-unique /F_PF_NUM Helvetica font to prevent glyph collisions."""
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

    if "/F_PF_NUM" not in fonts:
        helv = DictionaryObject()
        helv[NameObject("/Type")] = NameObject("/Font")
        helv[NameObject("/Subtype")] = NameObject("/Type1")
        helv[NameObject("/BaseFont")] = NameObject("/Helvetica")
        fonts[NameObject("/F_PF_NUM")] = writer._add_object(helv)


def draw_fold_line(page, writer: PdfWriter, center_x: float, page_h: float) -> None:
    """Draw a subtle dashed fold guide down the spine center."""
    cmd = (
        f"q 0.55 0.55 0.55 RG 0.5 w [4 4] 0 d "
        f"{center_x:.2f} 6 m {center_x:.2f} {page_h - 6:.2f} l S Q\n"
    ).encode("ascii")
    append_content_stream(page, writer, cmd)


def draw_crop_marks(
    page,
    writer: PdfWriter,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    mark_len: float = 12.0,
    offset: float = 4.0,
) -> None:
    """Draw commercial guillotine crop marks around a trim box [x0, y0, x1, y1]."""
    cmds = ["q 0 0 0 RG 0.4 w"]
    # Bottom-left
    cmds.append(f"{x0 - offset - mark_len:.2f} {y0:.2f} m {x0 - offset:.2f} {y0:.2f} l S")
    cmds.append(f"{x0:.2f} {y0 - offset - mark_len:.2f} m {x0:.2f} {y0 - offset:.2f} l S")
    # Bottom-right
    cmds.append(f"{x1 + offset:.2f} {y0:.2f} m {x1 + offset + mark_len:.2f} {y0:.2f} l S")
    cmds.append(f"{x1:.2f} {y0 - offset - mark_len:.2f} m {x1:.2f} {y0 - offset:.2f} l S")
    # Top-left
    cmds.append(f"{x0 - offset - mark_len:.2f} {y1:.2f} m {x0 - offset:.2f} {y1:.2f} l S")
    cmds.append(f"{x0:.2f} {y1 + offset:.2f} m {x0:.2f} {y1 + offset + mark_len:.2f} l S")
    # Top-right
    cmds.append(f"{x1 + offset:.2f} {y1:.2f} m {x1 + offset + mark_len:.2f} {y1:.2f} l S")
    cmds.append(f"{x1:.2f} {y1 + offset:.2f} m {x1:.2f} {y1 + offset + mark_len:.2f} l S")
    cmds.append("Q\n")
    append_content_stream(page, writer, ("\n".join(cmds)).encode("ascii"))


def draw_registration_marks(page, writer: PdfWriter, page_w: float, page_h: float) -> None:
    """Draw crosshair registration targets at top, bottom, left, and right midpoints."""
    r = 4.5
    pad = 9.0
    points = [
        (page_w / 2.0, pad),
        (page_w / 2.0, page_h - pad),
        (pad, page_h / 2.0),
        (page_w - pad, page_h / 2.0),
    ]
    cmds = ["q 0 0 0 RG 0.4 w"]
    for cx, cy in points:
        cmds.append(f"{cx - r * 1.6:.2f} {cy:.2f} m {cx + r * 1.6:.2f} {cy:.2f} l S")
        cmds.append(f"{cx:.2f} {cy - r * 1.6:.2f} m {cx:.2f} {cy + r * 1.6:.2f} l S")
        # Approximate circle using 4 cubic Bezier segments
        k = r * 0.5522847
        cmds.append(
            f"{cx + r:.2f} {cy:.2f} m "
            f"{cx + r:.2f} {cy + k:.2f} {cx + k:.2f} {cy + r:.2f} {cx:.2f} {cy + r:.2f} c "
            f"{cx - k:.2f} {cy + r:.2f} {cx - r:.2f} {cy + k:.2f} {cx - r:.2f} {cy:.2f} c "
            f"{cx - r:.2f} {cy - k:.2f} {cx - k:.2f} {cy - r:.2f} {cx:.2f} {cy - r:.2f} c "
            f"{cx + k:.2f} {cy - r:.2f} {cx + r:.2f} {cy - k:.2f} {cx + r:.2f} {cy:.2f} c S"
        )
    cmds.append("Q\n")
    append_content_stream(page, writer, ("\n".join(cmds)).encode("ascii"))


def format_page_number(
    num: int,
    total: int,
    fmt: str = "{n}",
    arabic_digits: bool = False,
) -> str:
    text = (fmt or "{n}").replace("{n}", str(num)).replace("{total}", str(total))
    if arabic_digits:
        text = to_arabic_digits(text)
    return text


def draw_page_number(
    page,
    writer: PdfWriter,
    cx: float,
    y: float,
    text: str,
    font_size: float = 9.0,
    arabic_font_path: Optional[Path] = None,
) -> None:
    """Draw a centered page number cleanly (ASCII Type1 or Unicode TTF overlay)."""
    is_ascii = all(ord(ch) < 128 for ch in text)
    if is_ascii or not (REPORTLAB_OK and arabic_font_path and arabic_font_path.exists()):
        safe = text.encode("ascii", errors="ignore").decode("ascii") or "?"
        safe_pdf = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        _ensure_unique_number_font(page, writer)
        tx = cx - (len(safe) * font_size * 0.28)
        cmd = (
            f"q 0.15 0.15 0.15 rg BT /F_PF_NUM {font_size:.1f} Tf "
            f"1 0 0 1 {tx:.2f} {y:.2f} Tm ({safe_pdf}) Tj ET Q\n"
        ).encode("ascii")
        append_content_stream(page, writer, cmd)
        return

    # Unicode / Arabic-Indic overlay via ReportLab
    key = str(arabic_font_path.resolve())
    if key not in _REGISTERED_NUM_FONTS:
        fname = f"PFNum_{len(_REGISTERED_NUM_FONTS)}"
        pdfmetrics.registerFont(TTFont(fname, key))
        _REGISTERED_NUM_FONTS[key] = fname
    fname = _REGISTERED_NUM_FONTS[key]

    mb = page.mediabox
    w, h = float(mb.width), float(mb.height)
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(w, h))
    c.setFillColorRGB(0.15, 0.15, 0.15)
    c.setFont(fname, font_size)
    c.drawCentredString(cx, y, shape_arabic(text))
    c.save()
    overlay = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
    page.merge_page(overlay)
