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
  description = "VNet linked to the private PostgreSQL DNS zone."
  type        = string
}

variable "delegated_subnet_id" {
  description = "Subnet delegated to Microsoft.DBforPostgreSQL/flexibleServers."
  type        = string
}

variable "administrator_login" {
  description = "Sandbox PostgreSQL administrator login name."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{2,30}$", var.administrator_login))
    error_message = "Use 3–31 lowercase letters, digits and underscores, starting with a letter."
  }
}

variable "administrator_password" {
  description = "Write-only administrator password read from the company-approved secret source."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "password_version" {
  description = "Increment when rotating the password for the write-only provider field."
  type        = number

  validation {
    condition     = var.password_version >= 1 && floor(var.password_version) == var.password_version
    error_message = "Password version must be a positive integer."
  }
}

variable "database_name" {
  description = "Name of the platform database on the sandbox server."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{2,30}$", var.database_name))
    error_message = "Use 3–31 lowercase letters, digits and underscores, starting with a letter."
  }
}

variable "log_analytics_workspace_id" {
  description = "Log Analytics workspace receiving PostgreSQL logs."
  type        = string
}
