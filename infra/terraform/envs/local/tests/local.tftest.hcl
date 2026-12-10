mock_provider "docker" {}

run "isolated_compose_network" {
  command = plan

  assert {
    condition     = docker_network.fleet.name == "ingen-week7-local-network"
    error_message = "The Compose stack must have a project-scoped Docker network."
  }

  assert {
    condition     = output.urls.controller == "http://127.0.0.1:8036"
    error_message = "The default Controller URL must be loopback-only."
  }
}

run "reject_duplicate_ports" {
  command = plan

  variables {
    ports = { registry = 8035, controller = 8035, prometheus = 9095, grafana = 3005 }
  }

  expect_failures = [var.ports]
}
