# Week 7 infrastructure and reliability

The Week 7 delivery covers repeatable local deployment, Azure infrastructure
configuration, release validation, and five measured failure drills. The Azure
configuration uses provider-schema validation and mocked Terraform plans. No
company sandbox is available for a live Azure deployment.

| Deliverable | Review evidence |
| --- | --- |
| Terraform | [Local environment](../infra/terraform/envs/local/) · [Azure sandbox and prerequisites](../infra/terraform/envs/azure-sandbox/README.md) · [Six reusable modules](../infra/terraform/modules/) |
| Delivery pipeline | [GitHub Actions](../.github/workflows/release.yml) · [PR plan comments](../.github/workflows/terraform-plan-comment.yml) · [Image scan](evidence/trivy-local.json) |
| Local deployment | [Five-command quickstart](#start-the-complete-local-stack) · [Clean-clone result](evidence/local-deployment.json) |
| Failure drills | [Drill report](../docs/W07_Drill_Report.docx) · [Operational runbook](../docs/runbook.md) · [Reproduction](#rerun-the-failure-drills) · [54-second demo](W07_Demo_Recording.mp4) |
| Weekly record | [Decision log](../weekly/Wk-07-Log.md) |

## Start the complete local stack

Prerequisites are Git, Python 3.11 or later, Terraform 1.11.3, and a running local Docker
Engine or Docker Desktop with Compose v2. The first run fetches public
dependencies and images. The default project is `ingen-week7-local`.

```sh
git clone https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0.git
cd ingen_fleet_ops_platform_v1.0
terraform -chdir=infra/terraform/envs/local init -lockfile=readonly
terraform -chdir=infra/terraform/envs/local apply
python3 scripts/week7_local.py check ingen-week7-local
```

Apply creates an isolated Docker network, generates local credentials, applies
the Alembic migrations, and starts PostgreSQL, MinIO, Registry, Controller,
Prometheus, and Grafana. The last command checks liveness, dependency
readiness, the dashboard, authenticated API lists, and the Registry scrape.
It prints only endpoint names and statuses.

| Service | Local URL |
| --- | --- |
| Registry API documentation | http://127.0.0.1:8035/docs |
| Operator dashboard | http://127.0.0.1:8036/dashboard |
| Prometheus | http://127.0.0.1:9095/targets |
| Grafana fleet health | http://127.0.0.1:3005/d/ingen-fleet-health/ingen-fleet-health |

The dashboard takes the `OPERATOR_API_KEY` from
`.week7/local/ingen-week7-local/compose.env`. Grafana shows a zero-robot
fleet on first start. The drills enroll the simulator separately and load signed
fixtures. Terraform controls the Docker network and Compose lifecycle. Compose
continues to define the services, and the private run directory keeps credentials
out of Terraform state. If the default ports are in use, set `TF_VAR_ports` to
a JSON object with distinct `registry`, `controller`, `prometheus`, and
`grafana` ports. Supply the same object as `W07_PORTS` for the separate smoke check.

To remove the local containers and network, run
`terraform -chdir=infra/terraform/envs/local destroy`. It preserves the
project's named data volumes and generated local configuration.

## Rerun the failure drills

Prepare `.week6/fixtures`, `.week3/keys/public`, and the frozen Week 4 data by
following the [Week 6 fixture setup](../week-06/README.md#reproduce-both-drills).
Use a new project name and run directory for each run. The command creates an
isolated 20-agent fleet and removes that project's containers and volumes at
the end. It records the checks and elapsed times in the requested JSON.

```sh
.venv/bin/python -m sim.week7_drill \
  --fixtures .week6/fixtures --trust .week3/keys/public \
  --run-dir .week7/reliability --project ingen-w07-reliability \
  --registry-port 8045 --controller-port 8046 \
  --report .week7/reliability-results.json
```

The five cases cover PostgreSQL failure during rollout, MinIO failure during a
persisted download, Ed25519 key rotation, abrupt Controller exit mid-stage,
and corrupted bundle rejection. Use the [Week 6 rollback scenario](../week-06/README.md#reproduce-both-drills)
for the separate injected-health-regression measurement under packet loss.

| Reliability check | Observed result |
| --- | --- |
| PostgreSQL outage at 5% | Both readiness endpoints returned 503. After restart they recovered in 0.433 s with the same rollout and assignment. |
| MinIO outage during download | The Agent retained its baseline and resumed at 573,440 bytes. It reported the candidate healthy 27.134 s after MinIO restarted. |
| Controller crash at 25% | The container exited with 137. It became ready in 2.480 s and preserved the rollout and five assignments. |
| Corrupted or unsigned upload | Both requests returned 422 with no matching artifact record. The verified original returned 201. |
| Signing-key rotation | A fresh pilot activated the new signed version in 5.330 s, then rejected the retired key and kept the new version active. |
| Safety target remeasurement | The interrupted 20-agent rollout completed in 119.042 s, and the complete replay took 116.982 s. Both had zero duplicate assignments. A separate 20-agent run with 10% configured packet loss rolled back all 20 in 4.030 s. |

The first combined trial captured four cases and the completed rollout before
the Registry connection dropped during rotation. A fresh one-agent trial
proved rotation independently. The harness now stops the 19 idle Agent
containers before rotating the pilot. A second combined trial passed all five.
[First trial](evidence/reliability.json) · [Rotation pilot](evidence/signing-key-rotation.json) ·
[Complete replay](evidence/combined-replay.json) · [Rollback](evidence/rollback.json)

## Validate the delivery workflow

The standalone Week 7 branch passed **126 Python tests**, including the
PostgreSQL cases. Registry branch-aware coverage was **90.59%**. Ruff, Black,
strict mypy and both OpenAPI snapshot checks passed.

Run `make terraform-check` with the pinned Terraform and TFLint binaries.
Both environment roots initialize with backend access disabled and run native
Terraform test plans. The release workflow also enforces Checkov policy and
exercises a public-Blob fixture that must fail the policy gate. It builds
Registry, Controller, and Agent images tagged with the Git commit SHA and
produces Trivy scan reports. Pull requests get a mocked plan summary. The
comment workflow posts it after that workflow is available on the default branch.
The local Trivy scan records findings by severity and image ID.

Actual Azure operations require the company subscription, OIDC identity, state
backend, Key Vault, and a protected GitHub environment. The steps and inputs
are in the [Azure sandbox guide](../infra/terraform/envs/azure-sandbox/README.md).
The checked-in tests exercise the deployment shape without subscription access.
