# Sandbox network

Provides dedicated Azure Container Apps, PostgreSQL and private endpoint subnets. The environment supplies the address space. Each subnet has an NSG and the two compute subnets have distinct service delegations.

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
| [azurerm_network_security_group.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/network_security_group) | resource |
| [azurerm_subnet.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/subnet) | resource |
| [azurerm_subnet_network_security_group_association.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/subnet_network_security_group_association) | resource |
| [azurerm_virtual_network.this](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/virtual_network) | resource |

## Inputs

| Name | Description | Type | Default | Required |
|------|-------------|------|---------|:--------:|
| <a name="input_address_space"></a> [address\_space](#input\_address\_space) | An IPv4 VNet CIDR between /16 and /20, split into dedicated subnets. | `string` | n/a | yes |
| <a name="input_location"></a> [location](#input\_location) | Azure region for the regional resources. | `string` | n/a | yes |
| <a name="input_name"></a> [name](#input\_name) | Azure-compatible resource name or prefix supplied by the environment. | `string` | n/a | yes |
| <a name="input_resource_group_name"></a> [resource\_group\_name](#input\_resource\_group\_name) | Name of the sandbox resource group. | `string` | n/a | yes |
| <a name="input_tags"></a> [tags](#input\_tags) | Owner, environment, cost centre and UTC expiry applied to taggable resources. | `map(string)` | n/a | yes |

## Outputs

| Name | Description |
|------|-------------|
| <a name="output_apps_subnet_id"></a> [apps\_subnet\_id](#output\_apps\_subnet\_id) | Subnet delegated to Microsoft.App/environments. |
| <a name="output_database_subnet_id"></a> [database\_subnet\_id](#output\_database\_subnet\_id) | Subnet delegated to Microsoft.DBforPostgreSQL/flexibleServers. |
| <a name="output_id"></a> [id](#output\_id) | VNet resource ID, for private DNS links. |
| <a name="output_private_endpoints_subnet_id"></a> [private\_endpoints\_subnet\_id](#output\_private\_endpoints\_subnet\_id) | Subnet hosting the Blob private endpoint. |
<!-- END_TF_DOCS -->
