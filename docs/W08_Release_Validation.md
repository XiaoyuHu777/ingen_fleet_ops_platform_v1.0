# v1.0.0 release validation

[Review the two trials](../week-08/README.md) · [Reproduce the demo](../README.md#run-the-rollout-and-rollback-demo) · [Operations](runbook.md)

## Scope and provenance

The release is a local fleet simulator. The application code, Dockerfiles,
policies, dependency lock and service schemas were tested at
[74388843](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/commit/74388843c95864b8048f80dce2860233d3b876ab).
Later commits add the demo driver, reports, inventories, documentation
and package descriptions. The descriptions replace empty Python package
markers after a host checkout made some zero-byte files owner-readable
only. The Registry then failed to import the Agent package inside Docker.
Keep tracked Python files readable by the non-root runtime user. Private
runtime files have separate permissions and must stay out of the build.
The driver runs against a clean checkout and records the application Git revision
in the manifests and Docker tags. The recorded trial used cached public inputs
that were verified against the pinned checkpoint and image hashes.

## What the checks established

| Check | Result and evidence |
| --- | --- |
| Previous work | [PR #11](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/pull/11) integrated infrastructure, delivery and failure drills. [PR #10](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/pull/10) added recovery tests and component coverage. No separate open GitHub issues were found at the release review. |
| Python and PostgreSQL | [128 tests passed](../week-08/evidence/pytest.txt), including the PostgreSQL integration cases. Branch-aware Agent coverage was 76.74%, Controller 90.55% and Registry 90.59%. Registry has an 85% minimum. Ruff, Black, strict mypy and both OpenAPI snapshots passed. The schemas changed only in `info.version`. |
| Local stack | Terraform applied migrations and brought up PostgreSQL, MinIO, Registry, Controller, Prometheus and Grafana. [Eight HTTP 200 responses and an authenticated scrape](../week-08/evidence/local-check.txt) confirmed readiness. Re-planning found no changes and destroy removed both resources, preserving named data volumes. |
| Infrastructure | Local and Azure configurations validated. Two local and five Azure mock tests passed. [Checkov](../week-08/evidence/storage-policy.txt) passed 33 checks and skipped 13 documented exceptions. The public-container control failed as intended under `CKV_AZURE_34`. |
| Images | [Three ARM64 images](../week-08/RELEASE_SECURITY.md) were rebuilt and rescanned. Review all open findings before any wider use. The CI workflow runs separate scans on the hosted runner. |
| Reliability | The [five Week 7 drills](../week-07/evidence/combined-replay.json) cover database, object store, controller, trust rotation and corrupt input. The [Week 8 runs](../week-08/demo-evidence/) add fresh inference, a complete staged rollout and a separate degraded-canary rollback under configured loss. |

## Timing and failure interpretation

The healthy timer runs from `rollout_created` to `rollout_succeeded` after
the baseline fleet is warm. The rollback timer starts with the first accepted
degraded heartbeat and ends with the last required healthy confirmation of the
restored baseline. Both use server timestamps. Neither includes setup,
presentation pauses or dashboard refresh delay. No inference about the
time from a physical fault to its first heartbeat is possible here.

A preliminary run against the earlier integration revision lost its Registry
connection. In the first instrumented run on the release code, the Registry
became unreachable at 18 of 20 candidate observations. That run is excluded
from successful timings. The [demo driver](../week-08/run_final_demo.py)
limits glibc arenas to two and sets the trim and mmap thresholds to 131072
bytes for the local services and agents to reduce retained buffers.
The fleet size, loss profile and health policy stay fixed. There is no proof
of a unique root cause. On recurrence, check Docker memory, container exit
events and service readiness. Run only one demo fleet at a time and start
a new trial after recovery. Use the recorded backup during a meeting.

## Outstanding work and release boundary

- **Application images.** The [scan disposition](../week-08/RELEASE_SECURITY.md)
  records outstanding OS and package matches. No production exception has been granted.
  Rebuild for the target architecture and verify fixes before pilot approval.
- **API test tooling.** The test run reports a Starlette TestClient deprecation
  warning. Retest the supported HTTP client combination when updating FastAPI.
- **Azure.** No company sandbox was available. No live Azure plan, deployment
  or destroy was performed. Live identity, network reachability, migration and
  recovery checks require [company inputs and approval](../infra/terraform/envs/azure-sandbox/README.md).
- **Devices and scale.** Test a real camera, device-specific inference, safe
  activation windows and lost connectivity on a supervised pilot. The 20-agent
  result does not establish behaviour at 1,000 devices. Keep prior
  [architecture decisions](adr/) intact and document any revisions separately.

## Inventory and verification

The [source SPDX inventory](../week-08/evidence/sbom-source.spdx.json) covers
the application source archive at the revision above, with LICENSE and NOTICE
included. Syft 1.57.2 scanned that directory without environments, runtime
data, private keys or downloaded models. The [release assets](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/releases/tag/v1.0.0)
also include independent Syft inventories for Registry, Controller and Agent
identified in the [image audit](../week-08/image-audit.json). Rebuilds may
differ as OS packages and vulnerability feeds change.

Download the assets into one directory and run `shasum -a 256 -c SHA256SUMS`.
To recheck the measured outcomes offline, run `python3 week-08/verify_evidence.py`
in the repository. The verifier checks recorded hashes and derives the
timings from audit events. To exercise signatures and services again,
run the live demo from the README.
