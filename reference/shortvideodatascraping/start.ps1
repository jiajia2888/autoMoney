param(
    [ValidateRange(1, 65535)][int]$Port = 8765,
    [ValidateSet('channels', 'xhs', 'douyin', 'kuaishou', 'bilibili')][string]$Platform = 'channels',
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\load_workbench_env.ps1')
Import-WorkbenchEnvironment -Path (Join-Path $PSScriptRoot '.env')
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$workspacePath = if ($Platform -eq 'channels') { '/' } else { "/$Platform" }
$workspaceUrl = "http://127.0.0.1:$Port$workspacePath"

function Get-WorkbenchHealth {
    try { Invoke-RestMethod -Uri "http://127.0.0.1:$Port/healthz" -TimeoutSec 2 } catch { $null }
}

function Test-Workbench($Health) {
    $Health -and $Health.service -eq 'jiliu-workbench' -and $Health.mode -eq 'unified' -and $Health.platforms.Count -eq 5
}

if (Test-Workbench (Get-WorkbenchHealth)) {
    Write-Host "Using running workbench: $workspaceUrl"
    if (-not $NoBrowser) { Start-Process $workspaceUrl }
    return
}

# Prevent two shortcuts from installing/starting the same workbench at once.
$launchMutex = New-Object System.Threading.Mutex($false, "Local\JiliuWorkbench-$Port")
$ownsMutex = $false
try {
    try { $ownsMutex = $launchMutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $ownsMutex = $true }
    if (-not $ownsMutex) {
        Write-Host "Workbench is already starting or running on port $Port."
        return
    }
    if (Test-Workbench (Get-WorkbenchHealth)) {
        if (-not $NoBrowser) { Start-Process $workspaceUrl }
        return
    }
    if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
        throw "Port $Port is occupied by another or outdated service. Stop it or choose -Port."
    }
    if (-not (Test-Path -LiteralPath $pythonPath)) {
        python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
    }
    # Also install on existing environments, so newly added platforms are usable.
    & $pythonPath -m pip install --disable-pip-version-check -q -r requirements-workbench.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }

    $chromePaths = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA) |
        Where-Object { $_ } | ForEach-Object { Join-Path $_ 'Google\Chrome\Application\chrome.exe' }
    $chromePath = $chromePaths | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    $needsChromium = $false
    foreach ($browserVariable in @('XHS_BROWSER_EXECUTABLE', 'DOUYIN_BROWSER_EXECUTABLE', 'KUAISHOU_BROWSER_EXECUTABLE')) {
        if (-not [Environment]::GetEnvironmentVariable($browserVariable, 'Process')) {
            if ($chromePath) { [Environment]::SetEnvironmentVariable($browserVariable, $chromePath, 'Process') }
            else { $needsChromium = $true }
        }
    }
    if ($needsChromium) {
        & $pythonPath -m playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed.' }
    }
    Write-Host "Workbench: $workspaceUrl"
    Write-Host 'Platforms: / (WeChat), /xhs, /douyin, /kuaishou, /bilibili'
    $logDirectory = if ($env:CHANNELS_DATA_DIR) { $env:CHANNELS_DATA_DIR } else { Join-Path $PSScriptRoot 'data' }
    New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
    $logDirectory = (Resolve-Path -LiteralPath $logDirectory).Path
    $stdoutPath = Join-Path $logDirectory 'workbench.stdout.log'
    $stderrPath = Join-Path $logDirectory 'workbench.stderr.log'
    $server = Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1', '--port', "$Port", '--no-access-log') -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath -PassThru
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if (Test-Workbench (Get-WorkbenchHealth)) { $ready = $true; break }
        if ($server.HasExited) { break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw "Workbench did not become ready. See $stderrPath" }
    $serverPid = (Get-NetTCPConnection -State Listen -LocalPort $Port).OwningProcess | Select-Object -First 1
    Set-Content -LiteralPath (Join-Path $logDirectory 'server.pid') -Value $serverPid
    Write-Host "Ready: $workspaceUrl"
    if (-not $NoBrowser) { Start-Process $workspaceUrl }
} finally {
    if ($ownsMutex) { $launchMutex.ReleaseMutex() }
    $launchMutex.Dispose()
}

