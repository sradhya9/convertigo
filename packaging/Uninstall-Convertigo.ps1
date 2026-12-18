$ErrorActionPreference = "Stop"

$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Convertigo"
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$DesktopDir = [Environment]::GetFolderPath("Desktop")

Write-Host "Stopping Convertigo..."
Get-Process -Name "Convertigo", "DragWatcher", "DragWatcher_runtime" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400

Remove-Item -Path (Join-Path $StartMenuDir "Convertigo.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item -Path (Join-Path $StartMenuDir "Convertigo Test Drop-Zone.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item -Path (Join-Path $DesktopDir "Convertigo.lnk") -Force -ErrorAction SilentlyContinue

Remove-Item -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Convertigo" -Recurse -Force -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Convertigo" -ErrorAction SilentlyContinue

if (Test-Path $InstallDir) {
    Remove-Item -Path $InstallDir -Recurse -Force
}

Write-Host "Convertigo uninstalled cleanly."
