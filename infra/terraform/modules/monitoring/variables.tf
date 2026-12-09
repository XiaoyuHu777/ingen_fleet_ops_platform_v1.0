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

variable "daily_quota_gb" {
  description = "Positive Log Analytics daily ingestion cap, in GB."
  type        = number

  validation {
    condition     = var.daily_quota_gb > 0
    error_message = "The sandbox needs a positive log ingestion cap."
  }
}
