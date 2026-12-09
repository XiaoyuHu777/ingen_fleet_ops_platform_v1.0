locals {
  resource_group_name = "${var.name_prefix}-rg"
  unique_suffix       = substr(sha256("${var.subscription_id}/${local.resource_group_name}"), 0, 8)
  compact_name        = "${replace(var.name_prefix, "-", "")}${local.unique_suffix}"
  postgres_login      = "fleet_admin"
  secret_uris = {
    database_password = var.postgres_password_secret_uri
    operator_key      = var.operator_key_secret_uri
    evaluator_key     = var.evaluator_key_secret_uri
    trust_bundle      = var.trust_bundle_secret_uri
  }
}

resource "azurerm_resource_group" "this" {
  name     = local.resource_group_name
  location = var.location
  tags     = var.tags

  lifecycle {
    precondition {
      condition = alltrue([
        for uri in values(local.secret_uris) :
        try(lower(regex(
          "^https://([a-zA-Z0-9-]+)[.]vault[.]azure[.]net/secrets/[A-Za-z0-9-]+(/[A-Za-z0-9]+)?$",
          uri
        )[0]) == lower(element(reverse(split("/", var.key_vault_id)), 0)), false)
      ])
      error_message = "All App secret URLs must point to the configured company Key Vault."
    }
  }
}

module "network" {
  source = "../../modules/network"

  name                = var.name_prefix
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = var.tags
  address_space       = var.address_space
}

module "monitoring" {
  source = "../../modules/monitoring"

  name                = "${var.name_prefix}-logs"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = var.tags
  daily_quota_gb      = var.log_daily_quota_gb
}

module "registry" {
  source = "../../modules/registry"

  name                       = local.compact_name
  location                   = azurerm_resource_group.this.location
  resource_group_name        = azurerm_resource_group.this.name
  tags                       = var.tags
  log_analytics_workspace_id = module.monitoring.workspace_id
}

module "database" {
  source = "../../modules/database"

  name                       = "${var.name_prefix}-${local.unique_suffix}-pg"
  location                   = azurerm_resource_group.this.location
  resource_group_name        = azurerm_resource_group.this.name
  tags                       = var.tags
  database_name              = "fleet_ops"
  virtual_network_id         = module.network.id
  delegated_subnet_id        = module.network.database_subnet_id
  administrator_login        = local.postgres_login
  administrator_password     = var.postgres_admin_password
  password_version           = var.postgres_password_version
  log_analytics_workspace_id = module.monitoring.workspace_id
}

module "storage" {
  source = "../../modules/storage"

  name                        = local.compact_name
  location                    = azurerm_resource_group.this.location
  resource_group_name         = azurerm_resource_group.this.name
  tags                        = var.tags
  container_name              = "fleet-artifacts"
  virtual_network_id          = module.network.id
  private_endpoints_subnet_id = module.network.private_endpoints_subnet_id
  log_analytics_workspace_id  = module.monitoring.workspace_id
}

module "app_hosting" {
  source = "../../modules/app_hosting"
  count  = var.deploy_apps ? 1 : 0

  name                       = var.name_prefix
  location                   = azurerm_resource_group.this.location
  resource_group_name        = azurerm_resource_group.this.name
  tags                       = var.tags
  log_analytics_workspace_id = module.monitoring.workspace_id
  apps_subnet_id             = module.network.apps_subnet_id
  virtual_network_id         = module.network.id
  acr_id                     = module.registry.id
  acr_login_server           = module.registry.login_server
  image_tag                  = var.image_tag
  postgres_fqdn              = module.database.fqdn
  postgres_login             = local.postgres_login
  postgres_database          = module.database.database_name
  artifact_account_url       = module.storage.account_url
  artifact_container_name    = module.storage.container_name
  artifact_container_id      = module.storage.container_id
  key_vault_id               = var.key_vault_id
  secret_uris                = local.secret_uris
}
