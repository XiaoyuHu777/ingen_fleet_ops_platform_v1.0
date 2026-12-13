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

variable "virtual_network_id" {
  description = "VNet linked to the Blob private DNS zone."
  type        = string
}

variable "private_endpoints_subnet_id" {
  description = "Subnet where the Blob private endpoint is placed."
  type        = string
}

variable "container_name" {
  description = "Private Azure Blob container for signed bundles."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$", var.container_name)) && !strcontains(var.container_name, "--")
    error_message = "Use a valid 3–63 character lowercase Azure Blob container name."
  }
}

variable "log_analytics_workspace_id" {
  description = "Workspace receiving Blob read, write and delete events."
  type        = string
}
