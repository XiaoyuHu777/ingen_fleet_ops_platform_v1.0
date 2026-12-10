# Application hosting

Hosts Registry and Controller in an internal Azure Container Apps environment. Per-workload managed identities pull images and read scoped Key Vault references. Only Registry receives the artifact container grant. A manual migration job runs Alembic from the release's Registry image.

<!-- BEGIN_TF_DOCS -->
## Requirements

| Name | Version |
|------|---------|
| <a name="requirement_terraform"></a> [terraform](#requirement\_terraform) | >= 1.11.0 |
| <a name="requirement_azurerm"></a> [azurerm](#requirement\_azurerm) | >= 4.62.0, < 5.0.0 |

## Providers

| Name | Version |
|------|---------|
| <a name="provider_azurerm"></a> [azurerm](#provider\_azurerm) | >= 4.62.0, < 5.0.0 |

## Modules

No modules.

## Resources

| Name | Type |
|------|------|
| [azurerm_container_app.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/container_app) | resource |
| [azurerm_container_app_environment.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/container_app_environment) | resource |
| [azurerm_container_app_job.migration](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/container_app_job) | resource |
| [azurerm_private_dns_a_record.apps](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/private_dns_a_record) | resource |
| [azurerm_private_dns_zone.apps](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/private_dns_zone) | resource |
| [azurerm_private_dns_zone_virtual_network_link.apps](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/private_dns_zone_virtual_network_link) | resource |
| [azurerm_role_assignment.artifact_data](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/role_assignment) | resource |
| [azurerm_role_assignment.pull](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/role_assignment) | resource |
| [azurerm_role_assignment.secret](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/role_assignment) | resource |
| [azurerm_user_assigned_identity.workload](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/user_assigned_identity) | resource |

## Inputs

| Name | Description | Type | Default | Required |
|------|-------------|------|---------|:--------:|
| <a name="input_acr_id"></a> [acr\_id](#input\_acr\_id) | Container Registry ARM resource ID, scoped for image pull identities. | `string` | n/a | yes |
| <a name="input_acr_login_server"></a> [acr\_login\_server](#input\_acr\_login\_server) | Container Registry hostname used by the image references. | `string` | n/a | yes |
| <a name="input_apps_subnet_id"></a> [apps\_subnet\_id](#input\_apps\_subnet\_id) | Subnet delegated to Microsoft.App/environments. | `string` | n/a | yes |
| <a name="input_artifact_account_url"></a> [artifact\_account\_url](#input\_artifact\_account\_url) | Blob HTTPS endpoint resolved through VNet private DNS. | `string` | n/a | yes |
| <a name="input_artifact_container_id"></a> [artifact\_container\_id](#input\_artifact\_container\_id) | Blob container ARM ID, scoped for Registry data plane access. | `string` | n/a | yes |
| <a name="input_artifact_container_name"></a> [artifact\_container\_name](#input\_artifact\_container\_name) | Private artifact container name. | `string` | n/a | yes |
| <a name="input_image_tag"></a> [image\_tag](#input\_image\_tag) | Full Git SHA of the immutable image release. | `string` | n/a | yes |
| <a name="input_key_vault_id"></a> [key\_vault\_id](#input\_key\_vault\_id) | Existing company Key Vault ARM ID with Azure RBAC enabled. | `string` | n/a | yes |
| <a name="input_location"></a> [location](#input\_location) | Azure region for the Container Apps environment and job. | `string` | n/a | yes |
| <a name="input_log_analytics_workspace_id"></a> [log\_analytics\_workspace\_id](#input\_log\_analytics\_workspace\_id) | Log Analytics workspace receiving Container Apps logs. | `string` | n/a | yes |
| <a name="input_name"></a> [name](#input\_name) | Short Azure resource name prefix used for the Container Apps. | `string` | n/a | yes |
| <a name="input_postgres_database"></a> [postgres\_database](#input\_postgres\_database) | Platform database name. | `string` | n/a | yes |
| <a name="input_postgres_fqdn"></a> [postgres\_fqdn](#input\_postgres\_fqdn) | Private PostgreSQL TLS endpoint. | `string` | n/a | yes |
| <a name="input_postgres_login"></a> [postgres\_login](#input\_postgres\_login) | Login provisioned on the sandbox database. | `string` | n/a | yes |
| <a name="input_resource_group_name"></a> [resource\_group\_name](#input\_resource\_group\_name) | Name of the sandbox resource group. | `string` | n/a | yes |
| <a name="input_secret_uris"></a> [secret\_uris](#input\_secret\_uris) | Key Vault references. Only URL references cross the module boundary. | <pre>object({<br/>    database_password = string<br/>    operator_key      = string<br/>    evaluator_key     = string<br/>    trust_bundle      = string<br/>  })</pre> | n/a | yes |
| <a name="input_tags"></a> [tags](#input\_tags) | Owner, environment, cost centre and UTC expiry applied to taggable resources. | `map(string)` | n/a | yes |
| <a name="input_virtual_network_id"></a> [virtual\_network\_id](#input\_virtual\_network\_id) | VNet that resolves the internal Container Apps environment domain. | `string` | n/a | yes |

## Outputs

| Name | Description |
|------|-------------|
| <a name="output_controller_url"></a> [controller\_url](#output\_controller\_url) | HTTPS endpoint for the Controller API and dashboard, reachable from the VNet. |
| <a name="output_migration_job_name"></a> [migration\_job\_name](#output\_migration\_job\_name) | Name of the manually triggered Alembic migration job. |
| <a name="output_registry_url"></a> [registry\_url](#output\_registry\_url) | HTTPS endpoint for the Registry API, reachable from the VNet. |
<!-- END_TF_DOCS -->
