# Contributing

Start with a clean branch from `main`. Use Python 3.11.14 and uv 0.9.6.
Docker Compose v2 and Terraform 1.11.3 are needed for integration checks.
See the [local demo](README.md#run-the-rollout-and-rollback-demo) for the
Linux network capabilities and public inputs.

```sh
make setup
make check
make openapi-check
python3 scripts/install_tools.py
make terraform-check
make secret-scan
```

Use a disposable PostgreSQL database in `REGISTRY_TEST_DATABASE_URL` to
include integration tests. Without it, those tests skip. Report any skips
and all three coverage totals. Only Registry has an enforced 85% floor.
The [CI workflow](.github/workflows/ci.yml) exercises real dependencies,
model packaging, the gate, fleet drills and API compatibility.

Keep existing [ADRs](docs/adr/) as dated decisions. Record a superseding
decision and migration path for any contract change. Update both schemas
with `.venv/bin/python -m scripts.openapi_snapshot` when appropriate. Ship a
migration for every database schema change. Include a reproducible test
and sanitized observations with the PR, plus a mock plan for Terraform edits.
Keep credentials, private keys, downloaded weights, live images and
Terraform state outside version control. Review the [security notes](week-08/RELEASE_SECURITY.md)
before any deployment. The capstone requires no Azure access.
