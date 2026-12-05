param(
    [ValidateSet('Prepare', 'Start', 'Status', 'Stop')]
    [string]$Action = 'Status'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$bridgeDir = Join-Path $projectRoot '.local\wx-bridge'
$binary = Join-Path $bridgeDir 'wx_channel_v5.7.14.exe'
$pidFile = Join-Path $bridgeDir 'bridge.pid'
$tokenFile = Join-Path $bridgeDir 'token'
$configFile = Join-Path $bridgeDir 'config.yaml'
$expectedHash = '39c9e27b29a48eef5ead2f0f016772b9e3149c2eff7affc4aac1734ef3e27e6d'
$releaseURL = 'https://github.com/nobiyou/wx_channel/releases/download/v5.7.14/wx_channel_v5.7.14.exe'

function Assert-VerifiedBinary {
    if (!(Test-Path -LiteralPath $binary)) { throw "Missing $binary. Run -Action Prepare first." }
    $actual = (Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $expectedHash) { throw 'Bridge checksum mismatch. The executable will not be started.' }
}

function Get-BridgeProcess {
    if (Test-Path -LiteralPath $pidFile) {
        $bridgePid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
        $process = Get-Process -Id $bridgePid -ErrorAction SilentlyContinue
        if ($process -and $process.Path -eq $binary) { return $process }
    }
}

switch ($Action) {
    'Prepare' {
        New-Item -ItemType Directory -Force $bridgeDir | Out-Null
        if (!(Test-Path -LiteralPath $binary) -or (Get-FileHash -LiteralPath $binary).Hash.ToLowerInvariant() -ne $expectedHash) {
            $partial = Join-Path $bridgeDir 'wx_channel.download'
            & curl.exe -fL --connect-timeout 15 --max-time 180 -o $partial $releaseURL
            if ($LASTEXITCODE -ne 0) { throw "Download failed. Download the pinned release manually to $binary and rerun Prepare." }
            if ((Get-FileHash -LiteralPath $partial).Hash.ToLowerInvariant() -ne $expectedHash) {
                throw 'Downloaded file checksum mismatch. Nothing was installed or started.'
            }
            Move-Item -LiteralPath $partial -Destination $binary -Force
        }
        Assert-VerifiedBinary
        if (!(Test-Path -LiteralPath $tokenFile)) {
            $randomBytes = New-Object byte[] 32
            $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
            try { $rng.GetBytes($randomBytes) } finally { $rng.Dispose() }
            [IO.File]::WriteAllText($tokenFile, [Convert]::ToBase64String($randomBytes), [Text.UTF8Encoding]::new($false))
        }
        if (!(Test-Path -LiteralPath $configFile)) {
            # No cloud connection, auto-download, radar or page snapshot collection.
            $config = "port: 2025`ncloud_enabled: false`nradar_enabled: false`nauto_open_channels: false`nsave_page_snapshot: false`nsave_page_js: false`nshow_log_button: false`nenable_log_interception: false`ndownload_dir: downloads`nlog_file: logs/wx_channel.log`n"
            [IO.File]::WriteAllText($configFile, $config, [Text.UTF8Encoding]::new($false))
        }
        Write-Output 'Verified bridge prepared. No executable started and no certificate or proxy changed.'
    }
    'Start' {
        Assert-VerifiedBinary
        if (!(Test-Path -LiteralPath $tokenFile) -or !(Test-Path -LiteralPath $configFile)) { throw 'Run Prepare first.' }
        if (Get-BridgeProcess) { Write-Output 'Workspace bridge is already running.'; return }
        foreach ($port in @(2025, 2026)) {
            if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
                throw "Port $port is already in use. Existing bridge was not modified."
            }
        }
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        $principal = New-Object Security.Principal.WindowsPrincipal($identity)
        if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
            throw 'Start requires an administrator PowerShell. Upstream installs its SunnyNet proxy root certificate and connects to desktop WeChat. See docs/wechat-keyword-search.md before starting.'
        }
        $previousToken = $env:WX_CHANNEL_TOKEN
        try {
            $env:WX_CHANNEL_TOKEN = [IO.File]::ReadAllText($tokenFile).Trim()
            $process = Start-Process -FilePath $binary -ArgumentList @('--config', ('"' + $configFile + '"')) `
                -WorkingDirectory $bridgeDir -WindowStyle Hidden -PassThru `
                -RedirectStandardOutput (Join-Path $bridgeDir 'stdout.log') `
                -RedirectStandardError (Join-Path $bridgeDir 'stderr.log')
            Set-Content -LiteralPath $pidFile -Value $process.Id
            Write-Output "Bridge started (PID $($process.Id)). Open ONE desktop WeChat Channels window, then refresh it."
        } finally { $env:WX_CHANNEL_TOKEN = $previousToken }
    }
    'Status' {
        $headers = @{}
        if (Test-Path -LiteralPath $tokenFile) { $headers['X-Local-Auth'] = [IO.File]::ReadAllText($tokenFile).Trim() }
        try {
            $response = Invoke-RestMethod 'http://127.0.0.1:2026/api/channels/status' -Headers $headers -TimeoutSec 5
            # Do not print the raw response (may contain page/session metadata).
            $state = $response
            for ($depth = 0; $depth -lt 7 -and $state.data; $depth++) { $state = $state.data }
            Write-Output ('Bridge API online: clients={0}, search_ready={1}, profile_ready={2}' -f `
                $state.clients, $state.search_ready_clients, $state.profile_ready_clients)
        } catch { Write-Output 'Bridge is offline or authorization failed. No search verified.'; exit 1 }
    }
    'Stop' {
        $process = Get-BridgeProcess
        if ($process) { Stop-Process -Id $process.Id }
        Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
        Write-Output 'Workspace bridge process stopped. The installed certificate was not removed.'
    }
}
