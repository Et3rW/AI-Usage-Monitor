# Builds the distributable Windows executables with PyInstaller.
# Requirements: Python 3.11 at $py with pyinstaller + pillow + pystray installed.
#
# Outputs (in .\dist\):
#   OpenCodeUsageMonitor\OpenCodeUsageMonitor.exe  - windowed GUI dashboard (double-click to run)
#   aum-cli\aum-cli.exe                            - console CLI (phase-1 functionality preserved)
#
# onedir layout (instead of onefile): the EXE runs without extracting DLLs to
# a temp dir, which keeps it working in locked-down environments (e.g. CI
# sandboxes that deny bootloader extraction) and starts faster.
$ErrorActionPreference = "Stop"

$py = $env:AUM_PYTHON; if (-not $py) { $py = "python3.11" }
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Test-Path $py)) {
    throw "Python not found at $py"
}

# 1) Generate the EXE icon (in-memory drawing, no assets needed).
New-Item -ItemType Directory -Force -Path "$root\build" | Out-Null
& $py -c "from usage_monitor.gui.icon import save_ico; save_ico(r'$root\build\app.ico')"
if ($LASTEXITCODE -ne 0) { throw "icon generation failed" }

# 2) GUI executable (windowed, no console).  pystray / PIL are imported
#    inside functions (graceful degradation), so PyInstaller needs explicit
#    hidden imports to bundle them.
& $py -m PyInstaller --noconfirm --clean --onedir --windowed `
    --name OpenCodeUsageMonitor --icon "$root\build\app.ico" `
    --hidden-import pystray `
    --hidden-import PIL --hidden-import PIL.Image --hidden-import PIL.ImageDraw `
    --hidden-import PIL.ImageTk `
    gui_entry.py
if ($LASTEXITCODE -ne 0) { throw "GUI build failed" }

# 3) CLI executable (console; keeps the phase-1 CLI available as an EXE).
& $py -m PyInstaller --noconfirm --clean --onedir --console `
    --name aum-cli cli_entry.py
if ($LASTEXITCODE -ne 0) { throw "CLI build failed" }

Write-Host ""
Write-Host "Build complete:"
Get-ChildItem "$root\dist" -Recurse -Filter *.exe | Select-Object FullName, @{N='SizeMB'; E={[math]::Round($_.Length / 1MB, 1)}}
