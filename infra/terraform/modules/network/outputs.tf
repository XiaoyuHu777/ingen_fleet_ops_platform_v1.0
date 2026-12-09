output "id" {
  description = "VNet resource ID, for private DNS links."
  value       = azurerm_virtual_network.this.id
}

output "apps_subnet_id" {
  description = "Subnet delegated to Microsoft.App/environments."
  value       = azurerm_subnet.this["apps"].id
  depends_on  = [azurerm_subnet_network_security_group_association.this]
}

output "database_subnet_id" {
  description = "Subnet delegated to Microsoft.DBforPostgreSQL/flexibleServers."
  value       = azurerm_subnet.this["database"].id
  depends_on  = [azurerm_subnet_network_security_group_association.this]
}

output "private_endpoints_subnet_id" {
  description = "Subnet hosting the Blob private endpoint."
  value       = azurerm_subnet.this["private-endpoints"].id
  depends_on  = [azurerm_subnet_network_security_group_association.this]
}
