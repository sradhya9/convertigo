param(
    [switch]$NoDesktopShortcut,
    [switch]$NoStartup,
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceAppDir = Join-Path $ScriptDir "Convertigo"
if (-not (Test-Path (Join-Path $SourceAppDir "Convertigo.exe"))) {
    $AltDir = Join-Path (Split-Path -Parent $ScriptDir) "dist\Convertigo"
    if (Test-Path (Join-Path $AltDir "Convertigo.exe")) {
        $SourceAppDir = $AltDir
    } else {
        Write-Error "Could not locate built Convertigo.exe next to installer."
        exit 1
    }
}

$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Convertigo"
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$DesktopDir = [Environment]::GetFolderPath("Desktop")

Write-Host "Stopping any running Convertigo instances..."
Get-Process -Name "Convertigo", "DragWatcher", "DragWatcher_runtime" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400

Write-Host "Installing Convertigo to $InstallDir ..."
if (Test-Path $InstallDir) {
    Remove-Item -Path $InstallDir -Recurse -Force
}
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
Copy-Item -Path (Join-Path $SourceAppDir "*") -Destination $InstallDir -Recurse -Force

$UninstallScriptSource = Join-Path $ScriptDir "Uninstall-Convertigo.ps1"
if (Test-Path $UninstallScriptSource) {
    Copy-Item -Path $UninstallScriptSource -Destination (Join-Path $InstallDir "Uninstall-Convertigo.ps1") -Force
}

$ExePath = Join-Path $InstallDir "Convertigo.exe"
$IconPath = Join-Path $InstallDir "_internal\convertigo.ico"
if (-not (Test-Path $IconPath)) {
    $IconPath = $ExePath
}

$WshShell = New-Object -ComObject WScript.Shell

# Start Menu shortcuts
$MainShortcut = $WshShell.CreateShortcut((Join-Path $StartMenuDir "Convertigo.lnk"))
$MainShortcut.TargetPath = $ExePath
$MainShortcut.WorkingDirectory = $InstallDir
$MainShortcut.IconLocation = "$IconPath,0"
$MainShortcut.Description = "Convertigo - Offline Radial File Converter"
$MainShortcut.Save()

$TestShortcut = $WshShell.CreateShortcut((Join-Path $StartMenuDir "Convertigo Test Drop-Zone.lnk"))
$TestShortcut.TargetPath = $ExePath
$TestShortcut.Arguments = "--test-window"
$TestShortcut.WorkingDirectory = $InstallDir
$TestShortcut.IconLocation = "$IconPath,0"
$TestShortcut.Description = "Convertigo Test Drop-Zone & Engine Harness"
$TestShortcut.Save()

if (-not $NoDesktopShortcut) {
    $DesktopShortcut = $WshShell.CreateShortcut((Join-Path $DesktopDir "Convertigo.lnk"))
    $DesktopShortcut.TargetPath = $ExePath
    $DesktopShortcut.WorkingDirectory = $InstallDir
    $DesktopShortcut.IconLocation = "$IconPath,0"
    $DesktopShortcut.Description = "Convertigo - Offline Radial File Converter"
    $DesktopShortcut.Save()
}

# Register in Windows Installed Apps (Add/Remove Programs) per-user
$UninstallReg = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Convertigo"
New-Item -Path $UninstallReg -Force | Out-Null
Set-ItemProperty -Path $UninstallReg -Name "DisplayName" -Value "Convertigo"
Set-ItemProperty -Path $UninstallReg -Name "DisplayVersion" -Value "0.2.0"
Set-ItemProperty -Path $UninstallReg -Name "Publisher" -Value "Convertigo (Offline)"
Set-ItemProperty -Path $UninstallReg -Name "InstallLocation" -Value $InstallDir
Set-ItemProperty -Path $UninstallReg -Name "DisplayIcon" -Value $IconPath
Set-ItemProperty -Path $UninstallReg -Name "UninstallString" -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $InstallDir 'Uninstall-Convertigo.ps1')`""
Set-ItemProperty -Path $UninstallReg -Name "NoModify" -Value 1 -Type DWord
Set-ItemProperty -Path $UninstallReg -Name "NoRepair" -Value 1 -Type DWord

# Enable Windows login auto-start by default (can be toggled off in Convertigo Settings)
if (-not $NoStartup) {
    $RunReg = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
    New-Item -Path $RunReg -Force | Out-Null
    Set-ItemProperty -Path $RunReg -Name "Convertigo" -Value "`"$ExePath`""
}

Write-Host "Convertigo installed successfully!"
Write-Host "  Location:   $InstallDir"
Write-Host "  Start Menu: Convertigo"
Write-Host "  Trigger:    Hold Ctrl + Drag supported files in Windows File Explorer"

if (-not $NoLaunch) {
    Start-Process -FilePath $ExePath -WorkingDirectory $InstallDir
}
