@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYTHONHOME="
set "VW_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%VW_PYTHON%" set "VW_PYTHON=python"
"%VW_PYTHON%" -m video_workbench --channel dev --data-dir "%~dp0local-data\dev"
if errorlevel 1 pause
