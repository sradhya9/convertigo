$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$source = Join-Path $scriptDir "DragWatcher.cs"
$output = Join-Path $scriptDir "DragWatcher.exe"

$cscCandidates = @(
    "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
    "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
)

$csc = $cscCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $csc) {
    Write-Error "Could not locate .NET Framework csc.exe compiler."
    exit 1
}

$wpfDir = Join-Path (Split-Path -Parent $csc) "WPF"
$uiaClient = Join-Path $wpfDir "UIAutomationClient.dll"
$uiaTypes = Join-Path $wpfDir "UIAutomationTypes.dll"

Write-Host "Compiling DragWatcher.cs using $csc ..."
& $csc /nologo /optimize+ /platform:anycpu /target:winexe /out:$output `
    /reference:System.Windows.Forms.dll `
    /reference:System.Drawing.dll `
    /reference:$uiaClient `
    /reference:$uiaTypes `
    $source
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host "Successfully built $output"
