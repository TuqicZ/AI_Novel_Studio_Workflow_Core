@echo off
cd /d %~dp0
if not exist .venv\Scripts\python.exe (echo «Îœ»‘À–– install\01_install_windows.bat & pause & exit /b 1)
.venv\Scripts\python.exe -m uvicorn backend.web.app:app --host 127.0.0.1 --port 8000
