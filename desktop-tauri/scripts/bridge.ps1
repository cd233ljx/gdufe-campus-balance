$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
$python = Join-Path $PWD '..\.venv-windows\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = 'python.exe' }
& $python -B -m PyInstaller --noconfirm --onedir --console --name campus-service --paths .. --distpath .local\runtime --workpath .local\py-work --specpath .local --collect-all playwright --exclude-module tkinter --exclude-module ttkbootstrap --exclude-module matplotlib --exclude-module pystray --exclude-module PIL --exclude-module cardsclaim.desktop.gui --exclude-module cardsclaim.desktop.gui_smoke --exclude-module cardsclaim.desktop.selftest --exclude-module numpy bridge/service.py
if ($LASTEXITCODE -ne 0) { throw 'Failed to package campus service.' }
