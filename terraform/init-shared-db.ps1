<#
.SYNOPSIS
Creates the least-privilege n8n role and prepares the n8n database over SSH.

.DESCRIPTION
The PostgreSQL firewall allows only the shared VM's static public IP, so this
script runs psql on the VM through SSH. Admin credentials come from
terraform/.secrets/postgres-admin.json (written by terraform apply, gitignored)
and the generated n8n application password is kept only in
terraform/.secrets/n8n-db-app.json (gitignored). No secret is printed.

Run after `terraform apply review.tfplan` from the terraform directory:
    .\init-shared-db.ps1
#>
[CmdletBinding()]
param(
    [string]$VmIp,
    [string]$AdminUser = 'nouman',
    [string]$SshKeyPath = (Join-Path $HOME '.ssh\leadrelay_n8n_ed25519'),
    [int]$WaitSeconds = 420
)

$ErrorActionPreference = 'Stop'
$tfDir = $PSScriptRoot
$secretsDir = Join-Path $tfDir '.secrets'
$adminFile = Join-Path $secretsDir 'postgres-admin.json'
$appFile = Join-Path $secretsDir 'n8n-db-app.json'
$knownHosts = Join-Path $HOME '.ssh\leadrelay_n8n_known_hosts'

if (-not (Test-Path $adminFile)) { throw "Missing $adminFile. Run terraform apply first." }
if (-not (Test-Path $SshKeyPath)) { throw "Missing SSH private key: $SshKeyPath" }
$admin = Get-Content $adminFile -Raw | ConvertFrom-Json

if (-not $VmIp) {
    Push-Location $tfDir
    try {
        $VmIp = (& terraform output -raw shared_vm_public_ip).Trim()
    } finally {
        Pop-Location
    }
}
if (-not $VmIp) { throw 'Could not read shared_vm_public_ip from Terraform outputs.' }

function New-AlphaNumPassword {
    param([int]$Length = 40)
    $chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
    $bytes = New-Object byte[] ($Length * 2)
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $sb = New-Object System.Text.StringBuilder
    foreach ($b in $bytes) {
        if ($sb.Length -ge $Length) { break }
        if ($b -lt 248) { [void]$sb.Append($chars[$b % $chars.Length]) }
    }
    return $sb.ToString()
}

if (Test-Path $appFile) {
    $app = Get-Content $appFile -Raw | ConvertFrom-Json
} else {
    $app = [pscustomobject]@{
        host          = $admin.host
        port          = $admin.port
        database      = $admin.database
        role          = $admin.app_role
        password      = (New-AlphaNumPassword -Length 40)
        sslmode       = 'verify-full'
        ssl_root_cert = '/usr/local/share/ca-certificates/azure-postgres-root.crt'
    }
}

$sshArgs = @(
    '-i', $SshKeyPath,
    '-o', 'BatchMode=yes',
    '-o', 'ConnectTimeout=8',
    '-o', 'StrictHostKeyChecking=accept-new',
    '-o', "UserKnownHostsFile=$knownHosts"
)

Write-Host "Waiting for SSH, cloud-init and cloudflared bootstrap on $VmIp (up to $WaitSeconds s) ..."
$deadline = (Get-Date).AddSeconds($WaitSeconds)
while ($true) {
    $probe = & ssh @sshArgs "$AdminUser@$VmIp" 'test -f /var/lib/n8n-bootstrap-complete && command -v psql >/dev/null 2>&1 && command -v docker >/dev/null 2>&1 && command -v cloudflared >/dev/null 2>&1 && echo READY' 2>$null
    if ($LASTEXITCODE -eq 0 -and ($probe -match 'READY')) { break }
    if ((Get-Date) -gt $deadline) {
        throw "VM bootstrap not complete after $WaitSeconds s. Inspect with: ssh -i `"$SshKeyPath`" $AdminUser@$VmIp 'cloud-init status --long; sudo tail -n 60 /var/log/cloud-init-output.log'"
    }
    Start-Sleep -Seconds 10
}
Write-Host 'VM bootstrap is ready.'

$sqlTemplate = @'
set -euo pipefail
export PGPASSWORD='__ADMIN_PASSWORD__'
psql "host=__HOST__ port=__PORT__ dbname=postgres user=__ADMIN_USER__ sslmode=verify-full sslrootcert=__SSL_ROOT_CERT__" -v ON_ERROR_STOP=1 <<'SQL'
DO $do$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '__ROLE__') THEN
    CREATE ROLE __ROLE__ LOGIN PASSWORD '__ROLE_PASSWORD__';
  END IF;
END
$do$;
ALTER ROLE __ROLE__ WITH LOGIN PASSWORD '__ROLE_PASSWORD__' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT __ROLE__ TO __ADMIN_USER__;
SELECT 'CREATE DATABASE __DB__ OWNER __ROLE__'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '__DB__')\gexec
ALTER DATABASE __DB__ OWNER TO __ROLE__;
REVOKE ALL ON DATABASE __DB__ FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE __DB__ TO __ROLE__;
\connect __DB__
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO __ROLE__;
GRANT ALL ON SCHEMA public TO __ROLE__;
SQL
unset PGPASSWORD
echo DB_INIT_OK
'@

$sqlScript = $sqlTemplate.Replace('__ADMIN_PASSWORD__', $admin.admin_password)
$sqlScript = $sqlScript.Replace('__ADMIN_USER__', $admin.admin_username)
$sqlScript = $sqlScript.Replace('__HOST__', $admin.host)
$sqlScript = $sqlScript.Replace('__PORT__', [string]$admin.port)
$sqlScript = $sqlScript.Replace('__SSL_ROOT_CERT__', '/usr/local/share/ca-certificates/azure-postgres-root.crt')
$sqlScript = $sqlScript.Replace('__ROLE_PASSWORD__', $app.password)
$sqlScript = $sqlScript.Replace('__ROLE__', $app.role)
$sqlScript = $sqlScript.Replace('__DB__', $app.database)
$sqlScript = $sqlScript -replace "`r`n", "`n"

$output = $sqlScript | & ssh @sshArgs "$AdminUser@$VmIp" 'bash -s' 2>&1
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0 -or (($output -join "`n") -notmatch 'DB_INIT_OK')) {
    $safeOut = ($output | ForEach-Object { "$_" -replace [regex]::Escape($admin.admin_password), '***' -replace [regex]::Escape($app.password), '***' }) -join "`n"
    throw "Database initialization failed (exit $exitCode):`n$safeOut"
}

if (-not (Test-Path $appFile)) {
    $app | ConvertTo-Json | Set-Content -Path $appFile -Encoding ascii
}

Write-Host 'Database initialization complete.'
Write-Host "  PostgreSQL host : $($app.host)"
Write-Host "  Database        : $($app.database) (owner: $($app.role))"
Write-Host "  App role        : $($app.role) (LOGIN, no superuser/createdb/createrole)"
Write-Host "  App credentials : $appFile (gitignored, not printed)"


