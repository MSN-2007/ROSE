@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe .venv\Scripts\python.exe -c "import fastapi, psutil" 2>nul && goto run
where py >nul 2>nul && (py -3 setup.py) || (python setup.py)
if not exist .venv\Scripts\python.exe (pause & exit /b 1)
:run
.venv\Scripts\python.exe main.py %*
if errorlevel 1 pause
