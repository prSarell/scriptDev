# pipingHot: install or update, for staff without Maya (Windows).
#
#   irm https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest/install.ps1 | iex
#
# Paste that into PowerShell. Run it again any time to update (pipingHot
# also offers its updates itself). Everything goes in one folder of your
# own, no admin rights: %LOCALAPPDATA%\pipingHot
#   app\      pipingHot (replaced on update)
#   uv\       uv, which fetches Python and the packages (astral.sh/uv)
#   python\   the Python uv fetched (not a system install)
#   .venv\    pipingHot's packages (PySide6, shotgun_api3)
# and a pipingHot icon on the desktop. To remove it: delete that folder and
# the icon. The ShotGrid key is never in the download: put mpPipe_desktop.json
# in %USERPROFILE%\.mpPipe\ (staff with Maya + mpToolSet already have one).
#
# For testing: PIPINGHOT_ZIP (a local pipingHot.zip), PIPINGHOT_HOME (another
# folder), PIPINGHOT_NO_SHORTCUT / PIPINGHOT_NO_LAUNCH (=1).

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'      # PowerShell 5's progress bar slows downloads right down
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

    $Release = 'https://github.com/prSarell/scriptDev/releases/download/pipingHot-latest'
    $UvVersion = '0.9.5'
    $PythonVersion = '3.12'
    $Root = if ($env:PIPINGHOT_HOME) { $env:PIPINGHOT_HOME } else { Join-Path $env:LOCALAPPDATA 'pipingHot' }
    $App = Join-Path $Root 'app'
    $Venv = Join-Path $Root '.venv'
    $Uv = Join-Path $Root 'uv\uv.exe'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root 'python'
    $env:UV_CACHE_DIR = Join-Path $Root 'cache'
    $Temp = Join-Path ([IO.Path]::GetTempPath()) ('pipingHot_' + [guid]::NewGuid().ToString('N'))

    function Say($text) { Write-Host "pipingHot: $text" }
    function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }

    try {
        New-Item -ItemType Directory -Force -Path $Root, $App, $Temp | Out-Null

        # 1. uv (once)
        if (-not (Test-Path $Uv)) {
            $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'aarch64' } else { 'x86_64' }
            Say "getting uv $UvVersion..."
            $uvZip = Join-Path $Temp 'uv.zip'
            Invoke-WebRequest "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-$arch-pc-windows-msvc.zip" -OutFile $uvZip -UseBasicParsing
            Expand-Archive $uvZip -DestinationPath (Join-Path $Root 'uv') -Force
        }

        # 2. pipingHot itself (every time: that's the update)
        $zip = Join-Path $Temp 'pipingHot.zip'
        if ($env:PIPINGHOT_ZIP) { Copy-Item $env:PIPINGHOT_ZIP $zip }
        else {
            Say 'downloading the latest pipingHot...'
            Invoke-WebRequest "$Release/pipingHot.zip" -OutFile $zip -UseBasicParsing
        }
        Expand-Archive $zip -DestinationPath $Temp -Force
        Copy-Item (Join-Path $Temp 'pipingHot\*') $App -Recurse -Force
        $version = (Get-Content (Join-Path $App 'version.txt') -ErrorAction SilentlyContinue | Select-Object -First 1)

        # 3. Python and the packages (first time a few minutes; then quick)
        $python = Join-Path $Venv 'Scripts\python.exe'
        if (-not (Test-Path $python)) {
            Say "setting up Python $PythonVersion (first time only)..."
            & $Uv venv --quiet --python $PythonVersion --python-preference only-managed $Venv
            Check 'Setting up Python'
        }
        Say 'installing its packages...'
        & $Uv pip install --quiet --python $python -r (Join-Path $App 'requirements_desktop.txt')
        Check 'Installing packages'

        # 4. The desktop icon
        $pythonw = Join-Path $Venv 'Scripts\pythonw.exe'
        if (-not $env:PIPINGHOT_NO_SHORTCUT) {
            $link = Join-Path ([Environment]::GetFolderPath('Desktop')) 'pipingHot.lnk'
            $s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
            $s.TargetPath = $pythonw
            $s.Arguments = '"' + (Join-Path $App 'desktop_app.py') + '"'
            $s.WorkingDirectory = $Root
            $s.IconLocation = (Join-Path $App 'icons\pipingHot.ico') + ',0'
            $s.Description = "pipingHot: the pipe's staff desktop tool"
            $s.Save()
        }
        Say "installed $version in $Root"
        if (-not $env:PIPINGHOT_NO_LAUNCH) { Start-Process $pythonw ('"' + (Join-Path $App 'desktop_app.py') + '"') -WorkingDirectory $Root }
    }
    catch {
        Write-Host "pipingHot: install didn't finish: $_" -ForegroundColor Red
        Write-Host 'Check the internet connection and paste the command again.'
    }
    finally {
        Remove-Item $Temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}
