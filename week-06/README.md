# Week 6 Staged Rollout and Automatic Rollback

[Project home](../README.md) · [Week 5](../week-05/README.md) · [Weekly index](../weekly/README.md)

| Deliverable | Evidence |
| --- | --- |
| W06 Rollout Controller | [Controller](../services/controller/), [PostgreSQL migration](../migrations/versions/0004_rollout_controller.py), [policy](../policy/rollout.yaml), [OpenAPI](../docs/openapi-controller-v1.json), [ADR 0004](../docs/adr/0004-rollout-controller.md), [controller PR #8](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/pull/8), [Agent rollback PR #7](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/pull/7) |
| W06 Dashboard | [Operator dashboard](../services/controller/dashboard_assets/), [live loopback dashboard](http://127.0.0.1:8001/dashboard) |
| W06 Rollout Documentation | [Design document](../docs/W06_Rollout_Documentation.docx) |
| W06 Drill Results | [Measured outcomes](W06_Drill_Results.md), [healthy run](evidence/healthy.json), [automatic rollback](evidence/rollback.json), [re-runnable drill](../sim/rollout_drill.py) |
| W06 Demo Recording | [Screen recording](W06_Demo_Recording.mp4) |
| Weekly log and checks | [Decision log](../weekly/Wk-06-Log.md), [Image scan](evidence/image-scan.json), [CI workflow](../.github/workflows/ci.yml), [GitHub Actions](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/actions/workflows/ci.yml) |

## Reproduce both drills

Requirements are the same as [Week 5](../week-05/README.md). Use Python
3.11.14, uv and Docker Compose v2 against a Linux engine with netem and
container `NET_ADMIN`. A clean checkout can generate all data and weights
from the pinned public checkpoint and frozen open-licensed evaluation inputs.
From the repository root, prepare the signed Week 3 baseline and the frozen
Week 4 data using the [Week 4 guide](../week-04/README.md). If the baseline was
built with the Week 4 guide, substitute `.week4/baseline.tar` below.

```bash
make setup
make check
make openapi-check
make terraform-check

.venv/bin/python -m sim.rollout_fixtures \
  --baseline .week3/artifact.tar --trust .week3/keys/public \
  --signing-key .week3/keys/signing.pem --out .week6/fixtures

for scenario in healthy rollback; do
  .venv/bin/python -m sim.rollout_drill --scenario "$scenario" \
    --fixtures .week6/fixtures --trust .week3/keys/public \
    --run-dir ".week6/$scenario" --project "ingen-week6-$scenario" \
    --registry-port 8025 --controller-port 8027 --loss-percent 10 \
    --report ".week6/evidence/$scenario.json"
done
```

Use an unused Compose project and a fresh private run directory for each run.
The fixtures use identical open model bytes under two distinct signed
manifests. The simulator publishes, evaluates and approves both in the real
Registry before assigning the candidate. The rollback scenario configures the
Week 5 `simulated_digest` health hook for one planned canary. The signing key,
operator/evaluator credentials and robot tokens remain in private local
directories. The reports contain public-safe IDs, times, outcomes and audit rows.

The healthy drill starts with all 20 agents on the baseline. It measures
5%, 25% and 100% cumulative waves, restarts the controller at 25%, and checks
that each robot receives one target assignment. By default, the controller
limits each rollout to two dispatched robots that have yet to confirm the target.
The rollback drill measures from the triggering accepted heartbeat to the
last required recovery heartbeat.
The script verifies the recovered baseline, counts every robot that reported the
candidate, and checks the retained slot logs for cache use without another model
download. Its reconstruction logic reads the audit events independently of the
live desired-state and heartbeat endpoints.

## Start the operator console

For a standalone local stack, set up `.env` and public trust as in the
[project startup guide](../README.md#start-locally), then run the following.

```bash
export W06_BUILD_SHA=$(git rev-parse HEAD)
docker compose --env-file .env -f infra/local/compose.yaml \
  -f infra/local/rollout.compose.yaml up -d --build --wait registry
docker compose --env-file .env -f infra/local/compose.yaml \
  -f infra/local/rollout.compose.yaml exec registry alembic upgrade head
docker compose --env-file .env -f infra/local/compose.yaml \
  -f infra/local/rollout.compose.yaml up -d --build controller
```

Open [the loopback dashboard](http://127.0.0.1:8001/dashboard) and enter the local
operator token. The dashboard holds the token in tab memory and serves its JS and
CSS locally. It shows stages, baseline and target digests, reported fleet
versions, live or frozen control health, and recent audit events. Create, pause, resume and
abort use token-authenticated calls against `/v1/rollouts`. At 100%, the health
panel identifies the frozen pre-rollout control.

For browser inspection of a drill, append `--keep` and open
`http://127.0.0.1:8027/dashboard`. The run uses a disposable operator token in its
private `stack.env`. After inspection, remove only that dedicated Compose project
with the same base file, generated agents file, rollout overlay and private env
file. Named volumes for that disposable run can be removed with `down --volumes`.

## Test and audit entry points

- Run `make check` using an expendable PostgreSQL test database as described in
  the [project development instructions](../README.md#development-and-checks).
- Run `make openapi-check` for the Registry and controller contracts. Pull
  requests compare the published snapshots against the base branch in CI.
- Read the `target_assigned` and `rollback_assigned` events to identify requested
  changes. Use `robot_observed` with the server receipt timestamp and sequence to
  reconstruct the last confirmed running digest. The [decision record](../docs/adr/0004-rollout-controller.md)
  describes the limits of reconstructing an offline robot's state.
