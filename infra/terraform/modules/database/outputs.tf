output "fqdn" {
  description = "Private PostgreSQL server DNS name used for certificate verification."
  value       = azurerm_postgresql_flexible_server.this.fqdn
  depends_on  = [azurerm_postgresql_flexible_server_configuration.tls]
}

output "database_name" {
  description = "Database created for the platform schema."
  value       = azurerm_postgresql_flexible_server_database.this.name
}
