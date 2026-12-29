"""PressForge Studio — Professional Print, Booklet Imposition & Serial Voucher Suite."""

from __future__ import annotations

__version__ = "3.1.0"
APP_NAME = "PressForge Studio"
APP_TITLE_AR = "برس فورج ستوديو — استوديو الطباعة والكتيّبات"
APP_TITLE_EN = "PressForge Studio — Professional Print & Imposition Suite"

# Standard landscape sheet sizes in PDF points (1 pt = 1/72 inch, 1 mm = 2.83464567 pt)
MM_TO_PT = 72.0 / 25.4
PT_TO_MM = 25.4 / 72.0

# Landscape press-sheet dimensions (width, height) in points
PAPER_SIZES: dict[str, tuple[float, float]] = {
    "A4": (841.89, 595.28),
    "A3": (1190.55, 841.89),
    "SRA3": (1275.59, 907.09),  # 450 x 320 mm — commercial print shop standard
    "A5": (595.28, 419.53),
    "B5": (728.50, 515.91),
    "Letter": (792.00, 612.00),
    "Legal": (1008.00, 612.00),
}
DEFAULT_PAPER = "A4"

# Approximate paper sheet thickness (caliper) in mm by paper stock weight (gsm)
PAPER_CALIPER_MM: dict[str, float] = {
    "70 gsm (ورق خفيف / Light)": 0.090,
    "80 gsm (ورق طباعة قياسي / Standard)": 0.105,
    "90 gsm (ورق ناعم / Smooth)": 0.115,
    "100 gsm (ورق فاخر / Premium)": 0.125,
    "115 gsm (كوشيه لامع / Coated)": 0.100,
    "130 gsm (كوشيه متوسط / Art)": 0.120,
    "150 gsm (كوشيه سميك / Heavy Art)": 0.145,
}

# Brand defaults for Al-Fath receipt vouchers
DEFAULT_VOUCHER_COLOR = "#79252A"
CORPORATE_FONTS = ["Monadi", "AlHadari", "Helvetica (تلقائي)"]
