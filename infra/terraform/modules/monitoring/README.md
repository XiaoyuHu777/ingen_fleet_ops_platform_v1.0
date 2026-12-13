# Log Analytics

Provides the central workspace for Container Apps logs and diagnostic settings. The environment supplies a positive daily ingestion cap.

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
| [azurerm_log_analytics_workspace.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/log_analytics_workspace) | resource |

## Inputs

| Name | Description | Type | Default | Required |
|------|-------------|------|---------|:--------:|
| <a name="input_daily_quota_gb"></a> [daily\_quota\_gb](#input\_daily\_quota\_gb) | Positive Log Analytics daily ingestion cap, in GB. | `number` | n/a | yes |
| <a name="input_location"></a> [location](#input\_location) | Azure region for the regional resources. | `string` | n/a | yes |
| <a name="input_name"></a> [name](#input\_name) | Azure-compatible resource name or prefix supplied by the environment. | `string` | n/a | yes |
| <a name="input_resource_group_name"></a> [resource\_group\_name](#input\_resource\_group\_name) | Name of the sandbox resource group. | `string` | n/a | yes |
| <a name="input_tags"></a> [tags](#input\_tags) | Owner, environment, cost centre and UTC expiry applied to taggable resources. | `map(string)` | n/a | yes |

## Outputs

| Name | Description |
|------|-------------|
| <a name="output_workspace_id"></a> [workspace\_id](#output\_workspace\_id) | Resource ID for Container Apps and diagnostic settings. |
<!-- END_TF_DOCS -->
