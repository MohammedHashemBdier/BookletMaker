@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pyinstaller.exe" (
    echo PyInstaller not found in .venv\Scripts\pyinstaller.exe
    exit /b 1
)

echo [1/2] Building PressForgeStudio.exe (Full Unified Suite)...
".venv\Scripts\pyinstaller.exe" --noconfirm --onefile --windowed --icon icon.ico ^
  --add-data "icon.ico;." ^
  --add-data "assets/icon.png;assets" ^
  --exclude-module PySide6.QtWebEngineCore ^
  --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.QtWebEngineQuick ^
  --exclude-module PySide6.Qt3DCore ^
  --exclude-module PySide6.Qt3DRender ^
  --exclude-module PySide6.QtMultimedia ^
  --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.QtPdf ^
  --exclude-module onnxruntime ^
  --name PressForgeStudio run_pressforge.py
if %ERRORLEVEL% NEQ 0 exit /b %ERRORLEVEL%

echo [2/2] Building ReceiptMaker.exe (Standalone Company Edition)...
".venv\Scripts\pyinstaller.exe" --noconfirm --onefile --windowed --icon icon.ico ^
  --add-data "icon.ico;." ^
  --add-data "assets/icon.png;assets" ^
  --exclude-module PySide6.QtWebEngineCore ^
  --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.QtWebEngineQuick ^
  --exclude-module PySide6.Qt3DCore ^
  --exclude-module PySide6.Qt3DRender ^
  --exclude-module PySide6.QtMultimedia ^
  --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.QtPdf ^
  --exclude-module onnxruntime ^
  --name ReceiptMaker run_receipts.py
if %ERRORLEVEL% NEQ 0 exit /b %ERRORLEVEL%

echo Build succeeded:
echo   - dist\PressForgeStudio.exe
echo   - dist\ReceiptMaker.exe
