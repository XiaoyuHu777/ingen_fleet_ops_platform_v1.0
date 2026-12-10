# Week 6 Drill Results

Both passing runs used 20 independent agents across three sites and 10%
configured packet loss on agent traffic to the Registry. The healthy rollout
finished in **92.046 s** from creation, including a real stage-2 controller
restart. The injected health regression
returned the fleet to its baseline in **4.024 s** from breach.
Only **1 of 20** robots ever reported the candidate in the rollback run.

| Handbook check | Result | Evidence |
| --- | --- | --- |
| 5% → 25% → 100% in under ten minutes | 1 → 5 → 20 cumulative. 92.046 s | [Healthy run](evidence/healthy.json) |
| Restart in stage 2 with no duplicate assignment | Same rollout and same five assigned UUIDs after 4.973 s stop-to-ready. Exactly 20 unique assignments by completion | [Restart and audit](evidence/healthy.json) |
| Automatic rollback within 60 seconds of the breach | 4.024 s. Final baseline 20/20, candidate 0/20 | [Rollback run](evidence/rollback.json) |
| Report exposure and retained-slot use | One candidate-active robot. Zero baseline bundle downloads after it activated the candidate | [Canary logs](evidence/rollback.json) |
| Reconstruct why a robot changed from the audit | Candidate observation, recovery command, and fresh baseline observation linked by robot ID | [Readback below](#reconstruct-the-canarys-version) |

## Environment and measurement

The drills ran on Apple Silicon with Docker Desktop Engine 29.4.3, Linux
arm64, LinuxKit 6.12.76, PostgreSQL 16 and MinIO. Source revision
`47927b599fd359674ac1bfb7d37000a2b1ee8157` is recorded in both JSON reports
with the exact application image tags and IDs. Each run created a separate
Compose project and database, enrolled
a fresh 7/7/6 fleet, approved two signed YOLOS-Tiny manifests against the same
frozen Week 4 dataset, and waited for all 20 robots to report the baseline.

- Baseline 1.0.0 `sha256:0d29ccb5c62fc76be1e9502359c5d2be4867a91b1dfa3034926b683ce8e4b523`
- Candidate 1.0.1 `sha256:58172bf9c65c5ad0bb74f64590c6686e7dd437e9171035e679ce8a721c317188`

The candidate shares the baseline model payload. Only the regression drill
sets the Week 5 synthetic health fault for the first selected robot. Thus
both bundles could pass the Week 4 gate. The candidate becomes degraded only
after becoming active on the chosen robot. This exercise uses public-licensed
evaluation data and synthetic agent health.

The effective drill policy used an 8 s bake, a 105 s stage timeout, a 20 s
freshness limit, a minimum of two samples per robot and at most two
unconfirmed target assignments. The p95 latency guard allowed a maximum
15% increase relative to control. The healthy time starts at
`rollout_created` and stops at `rollout_succeeded`. Warm-up, build,
enrollment and any recording lead-in precede the measurement. The recovery
time uses server-side UTC heartbeat timestamps. Dashboard refresh time and
the worker's terminal observation lag are outside that interval.

## Healthy rollout and stage 2 restart

Rollout `2ae6bb19-c31c-447f-ac79-220c74e67dec` was created at 2026-12-01 14:53:34.683 EST.
The controller stopped and started while stage 25% was in progress. Docker
recorded distinct container startup timestamps. The API returned the same
rollout, stage, and five assigned robot IDs after restart. The raw audit
counts each unique candidate assignment. There are no duplicate commands.

| Stage | Cumulative | New | Comparator | Updated / control p95 | Stage elapsed |
| --- | --- | --- | --- | --- | --- |
| 5% | 1 | 1 | live | 71.60 / 94.63 ms | 14.129 s |
| 25% | 5 | 4 | live | 89.48 / 94.63 ms | 23.284 s |
| 100% | 20 | 15 | pre_rollout | 89.48 / 88.12 ms | 49.937 s |

## Reconstruct the canary's version

For robot `a968d8f6-25e6-48f9-9025-7c982ba1b458` in rollout `df30f71e-5d59-4b13-9190-3f01a0f34183`, replay these
rows in order. The audit stores commands and accepted observations as distinct
events. The freshest accepted observation up to a timestamp establishes the
last confirmed version.

| Audit row | Time in New York | Evidence |
| --- | --- | --- |
| 115 | 2026-12-01 15:03:31.968 EST | `robot_observed` confirms candidate with `degraded / simulated_digest`. Sequence 14 |
| 121 | 2026-12-01 15:03:32.654 EST | `rollback_started`. Robot reported degraded after assignment. Decision recorded 0.687 s after the accepted breach |
| 122 | 2026-12-01 15:03:32.654 EST | `rollback_assigned` restores the approved baseline as desired state. Confirmation must exceed sequence 14 |
| 154 | 2026-12-01 15:03:35.992 EST | `robot_observed` confirms healthy baseline at sequence 16 |
| 162 | 2026-12-01 15:03:36.753 EST | `rollback_completed` records confirmed recovery and the single canary exposure |

The agent log contains `cached_artifact_verified` for the baseline slot
with no `bundle_download` for the baseline after candidate activation.
The script separately verifies that all 20 final Registry states report the
baseline.

## Earlier concurrency failure and the fix

An earlier run issued the last 15 candidate assignments together. Its
updated p95 was 122.40 ms against a frozen baseline of 95.11 ms, a 28.69%
increase above the 15% guard. The controller began recovery. The Registry
container then exited with code 137 and Docker reported `OOMKilled=true` in
the roughly 7.75 GiB Linux VM. This run failed and is excluded from the passing
timings. The corrected controller allows two unconfirmed assignments at a
time, clearing each slot only on a fresh target heartbeat beyond the assignment
barrier. The accepted stage thresholds stayed unchanged.

[Diagnostic event and container outcome](evidence/concurrency-diagnostic.json)

## Verification and image scan

Local quality checks passed with 121 tests and 90.89% branch-aware Registry
coverage. The Registry and controller OpenAPI snapshots and the Terraform
checks passed. The
[controller PR checks](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/actions/runs/46731388039)
passed before merge. The repository workflow also reruns the two drills on PRs.

Docker Scout reported critical and high findings in the two Agent images,
the rollback Controller, Registry and MinIO images, and the shared pinned
PostgreSQL image. The three earlier healthy service image IDs were no longer
present in the local daemon after the later build reutilized their commit tags.
The [scan record](evidence/image-scan.json) identifies the exact scanned images,
counts and missing historical IDs.

## Reproduce and inspect

The [review runbook](README.md) contains commands to recreate both drills,
inspect the operator dashboard, and validate both OpenAPI snapshots. The
[recording](W06_Demo_Recording.mp4) uses excerpts from the live healthy and
regression runs, with the original event timing in the JSON evidence.
