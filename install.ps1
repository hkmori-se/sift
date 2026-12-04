# Install Sift on Windows.
#   .\install.ps1               — install and create shortcuts (desktop + Start menu)
#   .\install.ps1 -Autostart    — also start Sift together with Windows
#   .\install.ps1 -NoAutostart  — remove autostart
#   .\install.ps1 -NoShortcut   — install without shortcuts
#   .\install.ps1 -Uninstall    — remove shortcuts and autostart (your data stays in .\data)
param([switch]$Autostart, [switch]$NoAutostart, [switch]$NoShortcut, [switch]$Uninstall)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Root = $PSScriptRoot
$Icon = Join-Path $Root "sift\web\static\icons\icon.ico"
$PyW = Join-Path $Root ".venv\Scripts\pythonw.exe"
$Launcher = "-I `"" + (Join-Path $Root "sift\launch.py") + "`""

function Say($t) { Write-Host $t -ForegroundColor Cyan }

$Desktop = Join-Path ([Environment]::GetFolderPath("Desktop")) "Sift.lnk"
$StartMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "Sift.lnk"
$Startup = Join-Path ([Environment]::GetFolderPath("Startup")) "Sift.lnk"

function New-Link($path, $target, $arguments) {
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut($path)
    $lnk.TargetPath = $target
    $lnk.Arguments = $arguments
    $lnk.WorkingDirectory = $Root
    $lnk.IconLocation = "$Icon,0"
    $lnk.Description = "Sift — short digests of your Telegram chats"
    $lnk.Save()
}

if ($Uninstall) {
    foreach ($p in @($Desktop, $StartMenu, $Startup)) { if (Test-Path $p) { Remove-Item $p } }
    Say "Shortcuts and autostart removed. Your data is still in $Root\data — delete the folder to remove Sift completely."
    exit 0
}

function Test-Py($exe, $extra) {
    try {
        & $exe @extra -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

# ---------- Python 3.10+
$py = $null; $pyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) { if (Test-Py "py" @("-3")) { $py = "py"; $pyArgs = @("-3") } }
if (-not $py -and (Get-Command python -ErrorAction SilentlyContinue)) { if (Test-Py "python" @()) { $py = "python" } }

if (-not $py) {
    Say "Python 3.10 or newer is required."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $ans = Read-Host "Install Python 3.12 with winget? (Y/n)"
        if ($ans -eq "" -or $ans -match "^[Yy]") {
            winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
            $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
            if (Test-Py "py" @("-3")) { $py = "py"; $pyArgs = @("-3") }
        }
    }
    if (-not $py) {
        Write-Host "Download Python: https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run the installer again."
        exit 1
    }
}
Say ("Python: " + (& $py @pyArgs --version))

# ---------- environment and dependencies
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Say "Creating virtual environment .venv"
    & $py @pyArgs -m venv .venv
}
Say "Installing dependencies"
& .venv\Scripts\python.exe -m pip install --upgrade pip --quiet
& .venv\Scripts\python.exe -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { throw "Could not install dependencies" }

# ---------- shortcuts: no console window — the launcher starts Sift in the background and opens the panel
if (-not $NoShortcut) {
    New-Link $Desktop $PyW $Launcher
    New-Link $StartMenu $PyW $Launcher
    Say "Shortcut on the desktop and in the Start menu: Sift"
}

# ---------- autostart
if ($Autostart) {
    New-Link $Startup $PyW "-m sift --no-browser"
    Start-Process -FilePath $PyW -ArgumentList "-m sift --no-browser" -WorkingDirectory $Root -WindowStyle Hidden
    Say "Autostart enabled — Sift is already running in the background."
}
if ($NoAutostart -and (Test-Path $Startup)) { Remove-Item $Startup; Say "Autostart removed." }

Write-Host ""
Say "Done!"
if (-not $NoShortcut) { Write-Host "Open Sift from the shortcut on your desktop or from the Start menu." }
else { Write-Host "Start: start.bat   (opens the panel at http://localhost:8765)" }
Write-Host "Try without Telegram: start.bat --demo"
if (-not $Autostart) { Write-Host "Start together with Windows: install.bat -Autostart" }
