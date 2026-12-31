<#
.SYNOPSIS
Installs pinned n8n on the shared VM with root-only secrets and an optional Cloudflare Tunnel connector.

.DESCRIPTION
Requires init-shared-db.ps1 to have completed. Writes /etc/n8n/n8n.env and
/etc/n8n/runners.env (root-only, mode 600) over SSH, starts the pinned n8n
container bound to 127.0.0.1:5678 with a persistent /home/node/.n8n volume,
starts the matching external n8nio/runners sidecar for JavaScript and Python
Code nodes, and installs the cloudflared service when
terraform/.secrets/cloudflared-tunnel-token.txt exists. No secret is printed.

Run from the terraform directory:
    .\setup-n8n-vm.ps1
#>
[CmdletBinding()]
param(
    [string]$VmIp,
    [string]$AdminUser = 'nouman',
    [string]$SshKeyPath = (Join-Path $HOME '.ssh\leadrelay_n8n_ed25519'),
    [string]$N8nImage = 'docker.n8n.io/n8nio/n8n',
    [string]$N8nVersion = '3.7.7',
    [string]$PublicHostname = 'n8n.172-198-142-47.sslip.io',
    [int]$WaitSeconds = 180
)

$ErrorActionPreference = 'Stop'
$tfDir = $PSScriptRoot
$secretsDir = Join-Path $tfDir '.secrets'
$appFile = Join-Path $secretsDir 'n8n-db-app.json'
$encKeyFile = Join-Path $secretsDir 'n8n-encryption-key.txt'
$runnerAuthTokenFile = Join-Path $secretsDir 'n8n-runners-auth-token.txt'
$tunnelTokenFile = Join-Path $secretsDir 'cloudflared-tunnel-token.txt'
$knownHosts = Join-Path $HOME '.ssh\leadrelay_n8n_known_hosts'

if (-not (Test-Path $appFile)) { throw "Missing $appFile. Run .\init-shared-db.ps1 first." }
if (-not (Test-Path $SshKeyPath)) { throw "Missing SSH private key: $SshKeyPath" }
$app = Get-Content $appFile -Raw | ConvertFrom-Json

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
    param([int]$Length = 48)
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

if (Test-Path $encKeyFile) {
    $encryptionKey = (Get-Content $encKeyFile -Raw).Trim()
} else {
    $encryptionKey = New-AlphaNumPassword -Length 48
    Set-Content -Path $encKeyFile -Value $encryptionKey -Encoding ascii -NoNewline
}
if (-not $encryptionKey) { throw 'N8N encryption key is empty.' }

if (Test-Path $runnerAuthTokenFile) {
    $runnerAuthToken = (Get-Content $runnerAuthTokenFile -Raw).Trim()
} else {
    $runnerAuthToken = New-AlphaNumPassword -Length 48
    Set-Content -Path $runnerAuthTokenFile -Value $runnerAuthToken -Encoding ascii -NoNewline
}
if (-not $runnerAuthToken) { throw 'Task runner auth token is empty.' }

$tunnelToken = ''
if (Test-Path $tunnelTokenFile) {
    $tunnelToken = (Get-Content $tunnelTokenFile -Raw).Trim()
}

$envLines = @(
    'GENERIC_TIMEZONE=UTC'
    'TZ=UTC'
    'DB_TYPE=postgresdb'
    "DB_POSTGRESDB_HOST=$($app.host)"
    "DB_POSTGRESDB_PORT=$($app.port)"
    "DB_POSTGRESDB_DATABASE=$($app.database)"
    "DB_POSTGRESDB_USER=$($app.role)"
    "DB_POSTGRESDB_PASSWORD=$($app.password)"
    'DB_POSTGRESDB_SSL_ENABLED=true'
    'DB_POSTGRESDB_SSL_REJECT_UNAUTHORIZED=true'
    'DB_POSTGRESDB_SSL_CA_FILE=/etc/ssl/certs/azure-postgres-root.pem'
    'EXECUTIONS_DATA_PRUNE=true'
    'EXECUTIONS_DATA_MAX_AGE=168'
    'EXECUTIONS_DATA_PRUNE_MAX_COUNT=10000'
    'EXECUTIONS_DATA_SAVE_ON_SUCCESS=none'
    'N8N_DEFAULT_BINARY_DATA_MODE=filesystem'
    'N8N_PROXY_HOPS=1'
    "N8N_EDITOR_BASE_URL=https://$PublicHostname/"
    "N8N_WEBHOOK_URL=https://$PublicHostname/"
    "N8N_HOST=$PublicHostname"
    'N8N_PROTOCOL=https'
    'N8N_PORT=5678'
    "N8N_ENCRYPTION_KEY=$encryptionKey"
    'N8N_RUNNERS_MODE=external'
    "N8N_RUNNERS_AUTH_TOKEN=$runnerAuthToken"
    'N8N_RUNNERS_BROKER_LISTEN_ADDRESS=0.0.0.0'
    'N8N_RUNNERS_BROKER_PORT=5679'
)
$envContent = ($envLines -join "`n") + "`n"

$sshArgs = @(
    '-i', $SshKeyPath,
    '-o', 'BatchMode=yes',
    '-o', 'ConnectTimeout=8',
    '-o', 'StrictHostKeyChecking=accept-new',
    '-o', "UserKnownHostsFile=$knownHosts"
)

$remoteTemplate = @'
set -euo pipefail
umask 077
TUNNEL_TOKEN='__TUNNEL_TOKEN__'
RUNNER_AUTH_TOKEN='__RUNNER_AUTH_TOKEN__'

sudo install -d -m 0700 /etc/n8n
sudo tee /etc/n8n/n8n.env >/dev/null <<'N8N_ENV'
__ENV_CONTENT__
N8N_ENV
sudo chown root:root /etc/n8n/n8n.env
sudo chmod 0600 /etc/n8n/n8n.env

sudo tee /etc/n8n/runners.env >/dev/null <<RUNNERS_ENV
N8N_RUNNERS_AUTH_TOKEN=$RUNNER_AUTH_TOKEN
RUNNERS_ENV
sudo chown root:root /etc/n8n/runners.env
sudo chmod 0600 /etc/n8n/runners.env

sudo docker volume create n8n_data >/dev/null
sudo docker network inspect n8n_net >/dev/null 2>&1 || sudo docker network create n8n_net >/dev/null
sudo docker pull __N8N_IMAGE__:__N8N_VERSION__ >/dev/null
sudo docker rm -f n8n >/dev/null 2>&1 || true
sudo docker run -d --name n8n --restart unless-stopped \
  --network n8n_net \
  --env-file /etc/n8n/n8n.env \
  -v n8n_data:/home/node/.n8n \
  -v /etc/n8n/certs/azure-postgres-root.pem:/etc/ssl/certs/azure-postgres-root.pem:ro \
  -p 127.0.0.1:5678:5678 \
  __N8N_IMAGE__:__N8N_VERSION__ >/dev/null

for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 http://127.0.0.1:5678/healthz/readiness 2>/dev/null | grep -q '"status":"ok"'; then
    break
  fi
  sleep 2
done

sudo docker pull __RUNNERS_IMAGE__:__N8N_VERSION__ >/dev/null
sudo docker rm -f n8n-runners >/dev/null 2>&1 || true
sudo docker run -d --name n8n-runners --restart unless-stopped \
  --network n8n_net \
  --env-file /etc/n8n/runners.env \
  -e N8N_RUNNERS_TASK_BROKER_URI=http://n8n:5679 \
  __RUNNERS_IMAGE__:__N8N_VERSION__ >/dev/null

if [ -n "$TUNNEL_TOKEN" ]; then
  if ! systemctl cat cloudflared >/dev/null 2>&1; then
    sudo cloudflared --no-autoupdate service install "$TUNNEL_TOKEN" >/dev/null
  fi
  sudo systemctl enable --now cloudflared >/dev/null
fi

echo N8N_SETUP_OK
'@

$escapedToken = $tunnelToken.Replace("'", "'\''")
$escapedRunnerToken = $runnerAuthToken.Replace("'", "'\''")
$remoteScript = $remoteTemplate.Replace('__TUNNEL_TOKEN__', $escapedToken)
$remoteScript = $remoteScript.Replace('__RUNNER_AUTH_TOKEN__', $escapedRunnerToken)
$remoteScript = $remoteScript.Replace('__ENV_CONTENT__', $envContent.TrimEnd("`n"))
$remoteScript = $remoteScript.Replace('__N8N_IMAGE__', $N8nImage)
$remoteScript = $remoteScript.Replace('__RUNNERS_IMAGE__', 'n8nio/runners')
$remoteScript = $remoteScript.Replace('__N8N_VERSION__', $N8nVersion)
$remoteScript = $remoteScript -replace "`r`n", "`n"

Write-Host "Writing root-only /etc/n8n/n8n.env + /etc/n8n/runners.env, starting $N8nImage`:$N8nVersion and n8nio/runners`:$N8nVersion on $VmIp ..."
$output = $remoteScript | & ssh @sshArgs "$AdminUser@$VmIp" 'bash -s' 2>&1
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0 -or (($output -join "`n") -notmatch 'N8N_SETUP_OK')) {
    $safeOut = ($output | ForEach-Object {
        "$_" -replace [regex]::Escape($app.password), '***' -replace [regex]::Escape($encryptionKey), '***' -replace [regex]::Escape($tunnelToken), '***'
    }) -join "`n"
    throw "n8n setup failed (exit $exitCode):`n$safeOut"
}

Write-Host 'n8n container started; waiting for local health endpoint ...'
$deadline = (Get-Date).AddSeconds($WaitSeconds)
$healthy = $false
while ((Get-Date) -lt $deadline) {
    $check = & ssh @sshArgs "$AdminUser@$VmIp" 'sudo docker inspect -f ''{{.State.Status}}'' n8n 2>/dev/null; curl -fsS --max-time 5 http://127.0.0.1:5678/healthz/readiness 2>/dev/null || true' 2>$null
    if (($check -join "`n") -match 'running' -and ($check -join "`n") -match '"status"\s*:\s*"ok"') {
        $healthy = $true
        break
    }
    Start-Sleep -Seconds 5
}

if (-not $healthy) {
    $logs = & ssh @sshArgs "$AdminUser@$VmIp" 'sudo docker logs --tail 40 n8n 2>&1 || true' 2>$null
    $safeLogs = ($logs | ForEach-Object {
        "$_" -replace [regex]::Escape($app.password), '***' -replace [regex]::Escape($encryptionKey), '***' -replace [regex]::Escape($tunnelToken), '***'
    }) -join "`n"
    throw "n8n did not become healthy within $WaitSeconds s. Last container logs:`n$safeLogs"
}

$versions = & ssh @sshArgs "$AdminUser@$VmIp" 'docker --version; cloudflared --version; free -m; sudo stat -c %a /etc/n8n/n8n.env /etc/n8n/runners.env; sudo docker ps --filter name=n8n' 2>$null

Write-Host 'n8n setup complete.'
$versions | ForEach-Object { Write-Host "  $_" }
Write-Host "  Encryption key backup : $encKeyFile (gitignored; copy it to your password manager and never commit it)"
Write-Host "  Runner auth token     : $runnerAuthTokenFile (gitignored; backup with the encryption key)"
if ($tunnelToken) {
    $tunnelState = & ssh @sshArgs "$AdminUser@$VmIp" 'systemctl is-active cloudflared 2>/dev/null || true' 2>$null
    Write-Host "  cloudflared service   : $($tunnelState -join ' ')"
} else {
    Write-Host "  cloudflared tunnel    : skipped (no $tunnelTokenFile yet)."
    Write-Host '                          Create the named tunnel + Access policies in Cloudflare, save only the'
    Write-Host '                          connector token in that file, then rerun .\setup-n8n-vm.ps1.'
}






