@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Membuat lingkungan Python...
    py -3.12 -m venv .venv 2>nul
    if errorlevel 1 py -3.11 -m venv .venv 2>nul
    if errorlevel 1 (
        echo Python 3.11 atau 3.12 tidak ditemukan.
        echo Instal Python melalui https://www.python.org/downloads/
        pause
        exit /b 1
    )
    echo Memasang dependensi...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto error
)

echo Menjalankan Plastik Jenggo DSS...
echo Buka http://127.0.0.1:8000 di browser.
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto error
exit /b 0

:error
echo Proses gagal. Periksa pesan kesalahan di atas.
pause
exit /b 1
