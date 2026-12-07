@echo off
cd /d %~dp0\..
where py >nul 2>nul
if errorlevel 1 (echo 未找到 Python 3.11+，请先安装并勾选 Add Python to PATH & pause & exit /b 1)
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\pip.exe install -r requirements.txt
call install\02_init_database.bat
echo 安装完成。运行 start_windows.bat
pause
