"""Automatic color palette extraction from PDF pages and harmonious theme synthesis."""

from __future__ import annotations

import colorsys
from pathlib import Path
from typing import Optional

from pressforge.core.pdf_utils import render_pdf_page_to_pil


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (30, 58, 95)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def relative_luminance(r: int, g: int, b: int) -> float:
    return 0.299 * r + 0.587 * g + 0.114 * b


def build_theme_from_color(hex_color: str) -> dict[str, str]:
    """Synthesize a harmonious, accessible 5-token cover theme from one seed color."""
    r, g, b = hex_to_rgb(hex_color)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)

    # Rich accent (saturated, readable mid-dark tone)
    acc_r, acc_g, acc_b = colorsys.hls_to_rgb(h, max(0.24, min(0.42, l)), max(0.35, min(0.85, s)))
    accent = rgb_to_hex(int(acc_r * 255), int(acc_g * 255), int(acc_b * 255))

    # Very light tinted paper background
    bg_r, bg_g, bg_b = colorsys.hls_to_rgb(h, 0.96, min(0.35, s * 0.5))
    light_bg = rgb_to_hex(int(bg_r * 255), int(bg_g * 255), int(bg_b * 255))

    # Deep dark shade for high-contrast titles
    dk_r, dk_g, dk_b = colorsys.hls_to_rgb(h, 0.18, min(0.60, max(0.25, s)))
    dark_text = rgb_to_hex(int(dk_r * 255), int(dk_g * 255), int(dk_b * 255))

    # Muted secondary tone
    mt_r, mt_g, mt_b = colorsys.hls_to_rgb(h, 0.45, min(0.30, s * 0.6))
    muted = rgb_to_hex(int(mt_r * 255), int(mt_g * 255), int(mt_b * 255))

    # Direct full-color mode contrast text
    lum = relative_luminance(r, g, b)
    on_seed = "#ffffff" if lum < 145 else "#111827"

    return {
        "seed": rgb_to_hex(r, g, b),
        "bg": light_bg,
        "accent": accent,
        "text": dark_text,
        "muted": muted,
        "on_seed": on_seed,
    }


def extract_palette_from_pdf(
    pdf_source: Path | bytes,
    page_index: int = 0,
    num_colors: int = 5,
) -> list[str]:
    """Render a PDF page and extract its top distinct non-white/non-black brand colors."""
    img = render_pdf_page_to_pil(pdf_source, page_index=page_index, dpi=72)
    if img is None:
        return ["#1e3a5f", "#79252A", "#0f766e", "#8a6d1f", "#334155"]

    small = img.resize((160, 160)).convert("RGB")
    quantized = small.quantize(colors=16, method=2)
    palette_raw = quantized.getpalette() or []
    counts = quantized.getcolors() or []
    counts.sort(key=lambda item: item[0], reverse=True)

    colors: list[tuple[int, int, int]] = []
    for _cnt, idx in counts:
        base = idx * 3
        if base + 2 >= len(palette_raw):
            continue
        r, g, b = palette_raw[base], palette_raw[base + 1], palette_raw[base + 2]
        lum = relative_luminance(r, g, b)
        # Skip near-pure white paper and near-pure black body text first
        if lum > 240 or lum < 18:
            continue
        # Ensure perceptual separation from already-chosen colors
        if any(abs(r - cr) + abs(g - cg) + abs(b - cb) < 55 for cr, cg, cb in colors):
            continue
        colors.append((r, g, b))
        if len(colors) >= num_colors:
            break

    if not colors:
        return ["#1e3a5f", "#79252A", "#0f766e", "#8a6d1f", "#334155"]

    return [rgb_to_hex(r, g, b) for r, g, b in colors]


def extract_theme_from_pdf(pdf_source: Path | bytes, page_index: int = 0) -> Optional[dict[str, str]]:
    """Extract the dominant brand color from a PDF and return a full cover theme."""
    pal = extract_palette_from_pdf(pdf_source, page_index=page_index, num_colors=5)
    if not pal:
        return None
    theme = build_theme_from_color(pal[0])
    theme["palette"] = ",".join(pal)
    return theme
