# Run manually from PowerShell after reviewing the workspace build.
# Updates only the workspace listener on 9011; leaves the installed 9010 service alone.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$backendDir = Join-Path $projectRoot 'HzTechGoBackService'
$currentBinary = Join-Path $backendDir 'bin\autoMoney.exe'
$nextBinary = Join-Path $backendDir 'bin\autoMoney-search-cart.exe'
$backupBinary = Join-Path $projectRoot '.local\autoMoney-before-search-cart.exe'
$config = Get-Content -LiteralPath (Join-Path $backendDir 'config.json') -Raw | ConvertFrom-Json
if ($config.address -notmatch ':9011$') { throw 'Expected the workspace port 9011.' }
if (!(Test-Path -LiteralPath $nextBinary)) { throw 'The reviewed search-cart build is missing.' }
$status = Invoke-RestMethod 'http://127.0.0.1:9011/api/v1/status' -TimeoutSec 5
if ($status.data.busy) { throw 'A monitor job is running. Wait for it to finish before updating.' }
$tasks = Invoke-RestMethod 'http://127.0.0.1:9011/api/v1/wechat/search/tasks' -TimeoutSec 5
if (@($tasks.data | Where-Object { $_.state -in @('queued', 'running') }).Count) { throw 'A search job is running.' }
$pools = Invoke-RestMethod 'http://127.0.0.1:9011/api/v1/keyword-pools' -TimeoutSec 5
if (@($pools.data | Where-Object { $_.state -in @('queued', 'running') }).Count) { throw 'A keyword pool job is running.' }
$listener = Get-NetTCPConnection -LocalPort 9011 -State Listen -ErrorAction Stop
$workspaceProcess = Get-Process -Id $listener.OwningProcess
if ($workspaceProcess.Path -ne $currentBinary) { throw 'Unexpected process owns port 9011.' }
Copy-Item -LiteralPath $currentBinary -Destination $backupBinary
Set-Content -LiteralPath (Join-Path $projectRoot '.local\service.pid') -Value $workspaceProcess.Id
& (Join-Path $PSScriptRoot 'windows_service.ps1') -Action Stop
try {
    Copy-Item -LiteralPath $nextBinary -Destination $currentBinary
    & (Join-Path $PSScriptRoot 'windows_service.ps1') -Action Start
} catch {
    $updateError = $_
    # If startup failed, restore the previous workspace program.
    & (Join-Path $PSScriptRoot 'windows_service.ps1') -Action Stop
    Copy-Item -LiteralPath $backupBinary -Destination $currentBinary
    & (Join-Path $PSScriptRoot 'windows_service.ps1') -Action Start
    throw $updateError
}
Write-Output 'Search cart update ready at http://127.0.0.1:9011 . Refresh your browser.'
