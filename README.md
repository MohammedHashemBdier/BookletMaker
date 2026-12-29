<div align="center">

# 🖨️ PressForge Studio — برس فورج ستوديو

**Professional Open-Source Print Imposition, Smart Cover Designer & Commercial VDP Serial Voucher Studio**
**استوديو مفتوح المصدر لفرض الكتيّبات والكتب، تصميم الأغلفة الذكية، وترقيم السندات والفواتير بتقنية Cut & Stack**

[![Release](https://img.shields.io/github/v/release/MohammedHashemBdier/BookletMaker?style=for-the-badge&color=2563eb)](https://github.com/MohammedHashemBdier/BookletMaker/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/MohammedHashemBdier/BookletMaker/ci.yml?style=for-the-badge&label=Tests)](https://github.com/MohammedHashemBdier/BookletMaker/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-16a34a?style=for-the-badge)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![PySide6 Qt6](https://img.shields.io/badge/UI-PySide6%20Qt6-41cd52?style=for-the-badge&logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)

[**⬇️ Download PressForgeStudio.exe**](https://github.com/MohammedHashemBdier/BookletMaker/releases/latest) · [**🧾 Standalone ReceiptMaker.exe**](https://github.com/MohammedHashemBdier/BookletMaker/releases/latest) · [**🌐 Landing Page**](docs/index.html)

</div>

---

## ✨ Why PressForge Studio? (Competitive Benchmark)

Commercial print shops routinely pay **$200–$800+** for imposition and variable-data tools that still lack Arabic/RTL excellence and integrated cover design. **PressForge Studio** unifies the entire prepress workflow in one free, offline, privacy-first desktop application + CLI:

| Feature | PressForge Studio (**Free / MIT**) | Quite Imposing Plus ($799+Acrobat) | Montax Imposer Pro+VDP ($495) | BookletCreator ($20) | Bookbinder-JS (Free) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Native Arabic RTL + English LTR UI** | ✅ | ❌ | ❌ | ❌ | ❌ |
| **Live Visual Sheet & Cover Preview** | ✅ (Zoom / Pan / Flip) | ⚠️ Basic | ✅ | ❌ | ❌ |
| **Saddle-Stitch, Signatures (8/16/32) & Perfect Bound** | ✅ | ✅ | ✅ | ⚠️ Basic | ⚠️ Saddle only |
| **True Linear Creep, Crop/Reg Marks, Bleed & Duplex 180°** | ✅ | ✅ | ✅ | ❌ | ⚠️ Partial |
| **Smart Cover Studio (6 Templates + Auto PDF Palette + Full-Wrap Spine)** | ✅ | ❌ | ❌ | ❌ | ❌ |
| **Blank Back of Front Cover (Double-Sided Print Safe)** | ✅ | ⚠️ Manual | ⚠️ Manual | ❌ | ❌ |
| **Commercial Cut & Stack N-Up Serial Voucher Generator** | ✅ (1M+ pages) | ⚠️ Add-on | ✅ ($495 tier) | ❌ | ❌ |
| **Interactive WYSIWYG Click-and-Drag Field Placer** | ✅ | ❌ | ✅ | ❌ | ❌ |
| **Pre-Press Preflight (Low-DPI Warning + Spine mm Calculator)** | ✅ | ❌ | ❌ | ❌ | ❌ |
| **100% Offline, Open-Source & CLI Automation** | ✅ | ❌ | ❌ | ❌ | ⚠️ Browser only |

---

## 📸 Screenshots

| Booklet & Imposition Studio | Smart Cover Studio (Live Preview) |
| :---: | :---: |
| ![Booklet Studio](docs/assets/ui_booklet.png) | ![Cover Studio](docs/assets/ui_cover.png) |

| Voucher & Cut-and-Stack WYSIWYG Placer | Pre-Press Preflight & Spine Calculator |
| :---: | :---: |
| ![Voucher Studio](docs/assets/ui_voucher.png) | ![Preflight Studio](docs/assets/ui_preflight.png) |

---

## 🚀 Core Modules

### 1. 📘 Booklet & Book Imposition Studio
- **Imposition Modes**: Saddle-Stitch, Sewn Signatures (`8 / 16 / 32`), and Perfect Bound (Glue).
- **Prepress Accuracy**: True linear saddle-stitch **Creep** compensation (`mm`), **Bleed**, **Crop Marks**, **Registration Targets**, dashed **Fold Line**, and **Duplex Flip** (`Short-Edge` & `Long-Edge` auto-180° back rotation).
- **Industrial Paper Sizes**: `A4`, `A3`, `SRA3`, `A5`, `B5`, `Letter`, `Legal`, and custom mm dimensions.
- **Smart Queue**: Native Drag & Drop + `Ctrl+V` file paste, live PDF thumbnails, batch merge into one book, and double-click per-file page range & title overrides.
- **Conflict-Free Page Numbering**: Uses an isolated `/F_PF_NUM` font resource (zero glyph corruption), supports Arabic-Indic numerals (`١، ٢، ٣`), custom templates (`{n} / {total}`), and granular exclusions (skip covers, blank pages, or custom page lists).

### 2. 🎨 Smart Cover Studio
- **12 Designer Templates**: Classic, Minimal, Modern, Academic, Corporate, Editorial, Heritage Geometric, Diagonal Split, Swiss Grid, Luxury Dark & Gold (VIP), Tech Blueprint, and Notebook Band.
- **Auto PDF Palette Extractor, Screen Eyedropper & `D:\Fonts` Auto-Scanner**: Analyzes page 1 of your PDF to synthesize a harmonious 5-color cover theme in one click, and automatically discovers Arabic/brand fonts from `D:\Fonts` and Windows Fonts.
- **Instant Live Auto-Preview**: Every setting change across Booklets, Covers, and Vouchers automatically refreshes the live visual preview in real time.
- **Full-Wrap Cover Generator**: Outputs a single print-ready **Back + Spine (with vertical title & calculated width in mm) + Front** wrap sheet with bleed and trim marks.
- **Double-Sided Safe**: Automatically leaves the inside of the front cover blank (`blank_after_front_cover`).

### 3. 🧾 Receipt & Serial Voucher Studio (VDP + Cut & Stack)
- **WYSIWYG Coordinate Placer**: Visually drag Serial, Stub (كعب), and per-serial QR boxes right over your PDF template — plus 1-click auto-detection of `"No:"` anchors.
- **Commercial Cut & Stack N-Up** (`1x1`, `1x2`, `2x1`, `1x3`, `2x2`, `2x3` on `A4`/`A3`/`SRA3`): After guillotine cutting, every pile comes out in exact sequential order with zero hand-sorting.
- **Print-Shop Ready**: Supports up to 1,000,000+ pages with `garbage=3, deflate=True` deduplication, NCR multi-copy pads, spoilage buffer, CSV variable data merge, corporate fonts (`Monadi` / `AlHadari`), and `#79252A` brand default.

### 4. 🔍 Pre-Press Preflight & Spine Calculator
- Detects mixed page sizes, mixed orientations, embedded images under `150 DPI`, font count, and computes exact press sheets & book **spine thickness (mm)** by paper weight (`70–150 gsm`).

---

## 💻 Quick Start

### Option 1: Ready-to-Run Windows Executables
Download **`PressForgeStudio.exe`** (Full Suite) or **`ReceiptMaker.exe`** (Standalone Company Edition) from [**GitHub Releases**](https://github.com/MohammedHashemBdier/BookletMaker/releases/latest) — no Python installation required.

### Option 2: Run from Source
```powershell
git clone https://github.com/MohammedHashemBdier/BookletMaker.git
cd BookletMaker
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# Launch full studio GUI
python -m pressforge

# Launch standalone Receipt Studio mode
python -m pressforge --mode receipts
```

### Option 3: Command-Line Automation (CLI)
```powershell
# Convert PDF to an Arabic 16-page signature booklet with creep & crop marks
python -m pressforge booklet book.pdf --mode signatures --signature 16 --creep 1.5 --crop-marks --cover

# Generate 1,000 numbered receipt vouchers imposed as 2x2 Cut & Stack on A4
python -m pressforge voucher template.pdf -o vouchers_2x2.pdf --start 1 --end 1000 --grid 2x2 --color "#79252A"

# Run pre-press preflight diagnostics
python -m pressforge preflight book.pdf
```

---

## 🧪 Testing & Building

```powershell
# Run full automated test suite (19 tests)
pytest -v

# Build both standalone Windows executables
.\build.bat
```

## 📄 License
Licensed under the **MIT License** — built by **Mohammed Hashem Bdier**.
