output "account_url" {
  description = "Blob HTTPS endpoint, resolved to the private endpoint by VNet clients."
  value       = trimsuffix(azurerm_storage_account.this.primary_blob_endpoint, "/")
  depends_on = [
    azurerm_private_dns_zone_virtual_network_link.blob,
    azurerm_private_endpoint.blob,
  ]
}

output "container_id" {
  description = "Container ARM ID, for the Registry managed identity scope."
  value       = azurerm_storage_container.artifacts.id
}

output "container_name" {
  description = "Private container holding signed artifacts."
  value       = azurerm_storage_container.artifacts.name
}
