variable "leadrelay_enabled" {
  type    = bool
  default = false
}

variable "leadrelay_image" {
  description = "Public GHCR image pinned by digest. Empty while bootstrapping the environment."
  type        = string
  default     = ""
}

variable "leadrelay_database_url" {
  type      = string
  default   = ""
  sensitive = true
}

variable "leadrelay_internal_signing_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "leadrelay_n8n_signing_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "leadrelay_n8n_ingest_url" {
  type    = string
  default = ""
}

variable "leadrelay_frontend_origin" {
  type    = string
  default = "https://leadrelay.nouman-zahid.tech"
}

resource "azurerm_resource_group" "leadrelay" {
  count    = var.leadrelay_enabled ? 1 : 0
  name     = "rg-leadrelay-austriaeast"
  location = "austriaeast"
  tags     = var.tags
}

resource "azurerm_container_app_environment" "leadrelay" {
  count               = var.leadrelay_enabled ? 1 : 0
  name                = "cae-leadrelay-aue"
  location            = azurerm_resource_group.leadrelay[0].location
  resource_group_name = azurerm_resource_group.leadrelay[0].name
  tags                = var.tags

  # Omitted log destination streams logs without creating a paid workspace.
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

resource "azurerm_container_app" "leadrelay" {
  count                        = var.leadrelay_enabled && var.leadrelay_image != "" ? 1 : 0
  name                         = "leadrelay-api"
  container_app_environment_id = azurerm_container_app_environment.leadrelay[0].id
  resource_group_name          = azurerm_resource_group.leadrelay[0].name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  max_inactive_revisions       = 2
  tags                         = var.tags

  secret {
    name  = "database-url"
    value = var.leadrelay_database_url
  }
  secret {
    name  = "internal-signing-key"
    value = var.leadrelay_internal_signing_key
  }
  secret {
    name  = "n8n-signing-key"
    value = var.leadrelay_n8n_signing_key
  }

  template {
    min_replicas = 0
    max_replicas = 1
    container {
      name   = "api"
      image  = var.leadrelay_image
      cpu    = 0.25
      memory = "0.5Gi"
      env {
        name        = "DATABASE_URL"
        secret_name = "database-url"
      }
      env {
        name        = "INTERNAL_SIGNING_KEY"
        secret_name = "internal-signing-key"
      }
      env {
        name        = "N8N_SIGNING_KEY"
        secret_name = "n8n-signing-key"
      }
      dynamic "env" {
        for_each = {
          N8N_INGEST_URL = var.leadrelay_n8n_ingest_url
          ALLOWED_ORIGIN = var.leadrelay_frontend_origin
          DEMO_ENABLED   = "true"
          CRM_MODE       = "mock"
          MESSAGING_MODE = "mock"
        }
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }

  ingress {
    external_enabled           = true
    allow_insecure_connections = false
    target_port                = 8000
    transport                  = "auto"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  lifecycle {
    ignore_changes = [template[0].container[0].image]
    precondition {
      condition     = can(regex("^ghcr\\.io/noumanzahid-85/leadrelay@sha256:[a-f0-9]{64}$", var.leadrelay_image))
      error_message = "Deploy a public LeadRelay GHCR image pinned by digest."
    }
    precondition {
      condition     = length(var.leadrelay_internal_signing_key) >= 32 && length(var.leadrelay_n8n_signing_key) >= 32 && var.leadrelay_internal_signing_key != var.leadrelay_n8n_signing_key
      error_message = "Provide two distinct application signing keys."
    }
  }
}

output "leadrelay_api_url" {
  value = try("https://${azurerm_container_app.leadrelay[0].ingress[0].fqdn}", null)
}
