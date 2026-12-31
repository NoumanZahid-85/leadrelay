param([switch]$Install)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$env:npm_config_cache = Join-Path $projectRoot '.local/npm-cache'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $projectRoot '.local/playwright-browsers'
& (Join-Path $PSScriptRoot 'test.ps1')
Push-Location (Join-Path $projectRoot 'dashboard')
try {
    if ($Install -or -not (Test-Path -LiteralPath 'node_modules')) {
        npm.cmd ci --no-fund --no-audit
        if ($LASTEXITCODE -ne 0) { throw 'Dashboard dependency installation failed' }
        npm.cmd exec -- playwright install chromium webkit
        if ($LASTEXITCODE -ne 0) { throw 'WebKit browser installation failed' }
    }
    npm.cmd run format:check
    if ($LASTEXITCODE -ne 0) { throw 'Run npm.cmd run format in dashboard to format changes' }
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'Dashboard build failed' }
    npm.cmd test -- --reporter=list
    if ($LASTEXITCODE -ne 0) { throw 'Dashboard browser checks failed' }
} finally {
    Pop-Location
}
