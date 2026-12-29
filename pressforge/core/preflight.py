"""Pre-Press Preflight analyzer and book spine / paper-sheet calculator."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pressforge import PAPER_CALIPER_MM, PT_TO_MM
from pressforge.core.pdf_utils import PYMUPDF_OK

if PYMUPDF_OK:
    import pymupdf


@dataclass
class PreflightIssue:
    severity: str  # "info" | "warning" | "error"
    code: str
    message_ar: str
    message_en: str


@dataclass
class PreflightReport:
    file_path: Path
    page_count: int
    file_size_mb: float
    is_encrypted: bool
    page_sizes_mm: list[tuple[float, float]] = field(default_factory=list)
    low_dpi_images: int = 0
    total_images: int = 0
    font_count: int = 0
    sheets_needed: int = 0
    blank_pages_added: int = 0
    spine_thickness_mm: float = 0.0
    issues: list[PreflightIssue] = field(default_factory=list)


def calculate_spine_mm(
    total_pages: int,
    paper_gsm_key: str = "80 gsm (ورق طباعة قياسي / Standard)",
    cover_thickness_mm: float = 0.5,
) -> float:
    """Compute realistic perfect-bound / saddle-stitch spine thickness in mm."""
    caliper = PAPER_CALIPER_MM.get(paper_gsm_key, 0.105)
    leaves = max(1, (total_pages + 1) // 2)
    return round(leaves * caliper + cover_thickness_mm, 2)


def analyze_pdf(
    pdf_path: Path,
    paper_gsm_key: str = "80 gsm (ورق طباعة قياسي / Standard)",
    has_cover: bool = False,
    blank_after_front: bool = True,
) -> PreflightReport:
    """Run comprehensive pre-press diagnostics on a PDF file."""
    size_mb = round(pdf_path.stat().st_size / (1024 * 1024), 2) if pdf_path.exists() else 0.0
    issues: list[PreflightIssue] = []

    if not PYMUPDF_OK:
        from pypdf import PdfReader
        r = PdfReader(str(pdf_path))
        n = len(r.pages)
        effective = n + (3 if (has_cover and blank_after_front) else (2 if has_cover else 0))
        padded = effective + ((4 - effective % 4) % 4)
        return PreflightReport(
            file_path=pdf_path,
            page_count=n,
            file_size_mb=size_mb,
            is_encrypted=r.is_encrypted,
            sheets_needed=padded // 4,
            blank_pages_added=padded - effective,
            spine_thickness_mm=calculate_spine_mm(padded, paper_gsm_key),
            issues=issues,
        )

    doc = pymupdf.open(str(pdf_path))
    try:
        is_enc = bool(doc.is_encrypted)
        if is_enc:
            try:
                doc.authenticate("")
            except Exception:
                pass
        n = len(doc)
        unique_sizes: set[tuple[float, float]] = set()
        orientations: set[str] = set()
        fonts_seen: set[str] = set()
        total_imgs = 0
        low_dpi_imgs = 0

        for page in doc:
            rect = page.rect
            w_mm = round(rect.width * PT_TO_MM, 1)
            h_mm = round(rect.height * PT_TO_MM, 1)
            unique_sizes.add((w_mm, h_mm))
            orientations.add("landscape" if w_mm > h_mm else "portrait")
            for f in page.get_fonts(full=False):
                if len(f) > 3 and f[3]:
                    fonts_seen.add(str(f[3]))
            for info in page.get_image_info(xrefs=False):
                total_imgs += 1
                bbox = info.get("bbox")
                px_w = info.get("width", 0)
                px_h = info.get("height", 0)
                if bbox and px_w > 0 and px_h > 0:
                    disp_w_in = max(0.01, (bbox[2] - bbox[0]) / 72.0)
                    disp_h_in = max(0.01, (bbox[3] - bbox[1]) / 72.0)
                    dpi = min(px_w / disp_w_in, px_h / disp_h_in)
                    if dpi < 150.0:
                        low_dpi_imgs += 1

        effective = n + (3 if (has_cover and blank_after_front) else (2 if has_cover else 0))
        padded = effective + ((4 - effective % 4) % 4)
        blanks = padded - effective
        sheets = padded // 4
        spine_mm = calculate_spine_mm(padded, paper_gsm_key)

        if len(unique_sizes) > 1:
            issues.append(PreflightIssue(
                severity="warning",
                code="MIXED_SIZES",
                message_ar=f"توجد {len(unique_sizes)} مقاسات صفحات مختلفة — سيتم مواءمتها تلقائياً داخل تخطيط الكتيّب.",
                message_en=f"Detected {len(unique_sizes)} different page sizes — pages will be auto-scaled to fit.",
            ))
        if len(orientations) > 1:
            issues.append(PreflightIssue(
                severity="warning",
                code="MIXED_ORIENTATION",
                message_ar="الملف يحتوي صفحات عمودية وأفقية معاً — يُنصح بتفعيل خيار (تدوير تلقائي).",
                message_en="Mixed portrait & landscape pages detected — enable Auto-Rotate for consistency.",
            ))
        if low_dpi_imgs > 0:
            issues.append(PreflightIssue(
                severity="warning",
                code="LOW_DPI",
                message_ar=f"تم اكتشاف {low_dpi_imgs} صورة بدقة أقل من 150 DPI (قد تبدو باهتة عند الطباعة).",
                message_en=f"Found {low_dpi_imgs} image(s) below 150 DPI (may look soft when printed).",
            ))
        if sheets > 16:
            issues.append(PreflightIssue(
                severity="info",
                code="THICK_SADDLE",
                message_ar=f"الكتيّب يتطلب {sheets} ورقة (سميك للتدبيس العادي) — يُنصح بتفعيل الملازم (16 صفحة) وتعويض الزحف (Creep).",
                message_en=f"Booklet requires {sheets} sheets (thick for single saddle-stitch) — consider 16-page Signatures + Creep.",
            ))
        if blanks > 0:
            issues.append(PreflightIssue(
                severity="info",
                code="BLANK_PADDING",
                message_ar=f"سيتم إضافة {blanks} صفحة بيضاء تلقائياً لإكمال مضاعفات 4.",
                message_en=f"{blanks} blank padding page(s) will be added automatically to complete a multiple of 4.",
            ))
        if not issues:
            issues.append(PreflightIssue(
                severity="info",
                code="ALL_GOOD",
                message_ar="الملف سليم وجاهز تماماً للطباعة بدون أي تحذيرات.",
                message_en="File passed all preflight checks and is ready to print.",
            ))

        return PreflightReport(
            file_path=pdf_path,
            page_count=n,
            file_size_mb=size_mb,
            is_encrypted=is_enc,
            page_sizes_mm=sorted(unique_sizes),
            low_dpi_images=low_dpi_imgs,
            total_images=total_imgs,
            font_count=len(fonts_seen),
            sheets_needed=sheets,
            blank_pages_added=blanks,
            spine_thickness_mm=spine_mm,
            issues=issues,
        )
    finally:
        doc.close()
