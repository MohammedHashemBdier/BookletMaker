"""Entry point for PressForge Studio (GUI, Standalone Receipt Mode, and CLI)."""

from __future__ import annotations

import sys


def launch_gui(mode: str = "full") -> int:
    from PySide6.QtWidgets import QApplication
    from pressforge.ui.main_window import PressForgeMainWindow

    app = QApplication(sys.argv)
    win = PressForgeMainWindow(standalone_mode=mode)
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
