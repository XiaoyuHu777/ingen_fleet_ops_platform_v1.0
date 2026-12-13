resource "azurerm_container_registry" "this" {
  # checkov:skip=CKV_AZURE_139:Standard sandbox registry accepts only authenticated pushes from the GitHub runner and disables admin and anonymous access.
  # checkov:skip=CKV_AZURE_164:Registry-enforced signing is outside the Standard sandbox. The release uses scanned SHA-tagged images.
  # checkov:skip=CKV_AZURE_165:Geo-redundant Premium is outside the single-region sandbox sizing.
  # checkov:skip=CKV_AZURE_166:Quarantine requires Premium. The delivery workflow scans built images before push and records the result.
  # checkov:skip=CKV_AZURE_167:Retention policies require Premium. The short-lived sandbox registry is removed at teardown.
  # checkov:skip=CKV_AZURE_233:Zone redundancy requires Premium. This single-region sandbox uses Standard.
  # checkov:skip=CKV_AZURE_237:Dedicated data endpoints require Premium. The Standard registry uses TLS and identity-scoped access.
  name                          = var.name
  resource_group_name           = var.resource_group_name
  location                      = var.location
  sku                           = "Standard"
  admin_enabled                 = false
  anonymous_pull_enabled        = false
  public_network_access_enabled = true
  tags                          = var.tags
}

resource "azurerm_monitor_diagnostic_setting" "this" {
  name                       = "registry-events"
  target_resource_id         = azurerm_container_registry.this.id
  log_analytics_workspace_id = var.log_analytics_workspace_id

  enabled_log {
    category = "ContainerRegistryLoginEvents"
  }

  enabled_log {
    category = "ContainerRegistryRepositoryEvents"
  }
}
