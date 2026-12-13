# Run these targets from the project root.
.DEFAULT_GOAL := help

COMPOSE := docker compose --env-file .env -f infra/local/compose.yaml
UV ?= $(if $(wildcard .tools/bootstrap/bin/uv),.tools/bootstrap/bin/uv,uv)
RUN := UV_PYTHON_INSTALL_DIR="$(CURDIR)/.tools/python" UV_CACHE_DIR="$(CURDIR)/.uv-cache" $(UV) run --frozen
TFLINT ?= $(if $(wildcard .tools/bin/tflint),.tools/bin/tflint,tflint)
GITLEAKS ?= $(if $(wildcard .tools/bin/gitleaks),.tools/bin/gitleaks,gitleaks)

.PHONY: help up ps logs db down migrate setup lint typecheck test coverage-report check terraform-check secret-scan openapi-check

help:
	@printf '%s\n' \
	  'make up    Start the local stack and wait for health checks.' \
	  'make ps    Show service status.' \
	  'make logs  Show the last 50 log lines per service.' \
	  'make db    Open the PostgreSQL SQL console.' \
	  'make migrate  Apply registry database migrations.' \
	  'make down  Remove this stack; keep its named data volumes.' \
	  'make setup Install locked Python dependencies with uv (including packaging and evaluation).' \
	  'make check Run Python lint, format, types, and tests.' \
	  'make terraform-check Validate Terraform and run credential-free plan tests.' \
	  'make secret-scan Scan public-safe source files with gitleaks.'

up:
	$(COMPOSE) up -d --build --wait

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs --tail=50

db:
	$(COMPOSE) exec postgres sh -c 'exec psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

down:
	$(COMPOSE) down

migrate:
	$(COMPOSE) exec registry alembic upgrade head

setup:
	UV_PYTHON_INSTALL_DIR="$(CURDIR)/.tools/python" UV_CACHE_DIR="$(CURDIR)/.uv-cache" $(UV) sync --frozen --group packaging

lint:
	$(RUN) ruff check agent pipeline services migrations tests scripts eval sim
	$(RUN) black --check agent pipeline services migrations tests scripts eval sim

typecheck:
	$(RUN) --group robot mypy

test:
	$(RUN) --group robot pytest
	$(MAKE) coverage-report

coverage-report:
	@printf '\nBranch-aware coverage by component (%%)\n'
	@printf 'Agent: '; $(RUN) --group robot coverage report --include='agent/*' --format=total --precision=2
	@printf 'Controller: '; $(RUN) --group robot coverage report --include='services/controller/*' --format=total --precision=2
	@printf 'Registry (minimum 85%%): '; $(RUN) --group robot coverage report --include='services/registry/*' --format=total --precision=2 --fail-under=85

check: lint typecheck test

terraform-check:
	terraform fmt -check -recursive infra/terraform
	@set -e; \
	for environment in local azure-sandbox; do \
		root=infra/terraform/envs/$$environment; \
		terraform -chdir=$$root init -backend=false -input=false -lockfile=readonly; \
		terraform -chdir=$$root validate; \
		terraform -chdir=$$root test; \
		$(TFLINT) --chdir=$$root --config="$(CURDIR)/infra/terraform/.tflint.hcl"; \
	done

secret-scan:
	$(GITLEAKS) dir . --config .gitleaks.toml --redact --no-banner

openapi-check:
	$(RUN) python -m scripts.openapi_snapshot --check
