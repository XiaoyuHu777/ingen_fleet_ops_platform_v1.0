output "resource_group_name" {
  description = "Company sandbox resource group containing the disposable platform infrastructure."
  value       = azurerm_resource_group.this.name
}

output "acr_name" {
  description = "ACR name for login and image publication."
  value       = module.registry.name
}

output "acr_login_server" {
  description = "ACR image host for the fleet-ops repositories."
  value       = module.registry.login_server
}

output "registry_url" {
  description = "Registry URL private to the sandbox VNet when apps are enabled."
  value       = one(module.app_hosting[*].registry_url)
}

output "controller_url" {
  description = "Controller URL private to the sandbox VNet when apps are enabled."
  value       = one(module.app_hosting[*].controller_url)
}

output "migration_job_name" {
  description = "Manual Container Apps Job for the release's schema migration."
  value       = one(module.app_hosting[*].migration_job_name)
}
