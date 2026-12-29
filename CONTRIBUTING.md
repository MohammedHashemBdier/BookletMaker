# Contributing to PressForge Studio

Thank you for your interest in contributing to **PressForge Studio**!

## Development Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -v
```

## Architecture Overview
- `pressforge/core/` — Pure PDF utilities, page range parsing, palette extraction, preflight analyzer.
- `pressforge/engines/` — Imposition math, prepress marks, cover generator, VDP voucher engine.
- `pressforge/ui/` — PySide6 (Qt 6) views, interactive preview widgets, Dark/Light QSS themes.
- `pressforge/cli/` — Command-line runner for automation.
- `tests/` — Automated `pytest` verification suite.

## Pull Request Guidelines
1. Keep core imposition and PDF logic decoupled from Qt widgets so every feature stays unit-testable.
2. Add or update unit tests in `tests/` for every new feature or bug fix.
3. Run `pytest -v` before opening a pull request.
