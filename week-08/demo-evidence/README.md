# Evidence from the capstone demo

Both trials used application revision `74388843c95864b8048f80dce2860233d3b876ab` in a clean local clone, with the locked Python dependencies and fresh Docker projects. In the repository, run `python3 week-08/verify_evidence.py` from the root with Python 3.11 to check the report digests, rollout assignments, accepted heartbeats, configured packet loss and final fleet states without Docker or credentials.

| Trial | CPU evaluation p95, baseline / candidate | Audited outcome |
| --- | --- | --- |
| [Healthy rollout](healthy/healthy.json) | 68.43 / 65.43 ms | 94.639767 s from creation to success. All 20 agents reported the candidate. The same five assignments survived a Controller restart at 25% (5.042 s from stop to readiness). |
| [Injected regression](rollback/rollback.json) | 66.07 / 65.26 ms | 4.033299 s between the accepted breach and the healthy baseline heartbeat. One canary reverted from cache. All 19 peers remained on the baseline. |

## Reproduce the sequence

The [live guide](../W08_Demo_Guide.md) and [demo runner](../run_final_demo.py) use the committed simulator. This recording used 9 seconds before launch and 16 seconds after verification for screen capture. The guide leaves extra time for discussion. The simulator requests an eight-second soak, at least two samples per robot, a 20-second heartbeat freshness limit and a 105-second stage timeout. The policy permits at most two unconfirmed target assignments at a time. These windows are specific to the drill.

The preparation commands verified cached, pinned public model inputs and 140 frozen evaluation images, then exported the graph, generated a fresh development signing key, and signed two manifests under different versions. The graph and payload are identical. Fresh post-publication inference ran independently for each bundle in both trials. The evaluator and operator use distinct API keys. The scripted approval is specific to this isolated demo.

Read `flow.jsonl` in each folder for the ordered publication, fresh evaluation, gate decision, approval and rollout creation. The JSON report contains all audit events, Registry snapshots and traffic-control counters. Each model report records source and overlay metadata. The underlying images and local evaluation overlays stay outside this handoff. The sample stream in `metrics.jsonl` records Prometheus results and Controller readings at UI changes. Frame names there identify the original capture sequence. This handoff includes selected screenshots and a condensed, captioned recording. Grafana may trail audit timestamps by a refresh cycle.

## Rehearsal note

A preliminary run on the preceding revision lost the Registry connection. The first attempt on the hardened source then lost its Registry at 18 of 20 confirmations. Docker recorded exit 137. The retained events did not establish the cause. A local Compose override bounds glibc allocator arenas and encourages large temporary allocations to return to the operating system. A fresh sequential replay produced the results above. The [healthy project samples](healthy/memory.txt) reported a peak sampled Registry footprint of 758.0 MiB. Higher transient peaks may fall between samples. No unrelated containers were stopped.

The timings describe two local trials with 10% configured outbound packet loss to the Registry. They do not predict performance on field hardware or Azure.
