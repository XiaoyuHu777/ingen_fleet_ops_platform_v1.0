locals {
  database_secret_name = "database-password"
  database_env = {
    POSTGRES_HOST    = var.postgres_fqdn
    POSTGRES_PORT    = "5432"
    POSTGRES_DB      = var.postgres_database
    POSTGRES_USER    = var.postgres_login
    POSTGRES_SSLMODE = "verify-full"
  }

  workloads = {
    registry = {
      port = 8000
      secrets = {
        (local.database_secret_name) = var.secret_uris.database_password
        operator-key                 = var.secret_uris.operator_key
        evaluator-key                = var.secret_uris.evaluator_key
        trust-bundle                 = var.secret_uris.trust_bundle
      }
      secret_env = {
        POSTGRES_PASSWORD     = local.database_secret_name
        OPERATOR_API_KEY      = "operator-key"
        EVALUATOR_API_KEY     = "evaluator-key"
        ARTIFACT_TRUST_BUNDLE = "trust-bundle"
      }
    }
    controller = {
      port = 8001
      secrets = {
        (local.database_secret_name) = var.secret_uris.database_password
        operator-key                 = var.secret_uris.operator_key
      }
      secret_env = {
        POSTGRES_PASSWORD = local.database_secret_name
        OPERATOR_API_KEY  = "operator-key"
      }
    }
    migration = {
      port = null
      secrets = {
        (local.database_secret_name) = var.secret_uris.database_password
      }
      secret_env = {
        POSTGRES_PASSWORD = local.database_secret_name
      }
    }
  }

  app_workloads = {
    for workload, config in local.workloads : workload => config
    if config.port != null
  }

  secret_grants = merge([
    for workload, config in local.workloads : {
      for name, uri in config.secrets : "${workload}/${name}" => {
        workload = workload
        name     = regex("/secrets/([A-Za-z0-9-]+)", uri)[0]
      }
    }
  ]...)
}

resource "azurerm_container_app_environment" "this" {
  name                           = "${var.name}-apps"
  location                       = var.location
  resource_group_name            = var.resource_group_name
  log_analytics_workspace_id     = var.log_analytics_workspace_id
  infrastructure_subnet_id       = var.apps_subnet_id
  internal_load_balancer_enabled = true
  public_network_access          = "Disabled"
  tags                           = var.tags

  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

resource "azurerm_private_dns_zone" "apps" {
  name                = azurerm_container_app_environment.this.default_domain
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "apps" {
  name                  = "${var.name}-apps"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.apps.name
  virtual_network_id    = var.virtual_network_id
  registration_enabled  = false
  tags                  = var.tags
}

resource "azurerm_private_dns_a_record" "apps" {
  name                = "*"
  zone_name           = azurerm_private_dns_zone.apps.name
  resource_group_name = var.resource_group_name
  ttl                 = 60
  records             = [azurerm_container_app_environment.this.static_ip_address]
  tags                = var.tags
}

resource "azurerm_user_assigned_identity" "workload" {
  for_each = local.workloads

  name                = "${var.name}-${each.key}"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

resource "azurerm_role_assignment" "pull" {
  for_each = local.workloads

  scope                            = var.acr_id
  role_definition_name             = "AcrPull"
  principal_id                     = azurerm_user_assigned_identity.workload[each.key].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "artifact_data" {
  scope                            = var.artifact_container_id
  role_definition_name             = "Storage Blob Data Contributor"
  principal_id                     = azurerm_user_assigned_identity.workload["registry"].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "secret" {
  for_each = local.secret_grants

  scope                            = "${var.key_vault_id}/secrets/${each.value.name}"
  role_definition_name             = "Key Vault Secrets User"
  principal_id                     = azurerm_user_assigned_identity.workload[each.value.workload].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_container_app" "this" {
  for_each = local.app_workloads

  name                         = "${var.name}-${each.key}"
  resource_group_name          = var.resource_group_name
  container_app_environment_id = azurerm_container_app_environment.this.id
  workload_profile_name        = "Consumption"
  revision_mode                = "Single"
  max_inactive_revisions       = 2
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.workload[each.key].id]
  }

  registry {
    server   = var.acr_login_server
    identity = azurerm_user_assigned_identity.workload[each.key].id
  }

  # External means VNet-facing because the environment uses an internal load balancer.
  ingress {
    external_enabled           = true
    allow_insecure_connections = false
    target_port                = each.value.port
    transport                  = "http"

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  dynamic "secret" {
    for_each = each.value.secrets
    content {
      name                = secret.key
      identity            = azurerm_user_assigned_identity.workload[each.key].id
      key_vault_secret_id = secret.value
    }
  }

  template {
    min_replicas = 1
    max_replicas = 2

    container {
      name   = each.key
      image  = "${var.acr_login_server}/fleet-ops/${each.key}:${var.image_tag}"
      cpu    = 0.5
      memory = "1Gi"

      dynamic "env" {
        for_each = merge(local.database_env, each.key == "registry" ? {
          ARTIFACT_STORE_BACKEND    = "azure"
          AZURE_STORAGE_ACCOUNT_URL = var.artifact_account_url
          AZURE_STORAGE_CONTAINER   = var.artifact_container_name
          AZURE_CLIENT_ID           = azurerm_user_assigned_identity.workload["registry"].client_id
          GATE_POLICY_PATH          = "/app/policy/gate.yaml"
          } : {
          CONTROLLER_POLICY_PATH = "/app/policy/rollout.yaml"
        })
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = each.value.secret_env
        content {
          name        = env.key
          secret_name = env.value
        }
      }

      liveness_probe {
        transport        = "HTTP"
        port             = each.value.port
        path             = "/healthz"
        interval_seconds = 10
        timeout          = 5
      }

      readiness_probe {
        transport        = "HTTP"
        port             = each.value.port
        path             = "/readyz"
        interval_seconds = 5
        timeout          = 5
      }
    }
  }

  depends_on = [
    azurerm_role_assignment.pull,
    azurerm_role_assignment.artifact_data,
    azurerm_role_assignment.secret,
  ]
}

resource "azurerm_container_app_job" "migration" {
  name                         = "${var.name}-migrate"
  location                     = var.location
  resource_group_name          = var.resource_group_name
  container_app_environment_id = azurerm_container_app_environment.this.id
  workload_profile_name        = "Consumption"
  replica_timeout_in_seconds   = 300
  replica_retry_limit          = 0
  tags                         = var.tags

  manual_trigger_config {
    parallelism              = 1
    replica_completion_count = 1
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.workload["migration"].id]
  }

  registry {
    server   = var.acr_login_server
    identity = azurerm_user_assigned_identity.workload["migration"].id
  }

  secret {
    name                = local.database_secret_name
    identity            = azurerm_user_assigned_identity.workload["migration"].id
    key_vault_secret_id = var.secret_uris.database_password
  }

  template {
    container {
      name    = "migrate"
      image   = "${var.acr_login_server}/fleet-ops/registry:${var.image_tag}"
      cpu     = 0.25
      memory  = "0.5Gi"
      command = ["alembic"]
      args    = ["upgrade", "head"]

      dynamic "env" {
        for_each = local.database_env
        content {
          name  = env.key
          value = env.value
        }
      }

      env {
        name        = "POSTGRES_PASSWORD"
        secret_name = local.database_secret_name
      }
    }
  }

  depends_on = [
    azurerm_role_assignment.pull,
    azurerm_role_assignment.secret,
  ]
}
