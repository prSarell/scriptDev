@echo off
rem mpPipe Desktop (staff desktop tool): double-click to open its window.
rem The first run makes its own Python environment (.venv) next to this file
rem and installs PySide6 and shotgun_api3 into it (a few minutes, needs the
rem internet). Later runs open straight away. Needs Python 3.9+.
set "HERE=%~dp0"
set "VENV=%HERE%.venv"
if exist "%VENV%\Scripts\pythonw.exe" goto run
set "PY="
python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY (
    echo Python 3 isn't installed. Get it from python.org, then double-click this again.
    pause
    exit /b 1
)
echo First run: setting up mpPipe Desktop's Python environment...
%PY% -m venv "%VENV%" || goto failed
"%VENV%\Scripts\python.exe" -m pip install -q --upgrade pip || goto failed
"%VENV%\Scripts\python.exe" -m pip install -q -r "%HERE%requirements_desktop.txt" || goto failed
:run
start "" "%VENV%\Scripts\pythonw.exe" "%HERE%desktop_app.py"
exit /b 0
:failed
rmdir /s /q "%VENV%" 2>nul
echo Setup failed (see above). Check the internet connection and try again.
pause
exit /b 1
