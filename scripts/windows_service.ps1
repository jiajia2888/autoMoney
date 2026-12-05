param(
    [ValidateSet('Start', 'Stop', 'Status', 'InstallAutostart', 'UninstallAutostart')]
    [string]$Action = 'Start'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$backendDir = Join-Path $projectRoot 'HzTechGoBackService'
$binary = Join-Path $backendDir 'bin\autoMoney.exe'
$localDir = Join-Path $projectRoot '.local'
$pidFile = Join-Path $localDir 'service.pid'
$shortcut = Join-Path ([Environment]::GetFolderPath('Startup')) 'autoMoney-workspace.lnk'

function Get-ServiceProcess {
    if (Test-Path -LiteralPath $pidFile) {
        $servicePid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
        $serviceProcess = Get-Process -Id $servicePid -ErrorAction SilentlyContinue
        if ($serviceProcess -and $serviceProcess.Path -eq $binary) {
            return $serviceProcess
        }
    }
}

switch ($Action) {
    'Start' {
        if (Get-ServiceProcess) { Write-Output 'autoMoney is already running.'; return }
        if (!(Test-Path -LiteralPath $binary)) { throw "Build the service first: $binary" }
        $config = Get-Content (Join-Path $backendDir 'config.json') -Raw | ConvertFrom-Json
        $port = [int]($config.address.Split(':')[-1])
        if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
            throw "Port $port is already in use."
        }
        New-Item -ItemType Directory -Force (Join-Path $localDir 'logs') | Out-Null
        $serviceProcess = Start-Process -FilePath $binary -WorkingDirectory $backendDir -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $localDir 'logs\service.out.log') `
            -RedirectStandardError (Join-Path $localDir 'logs\service.err.log')
        Set-Content -LiteralPath $pidFile -Value $serviceProcess.Id
        for ($attempt = 0; $attempt -lt 20; $attempt++) {
            Start-Sleep -Milliseconds 500
            if ($serviceProcess.HasExited) { throw 'Service exited; check .local\logs\service.err.log.' }
            try {
                $health = Invoke-RestMethod "http://$($config.address)/healthz" -TimeoutSec 2
                if ($health.code -eq 0) { Write-Output "autoMoney running: http://$($config.address) (PID $($serviceProcess.Id))"; return }
            } catch { }
        }
        throw 'Service did not become healthy; check .local\logs.'
    }
    'Stop' {
        $serviceProcess = Get-ServiceProcess
        if ($serviceProcess) { Stop-Process -Id $serviceProcess.Id }
        Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
        Write-Output 'autoMoney stopped.'
    }
    'Status' {
        $serviceProcess = Get-ServiceProcess
        if ($serviceProcess) { Write-Output "Running (PID $($serviceProcess.Id))" } else { Write-Output 'Stopped' }
    }
    'InstallAutostart' {
        $shell = New-Object -ComObject WScript.Shell
        $link = $shell.CreateShortcut($shortcut)
        $link.TargetPath = Join-Path $PSHOME 'powershell.exe'
        $link.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`" -Action Start"
        $link.WorkingDirectory = $projectRoot
        $link.WindowStyle = 7
        $link.Save()
        Write-Output "Login startup installed: $shortcut"
    }
    'UninstallAutostart' {
        Remove-Item -LiteralPath $shortcut -Force -ErrorAction SilentlyContinue
        Write-Output 'Login startup removed.'
    }
}
