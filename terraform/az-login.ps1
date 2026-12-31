# Signs the Azure CLI in as the Terraform service principal using the
# credentials already stored in terraform.tfvars (nothing is printed).
# Usage: .\az-login.ps1
$ErrorActionPreference = 'Stop'
$tfvarsPath = Join-Path $PSScriptRoot 'terraform.tfvars'
if (-not (Test-Path $tfvarsPath)) { throw "terraform.tfvars not found at $tfvarsPath" }
$content = Get-Content $tfvarsPath -Raw

function Get-TfValue($key) {
    if ($content -match "(?m)^\s*$key\s*=\s*`"([^`"]+)`"") { return $Matches[1] }
    throw "Missing '$key' in terraform.tfvars"
}

$sub    = Get-TfValue 'subscription_id'
$tenant = Get-TfValue 'tenant_id'
$cid    = Get-TfValue 'client_id'
$sec    = Get-TfValue 'client_secret'

az login --service-principal --username $cid --password $sec --tenant $tenant --output none
if ($LASTEXITCODE -ne 0) { throw 'az login failed (check client_id/client_secret in terraform.tfvars)' }
az account set --subscription $sub
az account show --query "{subscription:name, subscriptionId:id, tenantId:tenantId, user:user.name}" --output json
