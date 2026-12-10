variable "subscription_id" {
  description = "Explicit company sandbox subscription GUID. Used as the AzureRM target and to derive globally unique names."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "Supply a valid Azure subscription GUID."
  }
}

variable "name_prefix" {
  description = "Short DNS-safe name for this independently disposable sandbox."
  type        = string
  default     = "ingen-sandbox"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,14}[a-z0-9]$", var.name_prefix)) && !strcontains(var.name_prefix, "--")
    error_message = "Use 4–16 lowercase letters, digits and single hyphens, starting with a letter."
  }
}

variable "location" {
  description = "Azure region where the company has approved the sandbox."
  type        = string
  default     = "eastus"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{2,29}$", var.location))
    error_message = "Use an Azure location code such as eastus."
  }
}

variable "tags" {
  description = "Company ownership, environment, cost allocation and destruction date metadata."
  type = object({
    owner       = string
    env         = string
    cost-centre = string
    expiry      = string
  })

  validation {
    condition = (
      trimspace(var.tags.owner) != "" &&
      var.tags.env == "azure-sandbox" &&
      trimspace(var.tags["cost-centre"]) != "" &&
      can(formatdate("YYYY-MM-DD", "${var.tags.expiry}T00:00:00Z"))
    )
    error_message = "Set owner, cost-centre, env=azure-sandbox, and an expiry in YYYY-MM-DD format."
  }
}

variable "address_space" {
  description = "Private IPv4 CIDR for the sandbox VNet."
  type        = string
  default     = "10.42.0.0/20"

  validation {
    condition     = can(cidrnetmask(var.address_space)) && can(regex("/(16|17|18|19|20)$", var.address_space))
    error_message = "Use an IPv4 CIDR with a /16 to /20 prefix that does not overlap connected networks."
  }
}

variable "image_tag" {
  description = "Git SHA of the Registry and Controller images in the sandbox ACR."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.image_tag))
    error_message = "Use the full 40-character Git SHA."
  }
}

variable "deploy_apps" {
  description = "Disable only on the initial foundation-only deployment to create ACR before the first image push."
  type        = bool
  default     = true
}

variable "postgres_admin_password" {
  description = "Ephemeral sandbox database administrator password, matching the separately provisioned Key Vault value."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.postgres_admin_password) >= 16
    error_message = "Supply a PostgreSQL password at least 16 characters long."
  }
}

variable "postgres_password_version" {
  description = "Version counter for the write-only database password. Increment only during coordinated rotation."
  type        = number
  default     = 1

  validation {
    condition     = var.postgres_password_version >= 1 && floor(var.postgres_password_version) == var.postgres_password_version
    error_message = "Password version must be a positive integer."
  }
}

variable "key_vault_id" {
  description = "ARM resource ID of the company Key Vault that contains the sandbox secret references."
  type        = string

  validation {
    condition     = can(regex("^/subscriptions/[0-9a-fA-F-]{36}/resourceGroups/[^/]+/providers/Microsoft.KeyVault/vaults/[A-Za-z0-9-]+$", var.key_vault_id))
    error_message = "Supply a complete Azure Key Vault ARM resource ID."
  }
}

variable "postgres_password_secret_uri" {
  description = "HTTPS Key Vault URI containing exactly the sandbox administrator password."
  type        = string
}

variable "operator_key_secret_uri" {
  description = "HTTPS Key Vault URI for the platform operator API key shared by Registry and Controller."
  type        = string
}

variable "evaluator_key_secret_uri" {
  description = "HTTPS Key Vault URI for the separate evaluator API key."
  type        = string
}

variable "trust_bundle_secret_uri" {
  description = "HTTPS Key Vault URI whose value is a JSON object mapping artifact signing key IDs to public PEMs."
  type        = string
}

variable "log_daily_quota_gb" {
  description = "Maximum daily Log Analytics ingestion, in GB."
  type        = number
  default     = 0.1

  validation {
    condition     = var.log_daily_quota_gb >= 0.1
    error_message = "Set a Log Analytics daily ingestion cap of at least 0.1 GB."
  }
}
