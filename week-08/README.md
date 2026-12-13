# Week 8 · v1.0.0 capstone

[Project home](../README.md) · [Download release](https://github.com/XiaoyuHu777/ingen_fleet_ops_platform_v1.0/releases/tag/v1.0.0) · [Capstone deck](../docs/W08_Capstone_Deck.pdf) · [58-second overview](W08_Demo_Quick.mp4) · [Demo recording](W08_Demo_Recording.mp4) · [Weekly log](../weekly/Wk-08-Log.md)

To review without Docker, open the [evidence guide](demo-evidence/README.md) and run `python3 week-08/verify_evidence.py` from the repository root. Both videos are captioned and silent.

## Two separate 20-robot runs

Each trial started from a fresh local stack. We configured 10% packet loss
on agent traffic to the Registry across three simulated sites. In both
trials, two signed versions of YOLOS-Tiny used the same ONNX weights.
Both passed fresh inference on 140 images across seven slices. An operator
action in the script approved each version separately after the gate.

| Trial | Outcome | Check the evidence |
| --- | --- | --- |
| Healthy | **94.640 s** from creation to success. One, five and twenty robots received assignments. A controller restart at 25% retained the five assigned robots. All twenty confirmed the candidate with no duplicate assignments. | [Publish and gate](demo-evidence/healthy/flow.jsonl) · [947 audit events and final states](demo-evidence/healthy/healthy.json) · [Grafana](demo-evidence/healthy/grafana-final.png) · [Controller](demo-evidence/healthy/controller-final.png) |
| Injected regression | **4.033 s** from the first accepted degraded heartbeat to the required healthy baseline confirmation. Only the first canary ran the candidate. Its cached copy passed verification and it downloaded no new baseline bundle. All twenty reported the baseline. | [Publish and gate](demo-evidence/rollback/flow.jsonl) · [Rollback and heartbeats](demo-evidence/rollback/rollback.json) · [Grafana](demo-evidence/rollback/grafana-final.png) · [Controller](demo-evidence/rollback/controller-final.png) |

The two manifests identify [baseline 1.0.0](demo-evidence/baseline-manifest.json)
and [candidate 1.0.1](demo-evidence/candidate-manifest.json). The second
trial simulates degraded runtime health only on the canary. The
[Week 4 low-light failure](../docs/W04_Evaluation_Report/README.md) was a
different candidate whose offline evaluation blocked promotion.

## Reproduce or audit

1. For offline review, run `python3 week-08/verify_evidence.py` from the
   repository root with Python 3.11+. It verifies the report and manifest
   hashes, checks the order of publication, evaluation and approval, and
   derives both durations from the audit timestamps.
2. For a live demonstration, follow the [quickstart](../README.md#run-the-rollout-and-rollback-demo)
   and [dashboard guide](W08_Demo_Guide.md). The archived trials used
   loopback ports 8095, 8096, 9145 and 3055, with a 9 s start delay and a
   16 s dashboard review window. The default launcher allows more time
   for explanation. Presentation delays do not enter either timer.
3. Review the [release validation](../docs/W08_Release_Validation.md) for
   the scope of the clean checkout, the interrupted attempts and the
   local memory adjustment. The recording condenses real captured runs.
   The audit log supplies the timestamps, independent of video playback.

## Handoff

- [Tests](evidence/pytest.txt), [stack probes](evidence/local-check.txt) and [storage policy](evidence/storage-policy.txt).
- [Source SBOM](evidence/sbom-source.spdx.json), [three image scans](image-audit.json), [remaining risks](RELEASE_SECURITY.md) and [operational runbook](../docs/runbook.md).
- [Changelog](../CHANGELOG.md), [license](../LICENSE), [third-party attribution](../NOTICE) and [development checks](../CONTRIBUTING.md).

This is an isolated local demonstration. No company sandbox was available
for Azure, and no real robot was used.
