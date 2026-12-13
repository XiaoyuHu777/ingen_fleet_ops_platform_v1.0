output "id" {
  description = "Registry ARM resource ID, for scoped role assignments."
  value       = azurerm_container_registry.this.id
}

output "name" {
  description = "Registry short name passed to az acr login."
  value       = azurerm_container_registry.this.name
}

output "login_server" {
  description = "Registry host to qualify image references."
  value       = azurerm_container_registry.this.login_server
}
