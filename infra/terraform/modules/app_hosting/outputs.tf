output "registry_url" {
  description = "HTTPS endpoint for the Registry API, reachable from the VNet."
  value       = "https://${azurerm_container_app.this["registry"].ingress[0].fqdn}"
  depends_on = [
    azurerm_private_dns_a_record.apps,
    azurerm_private_dns_zone_virtual_network_link.apps,
  ]
}

output "controller_url" {
  description = "HTTPS endpoint for the Controller API and dashboard, reachable from the VNet."
  value       = "https://${azurerm_container_app.this["controller"].ingress[0].fqdn}"
  depends_on = [
    azurerm_private_dns_a_record.apps,
    azurerm_private_dns_zone_virtual_network_link.apps,
  ]
}

output "migration_job_name" {
  description = "Name of the manually triggered Alembic migration job."
  value       = azurerm_container_app_job.migration.name
}
