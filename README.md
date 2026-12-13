# InGen Fleet Operations Platform

[![Fleet platform checks](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/actions/workflows/ci.yml?query=branch%3Amain)

This platform delivers signed ONNX models to a simulated robot fleet. It
records which release each robot should run, checks what it actually runs
and restores the previous model when a canary reports degraded health.

[Get v1.0.0 and SBOMs](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/releases/tag/v1.0.0) ·
[10-slide capstone](docs/W08_Capstone_Deck.pdf) · [Watch the demo](week-08/W08_Demo_Recording.mp4) ·
[Evidence](week-08/README.md) · [Runbook](docs/runbook.md)

**Scope.** Run the prototype locally with disposable data. Three application
images have unresolved [scan findings](week-08/RELEASE_SECURITY.md).
Azure validation used provider schemas, policy checks and mock plans because a
company sandbox was unavailable. No personal subscription or cloud deployment
is needed. Physical robot performance and safety remain untested.

## Run the rollout and rollback demo

Use Git, Bash, Make, uv 0.9.6, Python 3.11.14 and a local Linux Docker
engine with Compose v2. The simulator uses `NET_ADMIN` and `netem` inside
containers. Allow ports 8055, 8056, 9105 and 3015 on loopback. The first run
needs access to public dependencies, container images, YOLOS-Tiny and COCO.
This path creates its own disposable services. It runs independently of
the persistent Terraform stack below.

```bash
git clone --branch v1.0.0 https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0.git
cd ingen_fleet_ops_platform_v1.0
make setup
bash week-08/demo.sh prepare
bash week-08/demo.sh both
```

| Step | Expected result |
| --- | --- |
| Clone and enter | A clean checkout of `v1.0.0` with `Makefile` in the current directory. A detached HEAD is expected for a tag. |
| Setup | uv creates `.venv` from `uv.lock` with the model packaging dependencies. |
| Prepare once | 140 images verified, a new development key, matching packaged and signed SHA-256 values, two evaluated fixtures and `Ready for healthy and rollback trials.` |
| Healthy trial | For each digest, a 201 publication, fresh inference, a passing gate and scripted operator approval. The baseline reaches 20/20. The controller progresses through one, five and twenty robots, surviving a restart at 25%. |
| Rollback trial | A fresh fleet starts on baseline. One canary reports degraded health, automatic rollback starts and all 20 report a healthy baseline. Each trial prints its verified evidence path. |

Use `bash week-08/demo.sh rollback` to repeat just the failure case. Keep
the terminal open. During each trial, open [Grafana](http://127.0.0.1:3015/d/ingen-fleet-health/ingen-fleet-health?orgId=1&from=now-5m&to=now&refresh=5s)
and [Recent audit events](http://127.0.0.1:8056/dashboard). Use the operator
key from the printed trial directory's `private/stack.env` privately. Switch
keys between trials. Both use 10% configured loss from agents to the Registry.
The rollback trigger is an injected unhealthy heartbeat. The second fleet
stops after one canary. The previous model stays in the other slot.

Both dashboards stay available for 45 seconds after verification. The runner
then removes that trial's containers, network and volumes. Review `flow.jsonl`
and `healthy.json` or `rollback.json` inside the trial's `evidence/`. Keep
`.week8/` private. See the [presenter guide](week-08/W08_Demo_Guide.md)
for individual commands and [release checks](docs/W08_Release_Validation.md)
for timing definitions, exceptions and recovery steps.

## Architecture

```mermaid
flowchart LR
  Packager["ONNX packaging and signing"] -->|Signed bundle| Registry["Fleet and Artifact Registry"]
  Evaluator["Evaluation and operator approval"] -->|Verdict and approval| Registry
  Registry -->|Verified bundle storage| Store["MinIO locally / Azure Blob target"]
  Registry -->|Fleet state, approvals and audit| Database["PostgreSQL"]
  Controller["Rollout Controller and operator dashboard"] -->|Assignments, stages and audit| Database
  Agent["Robot Agent / local simulator"] -->|Poll, download and heartbeat| Registry
  Registry -->|Metrics from authenticated scrapes| Prometheus["Prometheus"]
  Prometheus --> Grafana["Grafana fleet dashboards"]
```

The controller advances cohorts using fresh Agent observations and holds
rollout state in PostgreSQL. The Agent verifies the manifest signature and
payload digest before activation. A verified previous slot supports recovery
when a health check triggers rollback. [Architecture decisions](docs/adr/)

## Review by week

| Week | Focus | Review and evidence |
| :---: | --- | --- |
| 1 | Architecture, local stack, and CI | [Review](week-01/README.md) · [Stack validation](docs/W01_Validation_Report.md) |
| 2 | Fleet registry, API v1, and robot authentication | [Review](week-02/README.md) · [API contract](docs/W02_API_Contract.md) · [Tests](docs/W02_Test_Report.md) |
| 3 | ONNX packaging and signed artifacts | [Review](week-03/README.md) · [Artifact contract](docs/W03_Artifact_Contract.md) · [PR #2](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/pull/2) |
| 4 | Evaluation gate and regression tests | [Review](week-04/README.md) · [Evaluation results](docs/W04_Evaluation_Report/README.md) · [PR #3](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/pull/3) |
| 5 | Robot Agent, 20-robot simulator, and monitoring | [Review](week-05/README.md) · [Fleet convergence](week-05/evidence/fleet-convergence.json) |
| 6 | Staged rollout, automatic rollback, and dashboard | [Review](week-06/README.md) · [Measured drills](week-06/W06_Drill_Results.md) |
| 7 | Terraform, delivery pipeline, and failure drills | [Review](week-07/README.md) · [Five-drill replay](week-07/evidence/combined-replay.json) · [PR #11](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/pull/11) |
| 8 | v1.0.0 release and capstone | [Review](week-08/README.md) · [Release validation](docs/W08_Release_Validation.md) · [Changelog](CHANGELOG.md) |

[Weekly logs and supporting documents](weekly/README.md)

## Start the complete local stack

Install Git, Python 3.11 or later, Terraform 1.11.3, and Docker Engine or Docker
Desktop with Compose v2. Start Docker before running the commands. The first
run downloads public dependencies and base images.

| Command | What to expect |
| --- | --- |
| `git clone https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0.git` | Git creates the repository directory. |
| `cd ingen_fleet_ops_platform_v1.0` | The shell is at the repository root. |
| `terraform -chdir=infra/terraform/envs/local init -lockfile=readonly` | Terraform initializes the pinned Docker provider. |
| `terraform -chdir=infra/terraform/envs/local apply` | Review the local plan and confirm. A fresh project creates two Terraform resources, applies schema revisions and starts six Docker services. |
| `python3 scripts/week7_local.py check ingen-week7-local` | Liveness, readiness, dashboard and authenticated lists return HTTP 200. The Prometheus Registry scrape reports `up=1`. |

The Registry docs are at [port 8035](http://127.0.0.1:8035/docs), the operator
dashboard at [port 8036](http://127.0.0.1:8036/dashboard), and Grafana at
[port 3005](http://127.0.0.1:3005/d/ingen-fleet-health/ingen-fleet-health).
To connect, enter the operator key privately from the ignored
`.week7/local/ingen-week7-local/compose.env`. The initial fleet is empty.
Use the [five-drill commands](week-07/README.md#rerun-the-failure-drills) to
exercise signed fixtures on 20 simulated robots and the
[rollout commands](week-06/README.md#reproduce-both-drills) to reproduce
automatic rollback.

`terraform -chdir=infra/terraform/envs/local destroy` removes the managed
containers and network and preserves the named Docker volumes.

## Start locally

### Registry-only development stack

Requirements: Docker Engine/Desktop with Compose v2+ and GNU/BSD Make. Run all
commands from this repository's root. First-time image downloads need internet.

```sh
cp .env.example .env  # first setup only; preserve an existing .env
# Set OPERATOR_API_KEY in .env to a newly generated, private development key.
make up
make migrate         # apply Alembic migrations; preserves existing volume data
make ps
curl -i http://127.0.0.1:8000/healthz
curl -i http://127.0.0.1:8000/readyz
```

`make up` builds the registry and starts PostgreSQL, MinIO, and the registry.
Set a strong random `OPERATOR_API_KEY` in the ignored `.env` before starting;
for example, generate one with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`
and copy its output into `.env`. Do not commit or share the key. Changing the
key requires recreating the registry container (`make up`). `make migrate` must
be run after startup on a new database and whenever a new migration is delivered;
health checks only verify dependency connectivity, not that the schema is current.
MinIO is built from checksum-verified official release source because the old
community Docker Hub image is unavailable; the first build may take several minutes.
The API binds only to localhost; PostgreSQL and MinIO stay on the Compose network.
Change `REGISTRY_PORT` in `.env` if localhost port 8000 is already occupied.
The example passwords are disposable local development values, never deployment
credentials. Private `.env` files, virtual environments and downloaded tools are
ignored by Git and excluded from the Docker build context.

`/healthz` checks the API process. `/readyz` executes PostgreSQL `SELECT 1` and an
authenticated MinIO `ListBuckets` operation; either failure returns HTTP 503.
Probes run concurrently with a **4-second overall HTTP deadline**, configurable by
`READINESS_DEADLINE_SECONDS` (> 0, at most 4 seconds). Individual connect/read/query
timeouts default to 2 seconds via `DEPENDENCY_TIMEOUT_SECONDS`. A slow probe yields
HTTP 503 with a `timeout` dependency status without waiting for its blocking call.
A dedicated pool permits at most four actual blocking probes; cancelled requests
do not release worker capacity until the underlying call finishes. Saturation
returns 503 immediately and leaves `/healthz` responsive. Python cannot forcibly
stop an already running thread: socket/query timeouts remain necessary, and a
stuck DNS/library call can retain a slot and delay process exit. The response
deadline bounds HTTP waiting, not the lifetime of the underlying thread.
Responses omit internal connection errors.
`X-Request-ID` is returned to the caller; each registry JSON log line contains a
`request-id` field (`-` for startup/shutdown events outside a request).

```sh
make logs   # recent logs
make db     # PostgreSQL SQL console; use \q to exit
make migrate # apply pending Alembic migrations
make down   # removes this project's containers/network, preserves named volumes
```

The Compose project remains `ingen-fleet-ops`, retaining existing PostgreSQL
exercise data in `ingen-fleet-ops_postgres_data`. Do not use `down -v` unless you
deliberately want to delete local data. MinIO has a separate persistent named volume.

## Development and checks

Dependencies are exact-pinned in `pyproject.toml`, resolved with **uv 0.9.6**, and
fully locked in `uv.lock`. `.python-version` pins **Python 3.11.14**. Install uv
using its [official instructions](https://docs.astral.sh/uv/getting-started/installation/),
then run:

```sh
uv python install 3.11.14
make setup
make check
make openapi-check            # check the committed OpenAPI snapshot
python3 scripts/install_tools.py  # checksum-verifies local tflint/gitleaks binaries
make terraform-check
make secret-scan
python3 scripts/smoke_stack.py    # requires make up; stops/restores MinIO and PostgreSQL
```

`make check` runs Ruff, Black, strict mypy, and pytest. Branch-aware coverage is
reported separately for Agent, Controller, and Registry, with an 85% minimum for
Registry. The combined `coverage.xml` is uploaded by CI. Use `make coverage-report`
to reprint the component totals after a test run. PostgreSQL integration tests
require `REGISTRY_TEST_DATABASE_URL` pointing to an expendable test database;
without it they are skipped. Never point this variable at a production database.
The test report records which checks were actually run. The smoke test checks
HTTP 503 on each dependency outage, HTTP 200 on `/healthz`, and HTTP 200 on
recovery. It never removes volumes or writes fleet data. It briefly interrupts
only this project's two dependencies.

Terraform **1.11.3** validates both Week 7 environments with
`make terraform-check`. The test files use mock providers for plan assertions
and run with backend initialization disabled. The
[Week 7 quickstart](week-07/README.md#start-the-complete-local-stack)
starts the complete local control plane and observability stack through Docker.
The [Azure sandbox configuration](infra/terraform/envs/azure-sandbox/)
documents the official company access required for cloud validation and deployment.

`.github/workflows/ci.yml` runs on every push and pull request with Python,
Terraform, secret-scan, contract, and stack checks. The Week 1 [verified main run](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/actions/runs/40047956211)
passed every gate and real dependency interruption/recovery test for that earlier
commit; it does not establish the result of the current changes. Independent
[Terraform-format](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/actions/runs/40048051402)
and [fake-secret](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/actions/runs/40048051816)
branches failed only their intended gates. Full SHAs and limits are recorded in
[the validation report](docs/W01_Validation_Report.md). The badge tracks current main.

## Layout and scope

`services/registry/` contains the fleet and artifact APIs and database models; `migrations/`
contains Alembic schema changes. `tests/`, `infra/local/`, `infra/terraform/`,
and `scripts/` support validation and local operation. `pipeline/` builds
and signs model artifacts. `agent/` reconciles and activates signed artifacts.
`sim/` runs independent robot agents and injects local faults. `observability/`
provides Prometheus and Grafana configuration. `services/controller/` owns
staged rollout decisions and serves the operator dashboard.
Architecture decisions are in
`docs/adr/`; the [weekly review index](weekly/README.md) links each week’s
deliverables. The [Week 2 API contract and threat model](docs/W02_API_Contract.md)
describe the original fleet endpoints, authentication and examples. Use the OpenAPI snapshots below for current endpoints.
The [Week 3 artifact contract](docs/W03_Artifact_Contract.md) includes the
build, sign, publish, and verify commands. The live OpenAPI specification is at `/openapi.json` and interactive reference at
`/docs`. Run `make migrate` before using the fleet endpoints.

Public commits must exclude company source documents, credentials, signing private
keys, proprietary model weights, and customer footage. Only sanitised engineering
artifacts belong in this repository. Validation evidence distinguishes observed
local and GitHub results from the later fleet and cloud targets.

## Primary references

- [Docker Compose health-aware startup](https://docs.docker.com/compose/how-tos/startup-order/)
- [uv project locking](https://docs.astral.sh/uv/guides/projects/)
- [Pydantic Settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [Psycopg database connections](https://www.psycopg.org/psycopg3/docs/basic/usage.html)
- [MinIO pinned server release](https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z)

MinIO is retained for the personal plan's local-stack parity. This local prototype
does not establish a production support/security policy for the archived upstream
server project; production storage and provider choices need review before cloud use.

## Contracts and configuration

| Area | Reference |
| --- | --- |
| Registry APIs, error responses and authentication | [API contract and threat model](docs/W02_API_Contract.md) · [Registry OpenAPI](docs/openapi-v1.json) |
| Bundle format, manifest, signing and preprocessing | [Artifact contract](docs/W03_Artifact_Contract.md) · [Model card](docs/W03_Model_Card.md) |
| Slice metrics and operator approval | [Gate contract](docs/W04_Gate_Contract.md) · [Evaluation policy](policy/gate.yaml) |
| Rollout state, stage health and operator API | [Rollout policy](policy/rollout.yaml) · [Controller OpenAPI](docs/openapi-controller-v1.json) |
| Registry settings and credential names | [Local environment template](.env.example) · [Settings schema](services/registry/config.py) |
| Deployment, diagnostics and recovery | [Local environment](infra/terraform/envs/local/) · [Company Azure inputs](infra/terraform/envs/azure-sandbox/README.md) · [Runbook](docs/runbook.md) |

### Configuration choices

- **Service ports.** The demo defaults to 8055/8056 (Registry/Controller) and 9105/3015 (Prometheus/Grafana). See the [runner flags](week-08/run_final_demo.py) to override them. Terraform uses [its own inputs](infra/terraform/envs/local/variables.tf). The development stack reads `.env`.
- **Access.** `OPERATOR_API_KEY` authorizes lifecycle and fleet mutations. `EVALUATOR_API_KEY` submits evidence. Use distinct values, individual robot credentials, and public verification keys only in `ARTIFACT_TRUST_DIR`. The simulator generates disposable tokens. Keep the signing key on the build host.
- **Storage.** `POSTGRES_*` configures inventory and audit data. The default `ARTIFACT_STORE_BACKEND=minio` uses `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` and `ARTIFACT_BUCKET`. The Azure alternative requires the account URL, container and managed identity in the linked company configuration.
- **Policies.** The [gate](policy/gate.yaml) allows a two-point mAP drop per applicable slice and 10% p95 growth, with independent floors and regression checks. The [rollout policy](policy/rollout.yaml) sets waves, soak time, sample counts and health limits. [Demo overrides](sim/rollout_drill.py) use an 8 s soak, 105 s stage timeout, 20 s heartbeat age and two samples. `CONTROLLER_TICK_SECONDS` defaults to one second.

## Measured results

| Check | Observed result |
| --- | --- |
| YOLOS-Tiny FP32 parity | Max absolute errors 0.0003242493 (logits) and 0.0000854433 (boxes). Fixed-shape ONNX Runtime CPU p95 64.83 ms on Apple M4 Pro. [Model card](docs/W03_Model_Card.md) |
| Example regression gate | The degraded model lost 10.42 points on the low-light slice and was rejected. The baseline was approved. [Evaluation report](docs/W04_Evaluation_Report/README.md) |
| 20-agent rollout and rollback | Week 7 five-drill replay rolled out to all 20 in 116.982 s with zero duplicate assignments. A separate run with 10% configured loss restored all 20 to baseline in 4.030 s. [Rollout replay](week-07/evidence/combined-replay.json) · [Rollback evidence](week-07/evidence/rollback.json) |
| Week 8 release rehearsal | **94.640 s** for a complete staged rollout and **4.033 s** for a separate canary rollback. Both trials used 10% configured packet loss. Only one of twenty robots ran the failing candidate. [Recorded outcomes](week-08/README.md) |

## Known limits and next steps

The two demo manifests identify the same model bytes. This makes it possible
to test a deployment failure independently of changes in accuracy. The
[separate degraded model](docs/W04_Evaluation_Report/README.md) shows how
the offline evaluation gate blocks a regression. CPU results on the
development laptop do not predict accelerator latency. The sample images
and injected link faults cover only part of the operating conditions.

Before a pilot, resolve or review [image findings](week-08/RELEASE_SECURITY.md),
check hardware latency, memory and safe update windows, and verify networking,
identity and restore procedures in a company sandbox. Test intermittent links
on Aido Rover, indoor update windows on Fari, signed provenance on Sentinel
Prime, accelerator-specific builds on Aido Humanoid and signed content on
Senpai. A 1,000-agent simulator is a scaling target. The measured fleet has 20.

See [release notes](CHANGELOG.md) and [contributor checks](CONTRIBUTING.md).

## License and attribution

Original project code is [MIT licensed](LICENSE). Third-party model, data,
media and service components retain the terms in [NOTICE](NOTICE).
