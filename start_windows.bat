@echo off
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo Python 3 is required. Please install it from https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
)

call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
playwright install chromium

echo Starting Zara Restock Notifier...
echo Open http://127.0.0.1:8000 in your browser.
python app.py
pause
