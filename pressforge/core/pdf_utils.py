"""Shared PDF utilities: Arabic text shaping, font discovery, merging, and PyMuPDF rendering."""

from __future__ import annotations

import datetime
import io
import os
import sys
from pathlib import Path
from typing import Optional

from PIL import Image
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

try:
    import pymupdf
    PYMUPDF_OK = True
except Exception:
    pymupdf = None
    PYMUPDF_OK = False

try:
    import arabic_reshaper
    from bidi.algorithm import get_display as _bidi_get_display
    BIDI_OK = True
except Exception:
    arabic_reshaper = None
    _bidi_get_display = None
    BIDI_OK = False

ARABIC_INDIC_MAP = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def to_arabic_digits(text: str) -> str:
    return text.translate(ARABIC_INDIC_MAP)


def shape_arabic(text: str) -> str:
    """Reshape and apply Unicode BiDi ordering for ReportLab / PDF rendering."""
    if not text:
        return ""
    if not BIDI_OK:
        return text
    has_ar = any("\u0600" <= ch <= "\u06FF" or "\u0750" <= ch <= "\u077F" or "\uFB50" <= ch <= "\uFEFF" for ch in text)
    if not has_ar:
        return text
    try:
        reshaped = arabic_reshaper.reshape(text)
        return _bidi_get_display(reshaped)
    except Exception:
        return text


def apply_placeholders(text: str, stem: str, pages: int) -> str:
    if not text:
        return ""
    today = datetime.date.today().isoformat()
    return (
        str(text)
        .replace("{filename}", stem)
        .replace("{name}", stem)
        .replace("{pages}", str(pages))
        .replace("{date}", today)
    )


def get_font_search_dirs(extra_dirs: Optional[list[Path]] = None) -> list[Path]:
    """Return ordered font directories including D:\\Fonts, bundled assets, and Windows Fonts."""
    dirs: list[Path] = []
    if extra_dirs:
        dirs.extend(extra_dirs)
    # User custom library on D:\Fonts (scanned automatically when present!)
    dirs.append(Path(r"D:\Fonts"))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "assets" / "fonts")
        dirs.append(Path(meipass))
    dirs.append(Path(__file__).resolve().parents[2] / "assets" / "fonts")
    dirs.append(Path(sys.executable).parent)
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    local_fonts = Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts"
    dirs.extend([local_fonts, win_fonts, Path("/usr/share/fonts"), Path("/Library/Fonts")])
    return dirs


def _iter_font_files(root: Path, max_depth: int = 2):
    """Safely yield .ttf/.otf files up to max_depth without crashing on permission errors."""
    if not root.is_dir():
        return
    try:
        for entry in root.iterdir():
            try:
                if entry.is_file() and entry.suffix.lower() in (".ttf", ".otf"):
                    yield entry
                elif entry.is_dir() and max_depth > 0:
                    yield from _iter_font_files(entry, max_depth - 1)
            except OSError:
                continue
    except OSError:
        return


def discover_available_fonts(extra_dirs: Optional[list[Path]] = None, limit: int = 250) -> list[tuple[str, Path]]:
    """Discover TTF/OTF fonts from D:\\Fonts and system directories, prioritizing Arabic/brand fonts."""
    priority_keys = (
        "monadi", "alhadari", "cairo", "amiri", "tajawal", "almarai",
        "noto", "plex", "bahij", "droid", "din", "arial", "tahoma", "segoe",
    )
    found: dict[str, Path] = {}
    for d in get_font_search_dirs(extra_dirs=extra_dirs):
        depth = 3 if str(d).lower().startswith(r"d:\fonts") else 1
        for p in _iter_font_files(d, max_depth=depth):
            key = p.stem.lower()
            if key not in found:
                found[key] = p
                if len(found) >= limit * 2:
                    break

    def _rank(item: tuple[str, Path]) -> tuple[int, str]:
        k = item[0]
        for idx, pk in enumerate(priority_keys):
            if pk in k:
                return (idx, k)
        return (len(priority_keys), k)

    ordered = sorted(found.items(), key=_rank)[:limit]
    return [(p.stem, p) for _k, p in ordered]


def find_font_by_name(font_name: str, extra_dirs: Optional[list[Path]] = None) -> Optional[Path]:
    """Locate a TTF/OTF font file by partial name (e.g. 'Monadi', 'AlHadari', 'Cairo')."""
    if not font_name or "Helvetica" in font_name or "تلقائي" in font_name or "Auto" in font_name:
        return None
    direct = Path(font_name)
    if direct.is_file():
        return direct
    needle = font_name.lower().replace(" ", "")
    for d in get_font_search_dirs(extra_dirs=extra_dirs):
        depth = 3 if str(d).lower().startswith(r"d:\fonts") else 1
        for p in _iter_font_files(d, max_depth=depth):
            if needle in p.stem.lower().replace(" ", ""):
                return p
    return None


def find_default_arabic_font(extra_dirs: Optional[list[Path]] = None) -> Optional[Path]:
    """Find the best available TTF font supporting Arabic glyphs."""
    preferred = [
        "Cairo", "Amiri", "Tajawal", "NotoNaskhArabic", "Monadi", "AlHadari",
        "arial", "tahoma", "segoeui", "calibri", "DejaVuSans",
    ]
    for name in preferred:
        found = find_font_by_name(name, extra_dirs=extra_dirs)
        if found:
            return found
    return None


def ensure_inherited(page, key: str) -> None:
    """Materialize inherited PDF page attributes (/Resources, /MediaBox, /CropBox)."""
    if key in page:
        return
    parent = page.get("/Parent")
    visited: set[int] = set()
    while parent is not None:
        try:
            obj = parent.get_object()
        except Exception:
            break
        oid = id(obj)
        if oid in visited:
            break
        visited.add(oid)
        if key in obj:
            page[NameObject(key)] = obj[key]
            return
        parent = obj.get("/Parent")


def append_content_stream(page, writer: PdfWriter, data: bytes) -> None:
    """Safely append a PDF drawing command stream to a page."""
    stream = DecodedStreamObject()
    stream.set_data(data)
    stream_ref = writer._add_object(stream)
    if "/Contents" not in page:
        page[NameObject("/Contents")] = ArrayObject([stream_ref])
        return
    existing = page["/Contents"]
    if isinstance(existing, ArrayObject):
        existing.append(stream_ref)
    else:
        page[NameObject("/Contents")] = ArrayObject([existing, stream_ref])


def merge_source_page_into_box(
    target_page,
    src_page,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    shift_x: float = 0.0,
) -> None:
    """Place src_page centered and aspect-fit inside [x0, y0, x1, y1] with optional creep shift."""
    ensure_inherited(src_page, "/Resources")
    ensure_inherited(src_page, "/MediaBox")
    ensure_inherited(src_page, "/CropBox")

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
    tx = x0 + (target_w - new_w) / 2.0 + shift_x - float(mb.left) * scale
    ty = y0 + (target_h - new_h) / 2.0 - float(mb.bottom) * scale

    op = Transformation().scale(scale, scale).translate(tx, ty)
    target_page.merge_transformed_page(src_page, op, expand=False)


def auto_rotate_landscape_pages(reader: PdfReader) -> None:
    """Rotate landscape pages 90 degrees so all body pages share portrait orientation."""
    for page in reader.pages:
        try:
            mb = page.mediabox
            rot = int(page.get("/Rotate", 0) or 0) % 360
            w, h = float(mb.width), float(mb.height)
            eff_w, eff_h = (h, w) if rot in (90, 270) else (w, h)
            if eff_w > eff_h:
                page[NameObject("/Rotate")] = NumberObject((rot + 90) % 360)
                if hasattr(page, "transfer_rotation_to_content"):
                    page.transfer_rotation_to_content()
        except Exception:
            continue


def merge_pdfs_to_bytes(
    pdf_paths: list[Path],
    page_ranges: Optional[dict[Path, str]] = None,
    start_each_on_odd: bool = False,
) -> bytes:
    """Merge multiple PDFs into a single in-memory PDF stream."""
    from pressforge.core.page_range import parse_page_range

    writer = PdfWriter()
    page_ranges = page_ranges or {}
    for p in pdf_paths:
        reader = PdfReader(str(p))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                pass
        spec = page_ranges.get(p, "")
        indices = parse_page_range(spec, len(reader.pages))
        if start_each_on_odd and len(writer.pages) % 2 == 1 and indices:
            first_mb = reader.pages[indices[0]].mediabox
            writer.add_blank_page(width=float(first_mb.width), height=float(first_mb.height))
        for idx in indices:
            writer.add_page(reader.pages[idx])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def render_pdf_page_to_pil(
    source: Path | bytes,
    page_index: int = 0,
    dpi: int = 120,
) -> Optional[Image.Image]:
    """Render a PDF page to a Pillow RGB Image using PyMuPDF."""
    if not PYMUPDF_OK:
        return None
    doc = None
    try:
        if isinstance(source, bytes):
            doc = pymupdf.open(stream=source, filetype="pdf")
        else:
            doc = pymupdf.open(str(source))
        if page_index < 0 or page_index >= len(doc):
            return None
        page = doc[page_index]
        zoom = dpi / 72.0
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    except Exception:
        return None
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass


def get_pdf_page_count(source: Path | bytes) -> int:
    if PYMUPDF_OK:
        try:
            doc = pymupdf.open(stream=source, filetype="pdf") if isinstance(source, bytes) else pymupdf.open(str(source))
            n = len(doc)
            doc.close()
            return n
        except Exception:
            pass
    try:
        reader = PdfReader(io.BytesIO(source)) if isinstance(source, bytes) else PdfReader(str(source))
        return len(reader.pages)
    except Exception:
        return 0
