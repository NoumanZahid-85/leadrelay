param([switch]$Install)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$env:npm_config_cache = Join-Path $projectRoot '.local/npm-cache'
Push-Location (Join-Path $projectRoot 'dashboard')
try {
    if ($Install -or -not (Test-Path -LiteralPath 'node_modules')) {
        npm.cmd ci --no-fund --no-audit
        if ($LASTEXITCODE -ne 0) { throw 'Dashboard dependency installation failed' }
    }
    npm.cmd run dev
    if ($LASTEXITCODE -ne 0) { throw 'Dashboard exited with an error' }
} finally {
    Pop-Location
}
