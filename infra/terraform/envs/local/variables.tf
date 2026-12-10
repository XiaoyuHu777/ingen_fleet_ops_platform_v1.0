variable "project_name" {
  type        = string
  description = "Isolated Compose project and network prefix."
  default     = "ingen-week7-local"
  validation {
    condition     = can(regex("^ingen-week7-[a-z0-9][a-z0-9-]{0,30}$", var.project_name))
    error_message = "Use an isolated project name starting with ingen-week7-."
  }
}

variable "docker_host" {
  type        = string
  description = "Local Docker Engine Unix socket."
  default     = "unix:///var/run/docker.sock"
  validation {
    condition     = startswith(var.docker_host, "unix:///")
    error_message = "Use a local Docker Engine Unix socket."
  }
}

variable "ports" {
  type = object({
    registry   = number
    controller = number
    prometheus = number
    grafana    = number
  })
  description = "Distinct unprivileged loopback ports for local services."
  default     = { registry = 8035, controller = 8036, prometheus = 9095, grafana = 3005 }
  validation {
    condition = (
      length(distinct(values(var.ports))) == 4 &&
      alltrue([for port in values(var.ports) : port >= 1024 && port <= 65535 && floor(port) == port])
    )
    error_message = "Use distinct integer ports from 1024 through 65535."
  }
}
