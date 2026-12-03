# Read literal application settings without executing or expanding file contents.
function Import-WorkbenchEnvironment {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return }
    $lineNumber = 0
    foreach ($line in [IO.File]::ReadAllLines($Path, [Text.Encoding]::UTF8)) {
        $lineNumber++
        $entry = $line.Trim()
        if (-not $entry -or $entry.StartsWith('#')) { continue }
        if ($entry -notmatch '^(?<key>[A-Za-z_][A-Za-z0-9_]*)\s*=(?<value>.*)$') {
            throw "Invalid setting at ${Path}:$lineNumber. Expected KEY=VALUE."
        }
        $settingName = $Matches['key']
        $settingValue = $Matches['value'].Trim()
        # Keep system and shell settings outside the application's configuration.
        if ($settingName -notmatch '^(DATABASE_URL|(?:CHANNELS|XHS|DOUYIN|KUAISHOU|BILIBILI)_[A-Z0-9_]+)$') {
            throw "Unsupported application setting at ${Path}:$lineNumber."
        }
        if ($settingValue.StartsWith('"') -or $settingValue.StartsWith("'")) {
            if ($settingValue.Length -lt 2 -or $settingValue[-1] -ne $settingValue[0]) {
                throw "Unclosed setting quote at ${Path}:$lineNumber."
            }
            $settingValue = $settingValue.Substring(1, $settingValue.Length - 2)
        }
        # Explicit values supplied by the caller take precedence over .env.
        if ($null -eq [Environment]::GetEnvironmentVariable($settingName, 'Process')) {
            [Environment]::SetEnvironmentVariable($settingName, $settingValue, 'Process')
        }
    }
}
