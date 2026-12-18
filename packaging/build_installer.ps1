$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent $ScriptDir
$PythonExe = Join-Path $RootDir "venv\Scripts\python.exe"
$StageDir = Join-Path $ScriptDir "stage"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment python not found at $PythonExe"
    exit 1
}

New-Item -ItemType Directory -Path $StageDir -Force | Out-Null

# 1. Generate multi-resolution icon
Write-Host "[1/4] Generating convertigo.ico..."
& $PythonExe (Join-Path $ScriptDir "generate_icon.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2. Compile latest DragWatcher.cs into staging directory (avoids lock on any active tray instance)
Write-Host "[2/4] Compiling DragWatcher.cs..."
$Csc = @(
    "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
    "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $Csc) {
    Write-Error "Could not locate .NET Framework csc.exe."
    exit 1
}

$WpfDir = Join-Path (Split-Path -Parent $Csc) "WPF"
$UiaClient = Join-Path $WpfDir "UIAutomationClient.dll"
$UiaTypes = Join-Path $WpfDir "UIAutomationTypes.dll"
$DragSource = Join-Path $RootDir "convertigo\windows\native_helper\DragWatcher.cs"
$StageHelper = Join-Path $StageDir "DragWatcher.exe"

& $Csc /nologo /optimize+ /platform:anycpu /target:winexe /out:$StageHelper `
    /reference:System.Windows.Forms.dll `
    /reference:System.Drawing.dll `
    /reference:$UiaClient `
    /reference:$UiaTypes `
    $DragSource
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 3. Build standalone Windows application via PyInstaller
Write-Host "[3/4] Running PyInstaller..."
& $PythonExe -m PyInstaller --noconfirm --clean (Join-Path $ScriptDir "Convertigo.spec")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 4. Copy installer scripts into dist/ so dist/ is self-contained
Write-Host "[4/4] Preparing installer files in dist\..."
$DistDir = Join-Path $RootDir "dist"
Copy-Item -Path (Join-Path $ScriptDir "Install-Convertigo.ps1") -Destination (Join-Path $DistDir "Install-Convertigo.ps1") -Force
Copy-Item -Path (Join-Path $ScriptDir "Install-Convertigo.bat") -Destination (Join-Path $DistDir "Install-Convertigo.bat") -Force
Copy-Item -Path (Join-Path $ScriptDir "Uninstall-Convertigo.ps1") -Destination (Join-Path $DistDir "Uninstall-Convertigo.ps1") -Force

Write-Host ""
Write-Host "Build complete!"
Write-Host "  App binary: $DistDir\Convertigo\Convertigo.exe"
Write-Host "  Installer:  $DistDir\Install-Convertigo.bat"
