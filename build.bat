@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pyinstaller.exe" (
    echo PyInstaller not found in .venv\Scripts\pyinstaller.exe
    exit /b 1
)
".venv\Scripts\pyinstaller.exe" --noconfirm --onefile --windowed --icon icon.ico --collect-all tkinterdnd2 --name BookletMaker make_booklet.py
if %ERRORLEVEL% NEQ 0 (
    echo Build failed!
    exit /b %ERRORLEVEL%
)
echo Build succeeded: dist\BookletMaker.exe
