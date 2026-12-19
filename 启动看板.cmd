@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0.build\runtime\streamlit\__init__.py" set "PYTHONPATH=%~dp0.build\runtime;%PYTHONPATH%"
python -c "from http.client import HTTPConnection; c = HTTPConnection('127.0.0.1', 8516, timeout=1); c.request('GET', '/_stcore/health'); r = c.getresponse(); raise SystemExit(0 if r.status == 200 and r.read(8) == b'ok' else 1)" >nul 2>&1
if not errorlevel 1 (
    start "" "http://127.0.0.1:8516/"
    exit /b 0
)
python -m streamlit --version >nul 2>&1
if errorlevel 1 (
    echo Install the project dependencies first:
    echo   python -m pip install -r requirements.txt
    pause
    exit /b 1
)
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8516
if errorlevel 1 pause
