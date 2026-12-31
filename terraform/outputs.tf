output "tenant_id" {
  value = data.azurerm_client_config.current.tenant_id
}

output "client_id" {
  value = data.azurerm_client_config.current.client_id
}

output "subscription_id" {
  value = data.azurerm_client_config.current.subscription_id
}

output "resource_group_name" {
  value = azurerm_resource_group.main.name
}

output "resource_group_id" {
  value = azurerm_resource_group.main.id
}

# --- Shared n8n infrastructure (non-secret outputs only) ---------------------

output "shared_location" {
  value = var.shared_location
}

output "shared_vm_name" {
  value = azurerm_linux_virtual_machine.n8n.name
}

output "shared_vm_admin_username" {
  value = var.vm_admin_username
}

output "shared_vm_public_ip" {
  value = azurerm_public_ip.n8n.ip_address
}

output "shared_vm_ssh_command" {
  value = "ssh -i ${trimsuffix(pathexpand(var.ssh_public_key_path), ".pub")} ${var.vm_admin_username}@${azurerm_public_ip.n8n.ip_address}"
}

output "shared_postgres_fqdn" {
  value = azurerm_postgresql_flexible_server.n8n.fqdn
}

output "shared_postgres_database" {
  value = azurerm_postgresql_flexible_server_database.n8n.name
}

output "shared_postgres_app_role" {
  value = var.postgres_app_role
}



