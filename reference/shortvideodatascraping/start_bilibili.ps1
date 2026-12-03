param([int]$Port = 8765, [switch]$Standalone, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
if (-not $Standalone) {
    & (Join-Path $PSScriptRoot 'start.ps1') -Port $Port -Platform bilibili -NoBrowser:$NoBrowser
    return
}
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\load_workbench_env.ps1')
Import-WorkbenchEnvironment -Path (Join-Path $PSScriptRoot '.env')
$biliPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $biliPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
& $biliPython -m pip install -r requirements-bilibili.txt
if ($LASTEXITCODE -ne 0) { throw 'Bilibili dependency installation failed.' }
Write-Host "Bilibili workspace: http://127.0.0.1:$Port/bilibili"
& $biliPython -m uvicorn app.bilibili.server:create_app --factory --host 127.0.0.1 --port $Port --no-access-log
