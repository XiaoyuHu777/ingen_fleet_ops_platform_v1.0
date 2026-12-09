mock_provider "azurerm" {}

# Terraform 1.11's mock provider echoes the PostgreSQL write-only password
# into its plan, which Terraform rejects. Keep that password write-only in
# the real module and supply the database interface in these mock runs.
override_module {
  target          = module.database
  override_during = plan
  outputs = {
    fqdn          = "ingen-test.postgres.database.azure.com"
    database_name = "fleet_ops"
  }
}

variables {
  subscription_id         = "00000000-0000-0000-0000-000000000000"
  name_prefix             = "ingen-test"
  location                = "eastus"
  image_tag               = "0000000000000000000000000000000000000000"
  postgres_admin_password = "synthetic-test-value-only"
  key_vault_id            = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/ingen-test-kv"

  postgres_password_secret_uri = "https://ingen-test-kv.vault.azure.net/secrets/database-password"
  operator_key_secret_uri      = "https://ingen-test-kv.vault.azure.net/secrets/operator-key"
  evaluator_key_secret_uri     = "https://ingen-test-kv.vault.azure.net/secrets/evaluator-key"
  trust_bundle_secret_uri      = "https://ingen-test-kv.vault.azure.net/secrets/trust-bundle"

  tags = {
    owner       = "offline-test"
    env         = "azure-sandbox"
    cost-centre = "offline-test"
    expiry      = "2027-01-01"
  }
}

run "complete_sandbox" {
  command = plan

  assert {
    condition     = azurerm_resource_group.this.name == "ingen-test-rg" && azurerm_resource_group.this.tags == tomap(var.tags)
    error_message = "Sandbox resources must be grouped and tagged with the supplied metadata."
  }

  assert {
    condition     = length(module.app_hosting) == 1 && module.storage.container_name == "fleet-artifacts"
    error_message = "The full topology must include application hosting and its private artifact container."
  }

  assert {
    condition     = can(regex("^ingentest[0-9a-f]{8}$", output.acr_name))
    error_message = "ACR naming must be deterministic, DNS-valid and scoped to the subscription."
  }
}

run "foundation_without_workloads" {
  command = plan

  variables {
    deploy_apps = false
  }

  assert {
    condition     = length(module.app_hosting) == 0 && output.migration_job_name == null && output.registry_url == null && output.controller_url == null
    error_message = "First-time foundation planning must create ACR without attempting to pull images."
  }
}

run "reject_cross_vault_reference" {
  command = plan

  variables {
    operator_key_secret_uri = "https://unrelated-kv.vault.azure.net/secrets/operator-key"
  }

  expect_failures = [azurerm_resource_group.this]
}

run "private_artifacts" {
  command = plan

  module {
    source = "../../modules/storage"
  }

  variables {
    name                        = "ingentestartifacts"
    resource_group_name         = "ingen-test-rg"
    location                    = "eastus"
    container_name              = "fleet-artifacts"
    virtual_network_id          = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.Network/virtualNetworks/test"
    private_endpoints_subnet_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.Network/virtualNetworks/test/subnets/private-endpoints"
    log_analytics_workspace_id  = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.OperationalInsights/workspaces/test"
  }

  assert {
    condition = (
      azurerm_storage_container.artifacts.container_access_type == "private" &&
      azurerm_storage_account.this.allow_nested_items_to_be_public == false &&
      azurerm_storage_account.this.public_network_access_enabled == false &&
      azurerm_storage_account.this.shared_access_key_enabled == false
    )
    error_message = "Artifacts need a private container, private network access and Entra data-plane authentication."
  }
}

run "private_app_ingress_and_migration" {
  command = plan

  module {
    source = "../../modules/app_hosting"
  }

  variables {
    name                       = "ingen-test"
    resource_group_name        = "ingen-test-rg"
    location                   = "eastus"
    log_analytics_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.OperationalInsights/workspaces/test"
    virtual_network_id         = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.Network/virtualNetworks/test"
    apps_subnet_id             = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.Network/virtualNetworks/test/subnets/apps"
    acr_id                     = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.ContainerRegistry/registries/ingentest"
    acr_login_server           = "ingentest.azurecr.io"
    postgres_fqdn              = "ingen-test.postgres.database.azure.com"
    postgres_login             = "fleet_admin"
    postgres_database          = "fleet_ops"
    artifact_account_url       = "https://ingentest.blob.core.windows.net"
    artifact_container_name    = "fleet-artifacts"
    artifact_container_id      = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/ingen-test-rg/providers/Microsoft.Storage/storageAccounts/ingentest/blobServices/default/containers/fleet-artifacts"

    secret_uris = {
      database_password = "https://ingen-test-kv.vault.azure.net/secrets/database-password"
      operator_key      = "https://ingen-test-kv.vault.azure.net/secrets/operator-key"
      evaluator_key     = "https://ingen-test-kv.vault.azure.net/secrets/evaluator-key"
      trust_bundle      = "https://ingen-test-kv.vault.azure.net/secrets/trust-bundle"
    }
  }

  assert {
    condition = (
      azurerm_container_app_environment.this.internal_load_balancer_enabled &&
      azurerm_container_app_environment.this.public_network_access == "Disabled" &&
      alltrue([for app in azurerm_container_app.this : !one(app.ingress).allow_insecure_connections])
    )
    error_message = "The environment must use private VNet ingress and TLS-only app endpoints."
  }

  assert {
    condition = (
      one(one(azurerm_container_app_job.migration.template).container).command[0] == "alembic" &&
      one(one(azurerm_container_app_job.migration.template).container).args[0] == "upgrade" &&
      one(one(azurerm_container_app_job.migration.template).container).args[1] == "head" &&
      one(one(azurerm_container_app_job.migration.template).container).image ==
      one(one(azurerm_container_app.this["registry"].template).container).image
    )
    error_message = "The migration job must run Alembic to head from the same Registry image the release deploys."
  }
}
