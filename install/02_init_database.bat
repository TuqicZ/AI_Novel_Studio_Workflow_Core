@echo off
cd /d %~dp0\..
.venv\Scripts\python.exe -c "from database.db import init_db; init_db(); print('database initialized')"
