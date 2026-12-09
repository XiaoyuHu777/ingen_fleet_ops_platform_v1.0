# Container Registry

Provides a Standard ACR with authenticated image access and audit logs. The release principal pushes scanned SHA-tagged images and workload identities pull from ACR. Sandbox-specific policy exceptions and their reasons are inline in the Terraform configuration.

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
| [azurerm_container_registry.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/container_registry) | resource |
| [azurerm_monitor_diagnostic_setting.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/monitor_diagnostic_setting) | resource |

## Inputs

| Name | Description | Type | Default | Required |
|------|-------------|------|---------|:--------:|
| <a name="input_location"></a> [location](#input\_location) | Azure region for the regional resources. | `string` | n/a | yes |
| <a name="input_log_analytics_workspace_id"></a> [log\_analytics\_workspace\_id](#input\_log\_analytics\_workspace\_id) | Workspace receiving registry authentication and repository events. | `string` | n/a | yes |
| <a name="input_name"></a> [name](#input\_name) | Azure-compatible resource name or prefix supplied by the environment. | `string` | n/a | yes |
| <a name="input_resource_group_name"></a> [resource\_group\_name](#input\_resource\_group\_name) | Name of the sandbox resource group. | `string` | n/a | yes |
| <a name="input_tags"></a> [tags](#input\_tags) | Owner, environment, cost centre and UTC expiry applied to taggable resources. | `map(string)` | n/a | yes |

## Outputs

| Name | Description |
|------|-------------|
| <a name="output_id"></a> [id](#output\_id) | Registry ARM resource ID, for scoped role assignments. |
| <a name="output_login_server"></a> [login\_server](#output\_login\_server) | Registry host to qualify image references. |
| <a name="output_name"></a> [name](#output\_name) | Registry short name passed to az acr login. |
<!-- END_TF_DOCS -->
