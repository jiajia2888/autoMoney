param([ValidateSet('Start','Status')][string]$Action = 'Start')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$runtime = Join-Path $projectRoot '.local\local-ai'
$url = 'http://127.0.0.1:8188'
function Test-Comfy {
    try {
        $reply = Invoke-RestMethod "$url/system_stats" -TimeoutSec 2
        return $null -ne $reply.system
    } catch { return $false }
}
if (Test-Comfy) { Write-Output "ComfyUI ready: $url"; return }
if ($Action -eq 'Status') { Write-Output "ComfyUI is not ready: $url"; return }
if (Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 8188 is occupied by a service that did not pass the ComfyUI health check.'
}
foreach ($part in @('logs','input','output','temp','user','previews','cache')) {
    New-Item -ItemType Directory -Force (Join-Path $runtime $part) | Out-Null
}
# Existing model installation is read only. All runtime files stay in this repo.
$wslRuntime = '/mnt/' + $runtime.Substring(0,1).ToLower() + $runtime.Substring(2).Replace('\','/')
if ($wslRuntime -notmatch '^/mnt/[a-z]/[A-Za-z0-9_./-]+$') {
    throw 'The runtime path contains unsupported shell characters.'
}
$launch = @"
set -eu
cd /mnt/d/AI/ComfyUI
export PYTHONDONTWRITEBYTECODE=1
export XDG_CACHE_HOME=$wslRuntime/cache
export HF_HUB_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1
exec /home/edy/miniconda3/envs/comfyui/bin/python -B main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --disable-partner-nodes --disable-dynamic-vram --input-directory $wslRuntime/input --output-directory $wslRuntime/output --temp-directory $wslRuntime/temp --user-directory $wslRuntime/user --previews-directory $wslRuntime/previews
"@
$launchPath = Join-Path $runtime 'run-comfy.sh'
[IO.File]::WriteAllText($launchPath, $launch.Replace("`r`n","`n"), (New-Object Text.UTF8Encoding($false)))
$process = Start-Process -FilePath 'wsl.exe' -ArgumentList @('-d','Ubuntu-22.04','-u','edy','--','bash',"$wslRuntime/run-comfy.sh") -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime 'logs\comfy.out.log') -RedirectStandardError (Join-Path $runtime 'logs\comfy.err.log')
Set-Content -LiteralPath (Join-Path $runtime 'launcher.pid') -Value $process.Id
Write-Output "Starting ComfyUI: $url (launcher PID $($process.Id))"
Write-Output "Logs and generated files: $runtime"
