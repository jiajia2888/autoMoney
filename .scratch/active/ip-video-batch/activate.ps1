$ErrorActionPreference = 'Stop'
$ipRoot = 'D:\autoMoney'
$ipBackend = Join-Path $ipRoot 'HzTechGoBackService'
$ipBinary = Join-Path $ipBackend 'bin\autoMoney.exe'
$ipNext = Join-Path $ipBackend 'bin\autoMoney-ip-stable.exe'
$ipBackup = Join-Path $ipRoot ('.local\autoMoney-before-ip-stable-' + (Get-Date -Format yyyyMMdd-HHmmss) + '.exe')
$ipStatus = Invoke-RestMethod 'http://127.0.0.1:9011/api/v1/status'
if ($ipStatus.data.busy) { throw 'Monitor is busy' }
foreach ($ipRoute in @('wechat/search/tasks','keyword-pools','local-ai/video/jobs')) {
    $ipRows = (Invoke-RestMethod ('http://127.0.0.1:9011/api/v1/'+$ipRoute)).data
    foreach ($ipRow in $ipRows) {
        $ipState = if ($ipRoute -eq 'local-ai/video/jobs') { $ipRow.job.state } else { $ipRow.state }
        if ($ipState -in @('queued','running')) { throw ('Active task in '+$ipRoute) }
    }
}
$ipListener = Get-NetTCPConnection -LocalPort 9011 -State Listen
$ipProcess = Get-Process -Id $ipListener.OwningProcess
if ($ipProcess.Path -ne $ipBinary) { throw 'Unexpected listener' }
if (!(Test-Path -LiteralPath $ipNext)) { throw 'Build missing' }
Copy-Item -LiteralPath $ipBinary -Destination $ipBackup
Set-Content -LiteralPath (Join-Path $ipRoot '.local\service.pid') -Value $ipProcess.Id
& (Join-Path $ipRoot 'scripts\windows_service.ps1') -Action Stop
Wait-Process -Id $ipProcess.Id -Timeout 20 -ErrorAction SilentlyContinue
try {
    Copy-Item -LiteralPath $ipNext -Destination $ipBinary
    & (Join-Path $ipRoot 'scripts\windows_service.ps1') -Action Start
} catch {
    $ipFailure = $_
    & (Join-Path $ipRoot 'scripts\windows_service.ps1') -Action Stop
    Copy-Item -LiteralPath $ipBackup -Destination $ipBinary
    & (Join-Path $ipRoot 'scripts\windows_service.ps1') -Action Start
    throw $ipFailure
}
Write-Output ('Active on 9011; backup: '+$ipBackup)
