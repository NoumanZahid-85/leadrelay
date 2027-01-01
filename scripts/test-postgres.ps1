param([string]$PostgresBin = 'C:/Program Files/PostgreSQL/18/bin')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$runRoot = Join-Path $projectRoot ('.local/pg-rehearsal/' + [guid]::NewGuid().ToString('N'))
$dataPath = Join-Path $runRoot 'data'
$passwordPath = Join-Path $runRoot 'password.txt'
$logPath = Join-Path $runRoot 'postgres.log'
if (-not (Test-Path -LiteralPath (Join-Path $PostgresBin 'initdb.exe'))) {
    throw 'PostgreSQL binaries missing. Pass -PostgresBin with your installation bin directory.'
}
$priorUrl = $env:LEADRELAY_TEST_DATABASE_URL
$started = $false
New-Item -ItemType Directory -Path $runRoot -Force | Out-Null
$password = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
[IO.File]::WriteAllText($passwordPath, $password)
# Bind to loopback on an ephemeral port; never touch the installed PostgreSQL service.
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$listener.Start()
$port = $listener.LocalEndpoint.Port
$listener.Stop()
# Invoke pg_ctl directly without a PowerShell output pipeline. Server children
# can retain redirected pipe handles after the pg_ctl process exits on Windows.
function Invoke-PgCtl([string]$Arguments, [string]$Label) {
    $startInfo = New-Object Diagnostics.ProcessStartInfo
    $startInfo.FileName = Join-Path $PostgresBin 'pg_ctl.exe'
    $startInfo.Arguments = $Arguments
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $process = New-Object Diagnostics.Process
    $process.StartInfo = $startInfo
    try {
        [void]$process.Start()
        # Wait only for pg_ctl; Start-Process -Wait also waits for the server.
        $process.WaitForExit()
        if ($process.ExitCode -ne 0) { throw "PostgreSQL $Label failed; inspect the local rehearsal logs" }
    } finally { $process.Dispose() }
}
try {
    & (Join-Path $PostgresBin 'initdb.exe') -D $dataPath -U leadrelay_test --auth=scram-sha-256 --pwfile=$passwordPath --encoding=UTF8 --locale=C | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Disposable PostgreSQL initialization failed' }
    $serverOptions = "-h 127.0.0.1 -p $port -c max_connections=20"
    $started = $true # Attempt cleanup even if startup partially succeeds.
    Invoke-PgCtl "-D `"$dataPath`" -l `"$logPath`" -o `"$serverOptions`" -w start" 'start'
    $env:LEADRELAY_TEST_DATABASE_URL = "postgresql+psycopg://leadrelay_test:${password}@127.0.0.1:${port}/postgres"
    Write-Host 'Running backend tests against isolated PostgreSQL (credentials hidden).'
    & (Join-Path $PSScriptRoot 'test.ps1') -TestRoot (Join-Path $runRoot 'tests')
} finally {
    $env:LEADRELAY_TEST_DATABASE_URL = $priorUrl
    if ($started) {
        Invoke-PgCtl "-D `"$dataPath`" -m fast -w stop" 'stop'
    }
    Remove-Item -LiteralPath $passwordPath -Force -ErrorAction SilentlyContinue
}
