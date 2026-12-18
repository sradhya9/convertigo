$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent $ScriptDir
$PythonExe = Join-Path $RootDir "venv\Scripts\python.exe"
$StageDir = Join-Path $ScriptDir "stage"
$OutDir = Join-Path $RootDir "dist\standalone"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment python not found at $PythonExe"
    exit 1
}

New-Item -ItemType Directory -Path $StageDir -Force | Out-Null
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

# 1. Generate icon if missing
if (-not (Test-Path (Join-Path $ScriptDir "convertigo.ico"))) {
    & $PythonExe (Join-Path $ScriptDir "generate_icon.py")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# 2. Ensure latest DragWatcher.exe is compiled into stage/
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

# 3. Build single-file standalone Convertigo.exe into dist\standalone\
Write-Host "Building single-file standalone Convertigo.exe..."
& $PythonExe -m PyInstaller --noconfirm --clean --distpath $OutDir (Join-Path $ScriptDir "Convertigo-OneFile.spec")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Built standalone executable: $(Join-Path $OutDir 'Convertigo.exe')"
