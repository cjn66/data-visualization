@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0.build\runtime\streamlit\__init__.py" set "PYTHONPATH=%~dp0.build\runtime;%PYTHONPATH%"
python -m streamlit --version >nul 2>&1
if errorlevel 1 (
    echo Install the project dependencies first:
    echo   python -m pip install -r requirements.txt
    pause
    exit /b 1
)
python -m streamlit run app.py --server.address 127.0.0.1
if errorlevel 1 pause
