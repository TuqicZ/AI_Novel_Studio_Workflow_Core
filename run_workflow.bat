@echo off
cd /d %~dp0
if "%~1"=="" (echo 用法: run_workflow.bat novels\input\小说.txt [集数] & exit /b 1)
set EP=%~2
if "%EP%"=="" set EP=1
.venv\Scripts\python.exe run_workflow.py --input "%~1" --episodes %EP%
pause
