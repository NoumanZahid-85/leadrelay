param([string]$TestRoot)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
if (-not $TestRoot) { $TestRoot = Join-Path $projectRoot ('.local/test-runs/' + [guid]::NewGuid().ToString('N')) }
New-Item -ItemType Directory -Path $TestRoot -Force | Out-Null
$env:UV_CACHE_DIR = Join-Path $projectRoot '.local/uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $projectRoot '.local/python'
$env:UV_PYTHON_DOWNLOADS = 'never'
Push-Location $projectRoot
try {
    uv run --locked --project backend ruff check backend/app backend/migrations tests scripts/build-workflows.py scripts/recover.py
    if ($LASTEXITCODE -ne 0) { throw 'Lint failed' }
    uv run --locked --project backend pytest tests -q --basetemp (Join-Path $TestRoot 'tmp') -o "cache_dir=$(Join-Path $TestRoot 'cache')"
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
} finally {
    Pop-Location
}
