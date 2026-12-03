param([int]$Port = 8765, [switch]$Standalone, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
if (-not $Standalone) {
    & (Join-Path $PSScriptRoot 'start.ps1') -Port $Port -Platform xhs -NoBrowser:$NoBrowser
    return
}
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\load_workbench_env.ps1')
Import-WorkbenchEnvironment -Path (Join-Path $PSScriptRoot '.env')
$xhsPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $xhsPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
& $xhsPython -m pip install -r requirements-xhs.txt
if ($LASTEXITCODE -ne 0) { throw 'Xiaohongshu dependency installation failed.' }
if (-not $env:XHS_BROWSER_EXECUTABLE) {
    & $xhsPython -m playwright install chromium
    if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed.' }
}
Write-Host "Xiaohongshu workspace: http://127.0.0.1:$Port/xhs"
& $xhsPython -m uvicorn app.xhs.server:create_app --factory --host 127.0.0.1 --port $Port --no-access-log
