# Artifact Blob Storage

Provisions a private artifact container with a private endpoint, linked DNS, Entra-only data access, versioning and soft-delete retention. Blob service diagnostics capture reads, writes and deletes.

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
| [azurerm_monitor_diagnostic_setting.blob](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/monitor_diagnostic_setting) | resource |
| [azurerm_private_dns_zone.blob](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/private_dns_zone) | resource |
| [azurerm_private_dns_zone_virtual_network_link.blob](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/private_dns_zone_virtual_network_link) | resource |
| [azurerm_private_endpoint.blob](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/private_endpoint) | resource |
| [azurerm_storage_account.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/storage_account) | resource |
| [azurerm_storage_container.artifacts](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/storage_container) | resource |

## Inputs

| Name | Description | Type | Default | Required |
|------|-------------|------|---------|:--------:|
| <a name="input_container_name"></a> [container\_name](#input\_container\_name) | Private Azure Blob container for signed bundles. | `string` | n/a | yes |
| <a name="input_location"></a> [location](#input\_location) | Azure region for the regional resources. | `string` | n/a | yes |
| <a name="input_log_analytics_workspace_id"></a> [log\_analytics\_workspace\_id](#input\_log\_analytics\_workspace\_id) | Workspace receiving Blob read, write and delete events. | `string` | n/a | yes |
| <a name="input_name"></a> [name](#input\_name) | Azure-compatible resource name or prefix supplied by the environment. | `string` | n/a | yes |
| <a name="input_private_endpoints_subnet_id"></a> [private\_endpoints\_subnet\_id](#input\_private\_endpoints\_subnet\_id) | Subnet where the Blob private endpoint is placed. | `string` | n/a | yes |
| <a name="input_resource_group_name"></a> [resource\_group\_name](#input\_resource\_group\_name) | Name of the sandbox resource group. | `string` | n/a | yes |
| <a name="input_tags"></a> [tags](#input\_tags) | Owner, environment, cost centre and UTC expiry applied to taggable resources. | `map(string)` | n/a | yes |
| <a name="input_virtual_network_id"></a> [virtual\_network\_id](#input\_virtual\_network\_id) | VNet linked to the Blob private DNS zone. | `string` | n/a | yes |

## Outputs

| Name | Description |
|------|-------------|
| <a name="output_account_url"></a> [account\_url](#output\_account\_url) | Blob HTTPS endpoint, resolved to the private endpoint by VNet clients. |
| <a name="output_container_id"></a> [container\_id](#output\_container\_id) | Container ARM ID, for the Registry managed identity scope. |
| <a name="output_container_name"></a> [container\_name](#output\_container\_name) | Private container holding signed artifacts. |
<!-- END_TF_DOCS -->
