output "workspace_id" {
  description = "Resource ID for Container Apps and diagnostic settings."
  value       = azurerm_log_analytics_workspace.this.id
}
