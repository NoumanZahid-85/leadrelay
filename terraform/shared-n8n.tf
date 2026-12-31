# Shared automation host, workflow database and restricted network.
#
# - Extends the existing rg-terraform-dev resource group without replacing it
#   or changing its location.
# - Every new resource explicitly lives in indiasouthcentral (var.shared_location).
# - Resource names are prefixed "shared-n8n" so they stay independent from any
#   LeadRelay app resources added later.
# - No NAT gateway, no Bastion, no HA, no storage autogrow.

locals {
  shared_tags = merge(var.tags, {
    component = "shared-n8n"
  })
}

# --- Network -----------------------------------------------------------------

resource "azurerm_virtual_network" "shared" {
  name                = "vnet-shared-n8n-isc"
  location            = var.shared_location
  resource_group_name = azurerm_resource_group.main.name
  address_space       = ["10.62.0.0/16"]
  tags                = local.shared_tags
}

resource "azurerm_subnet" "shared" {
  name                 = "snet-shared-n8n-isc"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.shared.name
  address_prefixes     = ["10.62.1.0/24"]
}

resource "azurerm_network_security_group" "shared" {
  name                = "nsg-shared-n8n-isc"
  location            = var.shared_location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.shared_tags

  # Only the owner's current public IP may reach SSH.
  security_rule {
    name                       = "allow-ssh-owner-only"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = var.owner_ip_cidr
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "allow-http-https"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_ranges    = ["80", "443"]
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
  # All other inbound traffic, including n8n port 5678, is denied.
  security_rule {
    name                       = "deny-all-other-inbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "shared" {
  subnet_id                 = azurerm_subnet.shared.id
  network_security_group_id = azurerm_network_security_group.shared.id
}

# Standard static public IPv4. Also used as the outbound source address for
# the Cloudflare tunnel and for the PostgreSQL firewall rule.
resource "azurerm_public_ip" "n8n" {
  name                = "pip-shared-n8n-isc"
  location            = var.shared_location
  resource_group_name = azurerm_resource_group.main.name
  allocation_method   = "Static"
  sku                 = "Standard"
  zones               = [var.vm_zone]
  tags                = local.shared_tags
}

resource "azurerm_network_interface" "n8n" {
  name                = "nic-shared-n8n-isc"
  location            = var.shared_location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.shared_tags

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.shared.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.n8n.id
  }
}

# --- VM ----------------------------------------------------------------------

resource "azurerm_linux_virtual_machine" "n8n" {
  name                  = "vm-shared-n8n-isc"
  location              = var.shared_location
  resource_group_name   = azurerm_resource_group.main.name
  size                  = var.vm_size
  zone                  = var.vm_zone
  admin_username        = var.vm_admin_username
  network_interface_ids = [azurerm_network_interface.n8n.id]
  tags                  = local.shared_tags

  disable_password_authentication = true

  admin_ssh_key {
    username   = var.vm_admin_username
    public_key = file(pathexpand(var.ssh_public_key_path))
  }

  # StandardSSD_LRS at 32 GiB selects the E4 disk tier.
  os_disk {
    name                 = "osdisk-shared-n8n-isc"
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = var.vm_os_disk_size_gb
  }

  # Canonical Ubuntu 24.04 LTS x64, pinned to the version verified in austriaeast.
  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = var.vm_image_version
  }

  # Non-secret bootstrap only: swap, Docker, cloudflared, CA cert, directories.
  custom_data = filebase64("${path.module}/cloud-init.yaml")
}

# --- Azure Database for PostgreSQL Flexible Server ---------------------------

resource "random_password" "postgres_admin" {
  length      = 40
  special     = false
  upper       = true
  lower       = true
  numeric     = true
  min_upper   = 6
  min_lower   = 6
  min_numeric = 6
}

resource "azurerm_postgresql_flexible_server" "n8n" {
  name                          = var.postgres_server_name
  resource_group_name           = azurerm_resource_group.main.name
  location                      = var.shared_location
  version                       = var.postgres_version
  zone                          = "1"
  administrator_login           = var.postgres_admin_username
  administrator_password        = random_password.postgres_admin.result
  sku_name                      = var.postgres_sku_name
  storage_mb                    = var.postgres_storage_mb
  backup_retention_days         = var.postgres_backup_retention_days
  geo_redundant_backup_enabled  = false
  auto_grow_enabled             = false
  public_network_access_enabled = true
  tags                          = local.shared_tags

  authentication {
    active_directory_auth_enabled = false
    password_auth_enabled         = true
  }

  # Single-server demo footprint without high availability.
}

resource "azurerm_postgresql_flexible_server_configuration" "require_secure_transport" {
  name      = "require_secure_transport"
  server_id = azurerm_postgresql_flexible_server.n8n.id
  value     = "ON"
}

resource "azurerm_postgresql_flexible_server_database" "n8n" {
  name      = var.postgres_database_name
  server_id = azurerm_postgresql_flexible_server.n8n.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# Database firewall allows only the VM's static public IP (no 0.0.0.0 rule, no
# Azure-services rule, no other client address).
resource "azurerm_postgresql_flexible_server_firewall_rule" "vm_only" {
  name             = "allow-shared-n8n-vm"
  server_id        = azurerm_postgresql_flexible_server.n8n.id
  start_ip_address = azurerm_public_ip.n8n.ip_address
  end_ip_address   = azurerm_public_ip.n8n.ip_address
}

# Admin credentials stay out of Terraform outputs and cloud-init. They are
# written to a gitignored local file so the post-apply scripts can create the
# least-privilege n8n role over SSH. Treat both this file and terraform.tfstate
# as secrets.
resource "local_sensitive_file" "postgres_admin" {
  filename        = "${path.module}/.secrets/postgres-admin.json"
  file_permission = "0600"
  content = jsonencode({
    host           = azurerm_postgresql_flexible_server.n8n.fqdn
    port           = 5432
    admin_username = var.postgres_admin_username
    admin_password = random_password.postgres_admin.result
    database       = var.postgres_database_name
    app_role       = var.postgres_app_role
    sslmode        = "verify-full"
    ssl_root_cert  = "/etc/n8n/certs/azure-postgres-root.pem"
  })
}





