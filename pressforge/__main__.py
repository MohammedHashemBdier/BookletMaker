"""Entry point for PressForge Studio (GUI, Standalone Receipt Mode, and CLI)."""

from __future__ import annotations

import sys


def _resolve_icon_path():
    from pathlib import Path
    from pressforge.config.settings import get_app_dir

    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "icon.ico")
        candidates.append(Path(meipass) / "assets" / "icon.png")
    app_dir = get_app_dir()
    candidates.extend([
        app_dir / "icon.ico",
        app_dir / "assets" / "icon.png",
        Path(__file__).resolve().parents[1] / "icon.ico",
    ])
    for c in candidates:
        if c.is_file():
            return c
    return None


def launch_gui(mode: str = "full") -> int:
    if sys.platform == "win32":
        try:
            import ctypes
            app_id = "MohammedHashemBdier.ReceiptMaker.3.0" if mode == "receipts" else "MohammedHashemBdier.PressForgeStudio.3.0"
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from pressforge.ui.main_window import PressForgeMainWindow

    app = QApplication(sys.argv)
    icon_path = _resolve_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))
    win = PressForgeMainWindow(standalone_mode=mode)
    if icon_path is not None:
        win.setWindowIcon(QIcon(str(icon_path)))
    win.show()
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--mode" in args:
        idx = args.index("--mode")
        mode = args[idx + 1] if idx + 1 < len(args) else "full"
        return launch_gui(mode=mode)
    if args and args[0] in ("booklet", "voucher", "preflight", "-h", "--help", "--version"):
        from pressforge.cli.runner import run_cli
        return run_cli(args)
    return launch_gui(mode="full")


if __name__ == "__main__":
    sys.exit(main())
