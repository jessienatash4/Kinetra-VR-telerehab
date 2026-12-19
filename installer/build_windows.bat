@echo off
REM Membuat Kinetra-Setup.exe (installer Windows). Semua alat gratis:
REM   1) Python 3.10-3.12 (MediaPipe belum mendukung 3.13)   2) PyInstaller   3) Inno Setup 6 (https://jrsoftware.org/isinfo.php)
REM Jalankan dari folder utama repositori:  installer\build_windows.bat
cd /d %~dp0..
if not exist .buildenv\Scripts\python.exe (
    py -3.11 -m venv .buildenv || py -3.12 -m venv .buildenv || py -3.10 -m venv .buildenv
)
call .buildenv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller || exit /b 1
python -m PyInstaller --noconfirm --clean --name Kinetra --onedir --console ^
  --add-data "static;static" --add-data "config.json;." ^
  --collect-data mediapipe --collect-binaries mediapipe ^
  --exclude-module tkinter ^
  server.py || exit /b 1
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo Inno Setup 6 tidak ditemukan. Pasang gratis dari https://jrsoftware.org/isdl.php lalu ulangi.
    exit /b 1
)
"%ISCC%" installer\kinetra.iss || exit /b 1
echo Selesai: installer\Output\Kinetra-Setup.exe
