# Creates the "MZV YT Downloader" desktop shortcut.
# Target: the project's pythonw.exe running launcher.pyw (no console window).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'
$launcher = Join-Path $root 'launcher.pyw'
$icon = Join-Path $root 'assets\mzv.ico'
if (-not (Test-Path $pythonw)) { throw "Missing $pythonw. Create the venv first." }

$desktop = [Environment]::GetFolderPath('Desktop')
$link = Join-Path $desktop 'MZV YT Downloader.lnk'
$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($link)
$sc.TargetPath = $pythonw
$sc.Arguments = '"' + $launcher + '"'
$sc.WorkingDirectory = $root
$sc.IconLocation = "$icon,0"
$sc.Description = 'MZV YT Downloader'
$sc.Save()
Write-Output "Shortcut: $link"
