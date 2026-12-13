variable "name" {
  description = "Short Azure resource name prefix used for the Container Apps."
  type        = string
}

variable "location" {
  description = "Azure region for the Container Apps environment and job."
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

variable "log_analytics_workspace_id" {
  description = "Log Analytics workspace receiving Container Apps logs."
  type        = string
}

variable "apps_subnet_id" {
  description = "Subnet delegated to Microsoft.App/environments."
  type        = string
}

variable "virtual_network_id" {
  description = "VNet that resolves the internal Container Apps environment domain."
  type        = string
}

variable "acr_id" {
  description = "Container Registry ARM resource ID, scoped for image pull identities."
  type        = string
}

variable "acr_login_server" {
  description = "Container Registry hostname used by the image references."
  type        = string
}

variable "image_tag" {
  description = "Full Git SHA of the immutable image release."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.image_tag))
    error_message = "The image tag must be a full lower-case 40 character Git SHA."
  }
}

variable "postgres_fqdn" {
  description = "Private PostgreSQL TLS endpoint."
  type        = string
}

variable "postgres_login" {
  description = "Login provisioned on the sandbox database."
  type        = string
}

variable "postgres_database" {
  description = "Platform database name."
  type        = string
}

variable "artifact_account_url" {
  description = "Blob HTTPS endpoint resolved through VNet private DNS."
  type        = string
}

variable "artifact_container_name" {
  description = "Private artifact container name."
  type        = string
}

variable "artifact_container_id" {
  description = "Blob container ARM ID, scoped for Registry data plane access."
  type        = string
}

variable "key_vault_id" {
  description = "Existing company Key Vault ARM ID with Azure RBAC enabled."
  type        = string
}

variable "secret_uris" {
  description = "Key Vault references. Only URL references cross the module boundary."
  type = object({
    database_password = string
    operator_key      = string
    evaluator_key     = string
    trust_bundle      = string
  })

  validation {
    condition = alltrue([
      for uri in values(var.secret_uris) :
      can(regex("^https://[a-zA-Z0-9-]+[.]vault[.]azure[.]net/secrets/[A-Za-z0-9-]+(/[A-Za-z0-9]+)?$", uri))
    ])
    error_message = "Supply HTTPS Azure Key Vault secret URLs with an optional version."
  }
}
