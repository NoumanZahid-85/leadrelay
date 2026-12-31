variable "subscription_id" {
  description = "Azure subscription ID. Leave null to use ARM_SUBSCRIPTION_ID or the default subscription of the current az login."
  type        = string
  default     = null
}

variable "tenant_id" {
  description = "Azure AD tenant ID (service principal). Leave null to use the Azure CLI login."
  type        = string
  default     = null
}

variable "client_id" {
  description = "Service principal application (client) ID."
  type        = string
  default     = null
}

variable "client_secret" {
  description = "Service principal client secret."
  type        = string
  default     = null
  sensitive   = true
}

variable "resource_group_name" {
  description = "Name of the starter resource group."
  type        = string
  default     = "rg-terraform-dev"
}

variable "location" {
  description = "Azure region for resources."
  type        = string
  default     = "eastus"
}

variable "tags" {
  description = "Tags applied to created resources."
  type        = map(string)
  default = {
    managed_by = "terraform"
  }
}

# --- Shared n8n VM + Azure PostgreSQL ------------------------------------

variable "shared_location" {
  description = "Region for the shared n8n VM and its Azure PostgreSQL server. Keep indiasouthcentral per the plan."
  type        = string
  default     = "indiasouthcentral"

  validation {
    condition     = var.shared_location == "indiasouthcentral"
    error_message = "The plan requires the shared n8n infrastructure in indiasouthcentral."
  }
}

variable "owner_ip_cidr" {
  description = "Owner's current public IP as a single IPv4 /32 CIDR. Only this address may reach TCP 22 on the VM."
  type        = string

  validation {
    condition     = can(cidrnetmask(var.owner_ip_cidr)) && endswith(var.owner_ip_cidr, "/32")
    error_message = "owner_ip_cidr must be a single IPv4 /32 CIDR such as 203.0.113.10/32."
  }
}

variable "vm_admin_username" {
  description = "SSH admin username for the shared n8n VM."
  type        = string
  default     = "nouman"
}

variable "ssh_public_key_path" {
  description = "Path to the SSH public key installed on the shared n8n VM. The matching private key stays local and is never uploaded."
  type        = string
  default     = "~/.ssh/leadrelay_n8n_ed25519.pub"
}

variable "vm_size" {
  description = "Shared n8n VM size. Plan/08 validates Standard_B2ats_v2 (2 vCPU, 1 GiB burstable)."
  type        = string
  default     = "Standard_B2ats_v2"
}

variable "vm_zone" {
  description = "Availability zone for the shared VM and PostgreSQL server. Zone 1 is blocked for B2ats_v2 in indiasouthcentral; use zone 2."
  type        = string
  default     = "2"
}

variable "vm_os_disk_size_gb" {
  description = "OS disk size in GiB. 32 with StandardSSD_LRS selects E4."
  type        = number
  default     = 32
}

variable "vm_image_version" {
  description = "Pinned Canonical Ubuntu 24.04 LTS x64 image version verified in indiasouthcentral."
  type        = string
  default     = "24.04.202612220"
}

variable "postgres_server_name" {
  description = "Globally unique Azure PostgreSQL Flexible Server name."
  type        = string
  default     = "pg-shared-n8n-isc"
}

variable "postgres_admin_username" {
  description = "Administrator login for the shared n8n PostgreSQL server. Not a reserved Azure name."
  type        = string
  default     = "n8nowner"
}

variable "postgres_version" {
  description = "PostgreSQL major version."
  type        = string
  default     = "16"
}

variable "postgres_sku_name" {
  description = "PostgreSQL Flexible Server SKU (Burstable B1ms)."
  type        = string
  default     = "B_Standard_B1ms"
}

variable "postgres_storage_mb" {
  description = "PostgreSQL storage in MiB (32 GiB, auto-grow disabled)."
  type        = number
  default     = 32768
}

variable "postgres_backup_retention_days" {
  description = "Local backup retention in days (no geo-redundant backup, no HA)."
  type        = number
  default     = 7
}

variable "postgres_database_name" {
  description = "Database reserved for n8n."
  type        = string
  default     = "n8n"
}

variable "postgres_app_role" {
  description = "Least-privilege login role that owns the n8n database. Created post-apply over SSH."
  type        = string
  default     = "n8n_app"
}

# --- Monthly cost alert ----------------------------------------------------

variable "budget_name" {
  description = "Name of the monthly subscription consumption budget. Alerts only; does not stop resources."
  type        = string
  default     = "budget-shared-n8n-monthly"
}

variable "budget_amount" {
  description = "Monthly budget alert threshold in USD."
  type        = number
  default     = 8
}

variable "budget_alert_email" {
  description = "Email address that receives 50/80/100% budget alerts."
  type        = string
  default     = "noumanzahid.pro@gmail.com"
}




