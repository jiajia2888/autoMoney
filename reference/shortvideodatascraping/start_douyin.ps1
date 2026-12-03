param([int]$Port = 8765, [switch]$Standalone, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
if (-not $Standalone) {
    & (Join-Path $PSScriptRoot 'start.ps1') -Port $Port -Platform douyin -NoBrowser:$NoBrowser
    return
}
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\load_workbench_env.ps1')
Import-WorkbenchEnvironment -Path (Join-Path $PSScriptRoot '.env')
$douyinPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $douyinPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
& $douyinPython -m pip install -r requirements-douyin.txt
if ($LASTEXITCODE -ne 0) { throw 'Douyin dependency installation failed.' }
if (-not $env:DOUYIN_BROWSER_EXECUTABLE) {
    $douyinChrome = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
    if (Test-Path -LiteralPath $douyinChrome) { $env:DOUYIN_BROWSER_EXECUTABLE = $douyinChrome }
    else {
        & $douyinPython -m playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed.' }
    }
}
Write-Host "Douyin workspace: http://127.0.0.1:$Port/douyin"
& $douyinPython -m uvicorn app.douyin.server:create_app --factory --host 127.0.0.1 --port $Port --no-access-log
