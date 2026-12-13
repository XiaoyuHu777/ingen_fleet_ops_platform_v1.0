variable "name" {
  description = "Azure-compatible resource name or prefix supplied by the environment."
  type        = string
}

variable "location" {
  description = "Azure region for the regional resources."
  type        = string
}

variable "resource_group_name" {
  description = "Name of the sandbox resource group."
  type        = string
}

variable "tags" {
  description = "Owner, environment, cost centre and UTC expiry applied to taggable resources."
  type        = map(string)
}

variable "address_space" {
  description = "An IPv4 VNet CIDR between /16 and /20, split into dedicated subnets."
  type        = string

  validation {
    condition     = can(cidrnetmask(var.address_space)) && can(regex("/(16|17|18|19|20)$", var.address_space))
    error_message = "Use an IPv4 CIDR with a /16 to /20 prefix."
  }
}
