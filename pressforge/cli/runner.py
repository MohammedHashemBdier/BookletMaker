"""Full-featured CLI runner for automated booklet imposition, vouchers, and preflight."""

from __future__ import annotations

import argparse
from pathlib import Path

from pressforge import DEFAULT_PAPER, DEFAULT_VOUCHER_COLOR, __version__
from pressforge.core.preflight import analyze_pdf
from pressforge.engines.imposition import export_booklet_file
from pressforge.engines.voucher_engine import (
    SerialField,
    VoucherJobConfig,
    detect_no_anchor,
    generate_vouchers_pdf,
)


def run_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="pressforge",
        description=f"PressForge Studio v{__version__} — PDF Booklet, Cover & Voucher Print CLI",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    # Booklet command
    b = sub.add_parser("booklet", help="Convert PDF(s) into a print-ready booklet")
    b.add_argument("inputs", nargs="+", type=Path, help="Input PDF file(s)")
    b.add_argument("-o", "--out-dir", type=Path, default=None, help="Output directory")
    b.add_argument("--paper", default=DEFAULT_PAPER, help="Paper size (A4, A3, SRA3, Letter, ...)")
    b.add_argument("--mode", default="saddle_stitch", choices=["saddle_stitch", "signatures", "perfect_bound"])
    b.add_argument("--signature", type=int, default=0, help="Signature size (0, 8, 16, 32)")
    b.add_argument("--direction", default="arabic", choices=["arabic", "english"])
    b.add_argument("--duplex", default="short_edge", choices=["short_edge", "long_edge"])
    b.add_argument("--spine", type=float, default=15.0, help="Spine margin in pt")
    b.add_argument("--creep", type=float, default=0.0, help="Creep compensation in mm")
    b.add_argument("--bleed", type=float, default=0.0, help="Bleed in mm")
    b.add_argument("--crop-marks", action="store_true")
    b.add_argument("--reg-marks", action="store_true")
    b.add_argument("--fold-line", action="store_true", default=True)
    b.add_argument("--page-numbers", action="store_true")
    b.add_argument("--skip-pages", default="", help="Excluded page numbers (e.g. 1,2,5-7)")
    b.add_argument("--merge", action="store_true", help="Merge all input PDFs into one booklet")
    b.add_argument("--cover", action="store_true", help="Generate front & back cover")
    b.add_argument("--cover-title", default="")
    b.add_argument("--cover-template", default="classic")
    b.add_argument("--cover-theme", default="navy")

    # Voucher command
    v = sub.add_parser("voucher", help="Generate numbered receipt vouchers (1-up or Cut & Stack)")
    v.add_argument("template", type=Path, help="Template PDF path")
    v.add_argument("-o", "--output", type=Path, required=True, help="Output PDF path")
    v.add_argument("--start", type=int, default=1)
    v.add_argument("--end", type=int, default=100)
    v.add_argument("--digits", type=int, default=6)
    v.add_argument("--prefix", default="")
    v.add_argument("--suffix", default="")
    v.add_argument("--color", default=DEFAULT_VOUCHER_COLOR)
    v.add_argument("--font", default="Monadi")
    v.add_argument("--grid", default="1x1", choices=["1x1", "1x2", "2x1", "1x3", "2x2", "2x3"])
    v.add_argument("--copies", type=int, default=1, help="NCR copies per serial")
    v.add_argument("--spoilage", type=int, default=0, help="Extra spoilage buffer count")

    # Preflight command
    p = sub.add_parser("preflight", help="Inspect a PDF for print readiness & spine width")
    p.add_argument("input", type=Path)

    args = parser.parse_args(argv)
    if args.command == "booklet":
        cfg = {
            "paper_size": args.paper,
            "mode": args.mode,
            "signature_size": args.signature,
            "direction": args.direction,
            "duplex_flip": args.duplex,
            "spine_margin": args.spine,
            "creep": args.creep,
            "bleed_mm": args.bleed,
            "crop_marks": args.crop_marks,
            "reg_marks": args.reg_marks,
            "fold_line": args.fold_line,
            "page_numbers": args.page_numbers,
            "skip_num_pages": args.skip_pages,
            "merge_files": args.merge,
            "blank_after_front_cover": True,
            "cover": {
                "enabled": args.cover,
                "front": True,
                "back": True,
                "title": args.cover_title,
                "template": args.cover_template,
                "theme": args.cover_theme,
            } if args.cover else None,
        }
        results = export_booklet_file(args.inputs, args.out_dir, cfg)
        for out_path, stats in results:
            print(f"[OK] {out_path} ({stats['sheets']} sheets, {stats['output_pages']} pages)")
        return 0

    if args.command == "voucher":
        ax, ay = detect_no_anchor(args.template)
        vcfg = VoucherJobConfig(
            template_path=args.template,
            output_path=args.output,
            start_num=args.start,
            end_num=args.end,
            digits=args.digits,
            prefix=args.prefix,
            suffix=args.suffix,
            copies_per_serial=args.copies,
            spoilage_buffer=args.spoilage,
            font_name=args.font,
            cut_stack_grid=args.grid,
            fields=[SerialField(kind="serial", x=ax, y=ay, color_hex=args.color)],
        )
        stats = generate_vouchers_pdf(vcfg)
        print(f"[OK] {stats['output_path']} ({stats['vouchers']} vouchers on {stats['sheets']} sheets [{stats['layout']}])")
        return 0

    if args.command == "preflight":
        rep = analyze_pdf(args.input)
        print(f"File: {rep.file_path.name} | Pages: {rep.page_count} | Size: {rep.file_size_mb} MB")
        print(f"Booklet Sheets: {rep.sheets_needed} | Spine (80gsm): {rep.spine_thickness_mm} mm | Fonts: {rep.font_count}")
        for iss in rep.issues:
            print(f"  [{iss.severity.upper()}] {iss.message_en}")
        return 0

    parser.print_help()
    return 0
