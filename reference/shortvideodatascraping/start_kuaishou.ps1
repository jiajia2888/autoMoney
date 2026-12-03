param([int]$Port = 8765, [switch]$Standalone, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
if (-not $Standalone) {
    & (Join-Path $PSScriptRoot 'start.ps1') -Port $Port -Platform kuaishou -NoBrowser:$NoBrowser
    return
}
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\load_workbench_env.ps1')
Import-WorkbenchEnvironment -Path (Join-Path $PSScriptRoot '.env')
$kuaishouPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $kuaishouPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
& $kuaishouPython -m pip install -r requirements-kuaishou.txt
if ($LASTEXITCODE -ne 0) { throw 'Kuaishou dependency installation failed.' }
if (-not $env:KUAISHOU_BROWSER_EXECUTABLE) {
    & $kuaishouPython -m playwright install chromium
    if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed.' }
}
Write-Host "Kuaishou workspace: http://127.0.0.1:$Port/kuaishou"
& $kuaishouPython -m uvicorn app.kuaishou.server:create_app --factory --host 127.0.0.1 --port $Port --no-access-log
