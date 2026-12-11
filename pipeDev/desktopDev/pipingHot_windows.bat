@echo off
rem pipingHot (staff desktop tool): double-click to open its window.
rem The first run makes its own Python environment (.venv) next to this file
rem and installs PySide6 and shotgun_api3 into it (a few minutes, needs the
rem internet), and puts a pipingHot icon on the desktop. Later runs open
rem straight away. Needs Python 3.9+.
set "HERE=%~dp0"
set "VENV=%HERE%.venv"
if exist "%VENV%\Scripts\pythonw.exe" goto shortcut
set "PY="
python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY (
    echo Python 3 isn't installed. Get it from python.org, then double-click this again.
    pause
    exit /b 1
)
echo First run: setting up pipingHot's Python environment...
%PY% -m venv "%VENV%" || goto failed
"%VENV%\Scripts\python.exe" -m pip install -q --upgrade pip || goto failed
"%VENV%\Scripts\python.exe" -m pip install -q -r "%HERE%requirements_desktop.txt" || goto failed
:shortcut
rem The desktop icon (made again each run, so it follows this folder if it
rem moves). Paths go to PowerShell as environment variables (no quoting).
set "PH_HERE=%HERE%"
set "PH_PYW=%VENV%\Scripts\pythonw.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$h = $env:PH_HERE; $q = [char]34; $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'pipingHot.lnk')); $s.TargetPath = $env:PH_PYW; $s.Arguments = $q + (Join-Path $h 'desktop_app.py') + $q; $s.WorkingDirectory = $h; $s.IconLocation = (Join-Path $h 'icons\pipingHot.ico') + ',0'; $s.Description = 'pipingHot: the staff desktop tool'; $s.Save()" >nul 2>nul
start "" "%VENV%\Scripts\pythonw.exe" "%HERE%desktop_app.py"
exit /b 0
:failed
rmdir /s /q "%VENV%" 2>nul
echo Setup failed (see above). Check the internet connection and try again.
pause
exit /b 1
