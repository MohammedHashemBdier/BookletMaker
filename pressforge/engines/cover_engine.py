"""Smart Cover Studio Engine: 6 designer templates + Full-Wrap (Front+Spine+Back) covers."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

from pressforge import MM_TO_PT
from pressforge.core.palette import build_theme_from_color, hex_to_rgb
from pressforge.core.pdf_utils import find_default_arabic_font, font_supports_shaped_arabic, shape_arabic

try:
    from reportlab.lib.colors import Color, HexColor
    from reportlab.lib.pagesizes import A4 as RL_A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas as rl_canvas
    REPORTLAB_OK = True
except Exception:
    REPORTLAB_OK = False

try:
    import segno
    SEGNO_OK = True
except Exception:
    SEGNO_OK = False


COVER_THEMES: dict[str, dict[str, str]] = {
    "navy": {"label_ar": "أزرق ملكي", "label_en": "Royal Navy", "bg": "#f7f9fc", "accent": "#1e3a5f", "text": "#162d4c", "muted": "#5b6b82"},
    "burgundy": {"label_ar": "عنابي الفتح", "label_en": "Al-Fath Burgundy", "bg": "#fdf7f7", "accent": "#79252A", "text": "#58171c", "muted": "#8a6669"},
    "emerald": {"label_ar": "أخضر زمردي", "label_en": "Emerald", "bg": "#f4faf7", "accent": "#0f766e", "text": "#115e59", "muted": "#5c7a76"},
    "gold": {"label_ar": "ذهبي تراثي", "label_en": "Heritage Gold", "bg": "#fffcf2", "accent": "#8a6d1f", "text": "#5c4a14", "muted": "#8f7e52"},
    "slate": {"label_ar": "رمادي عصري", "label_en": "Modern Slate", "bg": "#f8fafc", "accent": "#334155", "text": "#0f172a", "muted": "#64748b"},
    "midnight": {"label_ar": "ليلي داكن", "label_en": "Midnight Dark", "bg": "#0f172a", "accent": "#38bdf8", "text": "#f8fafc", "muted": "#94a3b8"},
}

COVER_TEMPLATES: list[tuple[str, str, str]] = [
    ("classic", "كلاسيكي (إطار مزدوج أنيق)", "Classic (Double Frame)"),
    ("minimal", "بسيط (تايبوغرافي نظيف)", "Minimal (Clean Typographic)"),
    ("modern", "عصري (كتلة لونية جريئة)", "Modern (Bold Color Block)"),
    ("academic", "أكاديمي / جامعي", "Academic / University"),
    ("corporate", "تجاري / تقارير شركات", "Corporate / Annual Report"),
    ("editorial", "مجلة (غلاف كامل ببطاقة)", "Editorial / Full-Bleed Card"),
    ("islamic_geometric", "تراثي هندسي (زوايا معمارية)", "Heritage Geometric"),
    ("diagonal_split", "قطري عصري (انقسام ثنائي اللون)", "Diagonal Split"),
    ("swiss_grid", "سويسري شبكي (تصميم جرافيكي)", "Swiss Grid"),
    ("luxury_gold", "فاخر داكن وذهبي (VIP)", "Luxury Dark & Gold"),
    ("tech_blueprint", "تقني / هندسي (Blueprint)", "Tech Blueprint"),
    ("notebook_band", "دفتر / مذكرة (شريط وسطي)", "Notebook Band"),
]

_FONT_CACHE: dict[str, str] = {}


def _register_font(fp: Path) -> str:
    key = str(fp.resolve())
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    name = f"PFCoverFont_{len(_FONT_CACHE)}"
    pdfmetrics.registerFont(TTFont(name, key))
    _FONT_CACHE[key] = name
    return name


def _wrap_text(c, text: str, font_name: str, font_size: float, max_width: float) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    for raw_para in str(text).splitlines():
        words = raw_para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            test = f"{cur} {word}"
            if c.stringWidth(shape_arabic(test), font_name, font_size) <= max_width:
                cur = test
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def _draw_bg_image_with_overlay(
    c,
    x0: float,
    y0: float,
    w: float,
    h: float,
    bg_image_path: str,
    bg_hex: str,
    opacity: float,
) -> None:
    if not bg_image_path or not Path(bg_image_path).is_file():
        return
    try:
        c.saveState()
        c.drawImage(
            ImageReader(bg_image_path),
            x0, y0, width=w, height=h,
            preserveAspectRatio=False, mask="auto",
        )
        # Soft overlay tint so text always maintains crisp readability
        overlay_alpha = max(0.0, min(0.95, 1.0 - float(opacity)))
        if overlay_alpha > 0.01:
            r, g, b = hex_to_rgb(bg_hex)
            c.setFillColor(Color(r / 255.0, g / 255.0, b / 255.0, alpha=overlay_alpha))
            c.rect(x0, y0, w, h, fill=1, stroke=0)
        c.restoreState()
    except Exception:
        pass


def _draw_logo_in_box(c, x0: float, y0: float, w: float, h: float, logo_path: str, logo_pos: str) -> None:
    if not logo_path or not Path(logo_path).is_file():
        return
    try:
        ir = ImageReader(logo_path)
        iw, ih = ir.getSize()
        if iw <= 0 or ih <= 0:
            return
        max_w, max_h = w * 0.28, h * 0.14
        scale = min(max_w / iw, max_h / ih)
        dw, dh = iw * scale, ih * scale
        pad_x, pad_y = 44.0, 48.0
        pos_map = {
            "top-center": (x0 + (w - dw) / 2.0, y0 + h - pad_y - dh),
            "top-left": (x0 + pad_x, y0 + h - pad_y - dh),
            "top-right": (x0 + w - pad_x - dw, y0 + h - pad_y - dh),
            "center": (x0 + (w - dw) / 2.0, y0 + (h - dh) / 2.0 + h * 0.14),
            "bottom-center": (x0 + (w - dw) / 2.0, y0 + pad_y + 16.0),
        }
        lx, ly = pos_map.get(logo_pos, pos_map["top-center"])
        c.drawImage(ir, lx, ly, width=dw, height=dh, mask="auto")
    except Exception:
        pass


def _draw_qr_in_box(c, x0: float, y0: float, w: float, qr_data: str, accent_hex: str) -> None:
    if not qr_data or not SEGNO_OK:
        return
    try:
        qr = segno.make(qr_data, error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="png", scale=6, border=1, dark=accent_hex, light="#ffffff")
        buf.seek(0)
        size = 76.0
        qx = x0 + (w - size) / 2.0
        qy = y0 + 82.0
        c.drawImage(ImageReader(buf), qx, qy, width=size, height=size)
    except Exception:
        pass


def _draw_cover_panel(
    c,
    x0: float,
    y0: float,
    w: float,
    h: float,
    theme: dict[str, str],
    font_name: str,
    is_front: bool,
    cfg: dict,
) -> None:
    """Render either the Front or Back cover inside box [x0, y0, w, h]."""
    template = cfg.get("template", "classic")
    bg_hex = theme["bg"]
    accent_hex = theme["accent"]
    text_hex = theme["text"]
    muted_hex = theme["muted"]

    bg_col = HexColor(bg_hex)
    accent_col = HexColor(accent_hex)
    text_col = HexColor(text_hex)
    muted_col = HexColor(muted_hex)

    title = cfg.get("title", "")
    subtitle = cfg.get("subtitle", "")
    author = cfg.get("author", "")
    back_text = cfg.get("back_text", "")
    edition = cfg.get("edition", "")
    date_str = cfg.get("date", "")
    isbn = cfg.get("isbn", "")
    title_size = float(cfg.get("title_size") or 28)
    subtitle_size = float(cfg.get("subtitle_size") or 15)
    author_size = float(cfg.get("author_size") or 14)
    show_border = bool(cfg.get("show_border", True))

    c.saveState()
    # Clip cleanly to panel bounds (essential for Full-Wrap Cover!)
    p = c.beginPath()
    p.rect(x0, y0, w, h)
    c.clipPath(p, stroke=0, fill=0)

    # 1. Base background fill
    c.setFillColor(bg_col)
    c.rect(x0, y0, w, h, fill=1, stroke=0)

    # 2. Optional background image + readability overlay
    _draw_bg_image_with_overlay(
        c, x0, y0, w, h,
        cfg.get("bg_image_path", ""),
        bg_hex,
        float(cfg.get("bg_opacity", 0.30)),
    )

    # 3. Template-specific decorative architecture
    cx = x0 + w / 2.0
    if template == "modern":
        # Bold top header block
        block_h = h * (0.38 if is_front else 0.16)
        c.setFillColor(accent_col)
        c.rect(x0, y0 + h - block_h, w, block_h, fill=1, stroke=0)
        c.setFillColor(HexColor("#ffffff"))
        c.rect(x0 + 48, y0 + h - block_h - 6, w - 96, 3, fill=1, stroke=0)
    elif template == "academic":
        # Classic top & bottom institutional bands + inner rule
        c.setFillColor(accent_col)
        c.rect(x0, y0 + h - 38, w, 38, fill=1, stroke=0)
        c.rect(x0, y0, w, 24, fill=1, stroke=0)
        c.setStrokeColor(accent_col)
        c.setLineWidth(1.2)
        c.line(x0 + 50, y0 + h - 54, x0 + w - 50, y0 + h - 54)
        c.line(x0 + 50, y0 + 42, x0 + w - 50, y0 + 42)
    elif template == "corporate":
        # Clean vertical accent stripe on the right edge (RTL-friendly)
        stripe_w = 28.0
        c.setFillColor(accent_col)
        c.rect(x0 + w - stripe_w, y0, stripe_w, h, fill=1, stroke=0)
        c.setFillColor(muted_col)
        c.rect(x0 + w - stripe_w - 6, y0 + 60, 2.5, h - 120, fill=1, stroke=0)
    elif template == "editorial":
        # Full rich accent background with floating white card
        c.setFillColor(accent_col)
        c.rect(x0, y0, w, h, fill=1, stroke=0)
        _draw_bg_image_with_overlay(
            c, x0, y0, w, h,
            cfg.get("bg_image_path", ""),
            accent_hex,
            float(cfg.get("bg_opacity", 0.35)),
        )
        c.setFillColor(Color(1, 1, 1, alpha=0.92))
        c.roundRect(x0 + 42, y0 + h * 0.24, w - 84, h * 0.44, 10, fill=1, stroke=0)
    elif template == "classic":
        # Double ornamental frame
        c.setStrokeColor(accent_col)
        c.setLineWidth(2.0)
        c.rect(x0 + 28, y0 + 28, w - 56, h - 56, fill=0, stroke=1)
        c.setLineWidth(0.6)
        c.rect(x0 + 35, y0 + 35, w - 70, h - 70, fill=0, stroke=1)
    elif template == "islamic_geometric":
        # Architectural heritage frame with geometric corner rosettes
        c.setStrokeColor(accent_col)
        c.setLineWidth(2.2)
        c.rect(x0 + 24, y0 + 24, w - 48, h - 48, fill=0, stroke=1)
        c.setLineWidth(0.8)
        c.rect(x0 + 34, y0 + 34, w - 68, h - 68, fill=0, stroke=1)
        for rx, ry in [(x0 + 34, y0 + 34), (x0 + w - 34, y0 + 34), (x0 + 34, y0 + h - 34), (x0 + w - 34, y0 + h - 34)]:
            c.setFillColor(accent_col)
            p_dia = c.beginPath()
            r_d = 14.0
            p_dia.moveTo(rx, ry + r_d)
            p_dia.lineTo(rx + r_d, ry)
            p_dia.lineTo(rx, ry - r_d)
            p_dia.lineTo(rx - r_d, ry)
            p_dia.close()
            c.drawPath(p_dia, fill=1, stroke=0)
    elif template == "diagonal_split":
        # Bold diagonal two-tone geometric split
        c.setFillColor(accent_col)
        p_tr = c.beginPath()
        p_tr.moveTo(x0, y0 + h)
        p_tr.lineTo(x0 + w, y0 + h)
        p_tr.lineTo(x0 + w, y0 + h * 0.48)
        p_tr.lineTo(x0, y0 + h * 0.64)
        p_tr.close()
        c.drawPath(p_tr, fill=1, stroke=0)
    elif template == "swiss_grid":
        # Swiss modernist left/right accent bar + clean horizontal grid rules
        c.setFillColor(accent_col)
        c.rect(x0, y0, 44, h, fill=1, stroke=0)
        c.setStrokeColor(muted_col)
        c.setLineWidth(0.5)
        for frac in (0.20, 0.45, 0.78):
            c.line(x0 + 56, y0 + h * frac, x0 + w - 28, y0 + h * frac)
    elif template == "luxury_gold":
        # Rich deep obsidian background with fine gold double-frame & crest
        c.setFillColor(HexColor("#0f172a"))
        c.rect(x0, y0, w, h, fill=1, stroke=0)
        gold = HexColor("#d4af37")
        c.setStrokeColor(gold)
        c.setLineWidth(2.0)
        c.rect(x0 + 26, y0 + 26, w - 52, h - 52, fill=0, stroke=1)
        c.setLineWidth(0.7)
        c.rect(x0 + 34, y0 + 34, w - 68, h - 68, fill=0, stroke=1)
        c.setFillColor(gold)
        c.rect(cx - 60, y0 + h - 58, 120, 3, fill=1, stroke=0)
    elif template == "tech_blueprint":
        # Technical blueprint grid + corner brackets
        c.setFillColor(HexColor("#0c1e35"))
        c.rect(x0, y0, w, h, fill=1, stroke=0)
        c.setStrokeColor(Color(0.22, 0.74, 0.97, alpha=0.18))
        c.setLineWidth(0.5)
        step = 28.0
        gx = x0
        while gx <= x0 + w:
            c.line(gx, y0, gx, y0 + h)
            gx += step
        gy = y0
        while gy <= y0 + h:
            c.line(x0, gy, x0 + w, gy)
            gy += step
        c.setStrokeColor(HexColor("#38bdf8"))
        c.setLineWidth(2.2)
        bl = 28.0
        for bx, by, dx, dy in [
            (x0 + 28, y0 + 28, bl, bl),
            (x0 + w - 28, y0 + 28, -bl, bl),
            (x0 + 28, y0 + h - 28, bl, -bl),
            (x0 + w - 28, y0 + h - 28, -bl, -bl),
        ]:
            c.line(bx, by, bx + dx, by)
            c.line(bx, by, bx, by + dy)
    elif template == "notebook_band":
        # Clean notebook aesthetic with central colored band
        c.setFillColor(accent_col)
        c.rect(x0, y0 + h * 0.44, w, h * 0.28, fill=1, stroke=0)
        c.setStrokeColor(HexColor("#ffffff"))
        c.setLineWidth(1.0)
        c.line(x0 + 36, y0 + h * 0.44 + 8, x0 + w - 36, y0 + h * 0.44 + 8)
        c.line(x0 + 36, y0 + h * 0.72 - 8, x0 + w - 36, y0 + h * 0.72 - 8)
    # "minimal": clean open canvas with refined accent bar below title

    # 4. Typography
    dark_canvas = template in ("luxury_gold", "tech_blueprint")
    if is_front:
        max_tw = w - 120.0
        if template in ("modern", "diagonal_split"):
            title_y = y0 + h * 0.78
            c.setFillColor(HexColor("#ffffff"))
        elif template == "notebook_band":
            title_y = y0 + h * 0.61
            c.setFillColor(HexColor("#ffffff"))
        elif template == "luxury_gold":
            title_y = y0 + h * 0.63
            c.setFillColor(HexColor("#f8e7b0"))
        elif template == "tech_blueprint":
            title_y = y0 + h * 0.63
            c.setFillColor(HexColor("#f8fafc"))
        elif template == "editorial":
            title_y = y0 + h * 0.56
            c.setFillColor(HexColor("#111827"))
        else:
            title_y = y0 + h * 0.62
            c.setFillColor(text_col)

        c.setFont(font_name, title_size)
        t_lines = _wrap_text(c, title, font_name, title_size, max_tw)
        for line in t_lines[:4]:
            c.drawCentredString(cx, title_y, shape_arabic(line))
            title_y -= title_size * 1.38

        # Subtle accent divider
        div_y = title_y + 4
        c.setStrokeColor(HexColor("#d4af37") if template == "luxury_gold" else (HexColor("#ffffff") if template in ("modern", "diagonal_split", "notebook_band") else (HexColor("#38bdf8") if template == "tech_blueprint" else accent_col)))
        c.setLineWidth(2.0)
        c.line(cx - 56, div_y, cx + 56, div_y)

        # Subtitle
        if subtitle:
            sub_y = (y0 + h * 0.42) if template in ("modern", "diagonal_split") else (y0 + h * 0.36 if template == "notebook_band" else (div_y - 32))
            c.setFillColor(HexColor("#cbd5e1") if dark_canvas else (muted_col if template != "editorial" else HexColor("#334155")))
            c.setFont(font_name, subtitle_size)
            for line in _wrap_text(c, subtitle, font_name, subtitle_size, max_tw)[:3]:
                c.drawCentredString(cx, sub_y, shape_arabic(line))
                sub_y -= subtitle_size * 1.45

        # Author
        if author:
            c.setFillColor(HexColor("#f1f5f9") if dark_canvas else (text_col if template != "editorial" else HexColor("#0f172a")))
            c.setFont(font_name, author_size)
            auth_y = y0 + (h * 0.30 if template == "editorial" else 118.0)
            c.drawCentredString(cx, auth_y, shape_arabic(author))

        # Edition / Date footer
        meta_parts = [p_str for p_str in (edition, date_str) if p_str]
        if meta_parts:
            c.setFillColor(HexColor("#cbd5e1") if (dark_canvas or template == "editorial") else muted_col)
            c.setFont(font_name, 10.5)
            c.drawCentredString(cx, y0 + 58.0, shape_arabic("  •  ".join(meta_parts)))

        _draw_logo_in_box(c, x0, y0, w, h, cfg.get("logo_path", ""), cfg.get("logo_pos", "top-center"))
    else:
        # Back cover
        max_bw = w - 120.0
        body_y = y0 + h * 0.66
        c.setFillColor(HexColor("#f1f5f9") if dark_canvas else (text_col if template != "editorial" else HexColor("#1e293b")))
        if back_text:
            c.setFont(font_name, 13.0)
            for line in _wrap_text(c, back_text, font_name, 13.0, max_bw)[:12]:
                c.drawCentredString(cx, body_y, shape_arabic(line))
                body_y -= 21.0
        elif title:
            c.setFont(font_name, 16.0)
            c.drawCentredString(cx, y0 + h * 0.54, shape_arabic(title))

        _draw_qr_in_box(c, x0, y0, w, cfg.get("qr", ""), "#0f172a" if dark_canvas else accent_hex)

        footer_parts = [p_str for p_str in (isbn, author, date_str) if p_str]
        if footer_parts:
            c.setFillColor(HexColor("#cbd5e1") if (dark_canvas or template == "editorial") else muted_col)
            c.setFont(font_name, 9.5)
            c.drawCentredString(cx, y0 + 52.0, shape_arabic("  |  ".join(footer_parts)))

    if show_border and template not in ("classic", "editorial", "islamic_geometric", "luxury_gold", "tech_blueprint"):
        c.setStrokeColor(accent_col)
        c.setLineWidth(1.6)
        c.rect(x0 + 22, y0 + 22, w - 44, h - 44, fill=0, stroke=1)

    c.restoreState()


def _resolve_cover_theme(cfg: dict) -> dict[str, str]:
    base_key = cfg.get("theme", "navy")
    theme = dict(COVER_THEMES.get(base_key, COVER_THEMES["navy"]))
    if cfg.get("bg_color"):
        theme["bg"] = cfg["bg_color"]
    if cfg.get("text_color"):
        theme["text"] = cfg["text_color"]
        theme["muted"] = cfg["text_color"]
    if cfg.get("accent_color"):
        theme["accent"] = cfg["accent_color"]
    elif cfg.get("bg_color") and not cfg.get("accent_color"):
        synth = build_theme_from_color(cfg["bg_color"])
        theme["accent"] = synth["accent"]
    return theme


def _resolve_font(font_path: str, needs_arabic: bool = True) -> str:
    fp: Optional[Path] = None
    if font_path and Path(font_path).is_file():
        cand = Path(font_path)
        if not needs_arabic or font_supports_shaped_arabic(cand):
            fp = cand
    if fp is None:
        fp = find_default_arabic_font()
    if fp is None or not fp.exists():
        raise ValueError("لم يتم العثور على خط TTF مناسب للغلاف.")
    return _register_font(fp)


def _cfg_has_arabic(cfg: dict) -> bool:
    blob = " ".join(str(cfg.get(k, "")) for k in ("title", "subtitle", "author", "back_text", "edition", "date"))
    return any("\u0600" <= ch <= "\u06FF" for ch in blob)


def generate_cover_pdf(cfg: dict, page_size: tuple[float, float] = RL_A4) -> bytes:
    """Generate a 2-page PDF (page 0 = front cover, page 1 = back cover)."""
    if not REPORTLAB_OK:
        raise ValueError("مكتبة reportlab غير مثبتة.")
    font_name = _resolve_font(cfg.get("font_path", ""), needs_arabic=_cfg_has_arabic(cfg))
    theme = _resolve_cover_theme(cfg)
    w, h = page_size

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(w, h))
    _draw_cover_panel(c, 0, 0, w, h, theme, font_name, True, cfg)
    c.showPage()
    _draw_cover_panel(c, 0, 0, w, h, theme, font_name, False, cfg)
    c.showPage()
    c.save()
    return buf.getvalue()


def generate_full_wrap_cover_pdf(
    cfg: dict,
    trim_w_pt: float,
    trim_h_pt: float,
    spine_mm: float,
    bleed_mm: float = 3.0,
    is_arabic: bool = True,
) -> bytes:
    """Generate a single print-ready full-wrap cover sheet (Front + Spine + Back + Bleed + Marks).

    For Arabic (RTL) books: Front Cover is on the LEFT, Spine in the CENTER, Back Cover on the RIGHT.
    For English (LTR) books: Back Cover is on the LEFT, Spine in the CENTER, Front Cover on the RIGHT.
    """
    if not REPORTLAB_OK:
        raise ValueError("مكتبة reportlab غير مثبتة.")
    font_name = _resolve_font(cfg.get("font_path", ""), needs_arabic=_cfg_has_arabic(cfg))
    theme = _resolve_cover_theme(cfg)

    spine_pt = max(6.0, float(spine_mm) * MM_TO_PT)
    bleed_pt = max(0.0, float(bleed_mm) * MM_TO_PT)
    mark_pad = 18.0

    total_trim_w = trim_w_pt * 2.0 + spine_pt
    sheet_w = total_trim_w + 2.0 * (bleed_pt + mark_pad)
    sheet_h = trim_h_pt + 2.0 * (bleed_pt + mark_pad)

    ox = mark_pad + bleed_pt
    oy = mark_pad + bleed_pt

    left_is_front = is_arabic
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(sheet_w, sheet_h))

    # Full bleed background
    c.setFillColor(HexColor(theme["bg"]))
    c.rect(mark_pad, mark_pad, total_trim_w + 2 * bleed_pt, trim_h_pt + 2 * bleed_pt, fill=1, stroke=0)

    # Left panel
    _draw_cover_panel(c, ox, oy, trim_w_pt, trim_h_pt, theme, font_name, left_is_front, cfg)
    # Right panel
    _draw_cover_panel(c, ox + trim_w_pt + spine_pt, oy, trim_w_pt, trim_h_pt, theme, font_name, not left_is_front, cfg)

    # Spine panel
    sx = ox + trim_w_pt
    c.saveState()
    c.setFillColor(HexColor(theme["accent"]))
    c.rect(sx, mark_pad, spine_pt, trim_h_pt + 2 * bleed_pt, fill=1, stroke=0)
    spine_title = cfg.get("title", "")
    if spine_title and spine_pt >= 12.0:
        c.translate(sx + spine_pt / 2.0, oy + trim_h_pt / 2.0)
        c.rotate(90 if is_arabic else -90)
        s_font = max(7.0, min(13.0, spine_pt * 0.58))
        c.setFillColor(HexColor("#ffffff"))
        c.setFont(font_name, s_font)
        c.drawCentredString(0, -s_font * 0.35, shape_arabic(spine_title))
    c.restoreState()

    # Outer crop marks + spine fold ticks
    c.saveState()
    c.setStrokeColor(HexColor("#000000"))
    c.setLineWidth(0.5)
    for gx in (ox, sx, sx + spine_pt, ox + total_trim_w):
        c.line(gx, 4, gx, mark_pad - 3)
        c.line(gx, sheet_h - mark_pad + 3, gx, sheet_h - 4)
    for gy in (oy, oy + trim_h_pt):
        c.line(4, gy, mark_pad - 3, gy)
        c.line(sheet_w - mark_pad + 3, gy, sheet_w - 4, gy)
    c.restoreState()

    c.showPage()
    c.save()
    return buf.getvalue()
