"""PyInstaller entry point for ReceiptMaker.exe (Standalone Company Build — Al-Fath Edition)."""

import sys
from pressforge.__main__ import launch_gui

if __name__ == "__main__":
    sys.exit(launch_gui(mode="receipts"))
