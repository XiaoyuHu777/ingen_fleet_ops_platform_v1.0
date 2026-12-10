terraform {
  required_version = ">= 1.11.0, < 2.0.0"
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "4.7.0"
    }
  }
}

provider "docker" {
  host = var.docker_host
}

locals {
  repository = abspath("${path.module}/../../../..")
  stack_files = [
    ".dockerignore",
    "alembic.ini",
    "infra/local/compose.yaml",
    "infra/local/minio.Dockerfile",
    "infra/local/rollout.compose.yaml",
    "infra/local/terraform.compose.yaml",
    "pyproject.toml",
    "uv.lock",
    "scripts/week7_local.py",
  ]
  source_files = flatten([
    for directory in ["agent", "migrations", "observability", "policy", "services"] : [
      for file in sort(tolist(fileset("${local.repository}/${directory}", "**"))) :
      "${directory}/${file}" if !strcontains(file, "__pycache__/") && !endswith(file, ".pyc")
    ]
  ])
  compose_digest = sha256(jsonencode({
    for file in concat(local.stack_files, local.source_files) :
    file => filesha256("${local.repository}/${file}")
  }))
}

resource "docker_network" "fleet" {
  name = "${var.project_name}-network"
  labels {
    label = "ingen.fleet.environment"
    value = "local"
  }
}

# Compose remains the single definition of the local fleet stack. Terraform
# owns its network and lifecycle, while credentials stay in the local run directory.
resource "terraform_data" "compose" {
  input = {
    repository  = local.repository
    project     = var.project_name
    docker_host = var.docker_host
    network     = docker_network.fleet.name
    ports       = var.ports
  }

  triggers_replace = [docker_network.fleet.id, local.compose_digest, var.project_name, var.ports, var.docker_host]

  provisioner "local-exec" {
    command = "python3 \"$W07_ROOT/scripts/week7_local.py\" up \"$W07_PROJECT\""
    environment = {
      W07_ROOT    = self.input.repository
      W07_PROJECT = self.input.project
      DOCKER_HOST = self.input.docker_host
      W07_NETWORK = self.input.network
      W07_PORTS   = jsonencode(self.input.ports)
    }
  }

  provisioner "local-exec" {
    when    = destroy
    command = "python3 \"$W07_ROOT/scripts/week7_local.py\" down \"$W07_PROJECT\""
    environment = {
      W07_ROOT    = self.input.repository
      W07_PROJECT = self.input.project
      DOCKER_HOST = self.input.docker_host
      W07_NETWORK = self.input.network
      W07_PORTS   = jsonencode(self.input.ports)
    }
  }
}
