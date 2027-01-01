param([switch]$MigrateOnly)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$env:UV_CACHE_DIR = Join-Path $projectRoot '.local/uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $projectRoot '.local/python'
$env:UV_PYTHON_DOWNLOADS = 'never'
$envPath = Join-Path $projectRoot 'backend/.env'
if (-not (Test-Path -LiteralPath $envPath)) {
    # These keys authenticate application calls; they are unrelated to the n8n login.
    function New-SigningKey {
        $bytes = New-Object byte[] 32
        $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $random.GetBytes($bytes) } finally { $random.Dispose() }
        return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
    }
    $internalKey = New-SigningKey
    $outboundKey = New-SigningKey
    $content = "DATABASE_URL=sqlite:///./leadrelay.db`nINTERNAL_SIGNING_KEY=$internalKey`nN8N_SIGNING_KEY=$outboundKey`nN8N_INGEST_URL=`nALLOWED_ORIGIN=http://127.0.0.1:5173`nCRM_MODE=mock`nMESSAGING_MODE=mock`n"
    [System.IO.File]::WriteAllText($envPath, $content)
    Write-Host 'Generated application keys in ignored backend/.env (values hidden).'
}
Push-Location (Join-Path $projectRoot 'backend')
try {
    uv run --locked alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
    if (-not $MigrateOnly) {
        uv run --locked uvicorn app.main:application --factory --host 127.0.0.1 --port 8000
        if ($LASTEXITCODE -ne 0) { throw 'API exited with an error' }
    }
} finally {
    Pop-Location
}
