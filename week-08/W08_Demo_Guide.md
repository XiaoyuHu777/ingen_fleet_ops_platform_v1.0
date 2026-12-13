# Capstone demo · From signed artifact to fleet recovery

Use one local Docker project per run. No Azure account, hardware or cloud credentials are required. The recording condenses two separate trials. The first shows the whole fleet on the new version. The second begins with a fresh baseline and stops deployment at the first unhealthy canary.

## Quick path

From a clean checkout with the prerequisites below, run `make setup` and `bash week-08/demo.sh prepare` once. Run `bash week-08/demo.sh both` for the live demonstration. Use the commands below instead if you want to walk through the individual steps.

## Before the meeting

Use Git, Make, uv, Python 3.11.14 and Docker Compose v2 with a Linux engine that supports `NET_ADMIN` and `netem` inside the simulator. Reserve loopback ports 8055, 8056, 9105 and 3015. Fetch public dependencies, model weights, images and base containers before presenting. The first build takes longer than a warm run.

From the root of a fresh checkout, prepare the fixtures once. If using the stand-alone handoff, set `DEMO` to the absolute path of the accompanying `run_final_demo.py` instead of the repository path below.

```sh
make setup
p=.venv/bin/python
DEMO=week-08/run_final_demo.py
"$p" -m eval.golden.fetch
"$p" -m pipeline.package fetch .week8/checkpoint
"$p" -m pipeline.sign keygen .week8/keys
"$p" -m pipeline.package benchmark --checkpoint .week8/checkpoint --out .week8/benchmark.json
"$p" -m pipeline.package build --checkpoint .week8/checkpoint \
  --benchmark .week8/benchmark.json --out .week8/package
"$p" -m pipeline.sign sign .week8/package --key .week8/keys/signing.pem --out .week8/model.tar
"$p" -m sim.rollout_fixtures --baseline .week8/model.tar --trust .week8/keys/public \
  --signing-key .week8/keys/signing.pem --out .week8/fixtures
```

Expect 140 verified images, a CPU parity and latency summary, matching packaged and signed digests, then two evaluated bundles. Each contains the same YOLOS-Tiny weights. The signed manifests distinguish model versions 1.0.0 and 1.0.1. The demo isolates deployment behaviour and makes no claim about an accuracy improvement.

If a service exits during startup, check that the Python package files in the checkout are readable. Some local tools apply owner-only permissions to empty files. The non-root Docker services need read access to the packaged source. Keep credentials and private keys restricted.

## Live demonstration

Run this in the same shell. Pass just `rollback` in the loop if only the fault scenario is needed. Each iteration generates new private credentials, migrates PostgreSQL, runs the checks, and removes only its own containers, network and volumes. The script refuses an existing Compose project or a reused output directory.

```sh
unset W06_BUILD_SHA
session=$(mktemp -d "$PWD/.week8/readout.XXXXXX")
for trial in healthy rollback; do
  printf 'Demo folder %s\n' "$session/$trial"
  "$p" "$DEMO" --repo . --scenario "$trial" \
    --fixtures .week8/fixtures --trust .week8/keys/public \
    --run-dir "$session/$trial/private" --evidence "$session/$trial/evidence" \
    --start-delay 25 --linger 45 || break
done
```

1. **Publish and evaluate.** Follow the JSON events in the terminal. The Registry accepts a signed bundle with HTTP 201. The runner performs fresh ONNX inference on all seven slices after publication, checks that the report and artifact digests match, and submits the result using the evaluator credential. A passing decision allows a separate scripted operator approval. A rejected decision stops the run.
2. **Watch the fleet.** Open [Grafana](http://127.0.0.1:3015/d/ingen-fleet-health/ingen-fleet-health?orgId=1&from=now-5m&to=now&refresh=5s&kiosk) and the [Controller](http://127.0.0.1:8056/dashboard). Connect privately with `OPERATOR_API_KEY` from the current trial’s `private/stack.env`. Keep the file, keys and clipboard off screen. Reconnect for the second trial. Grafana may take a refresh cycle to catch up.
3. **Show a healthy rollout.** Watch 20 baseline agents converge, then one, five and finally twenty agents report the target. At 25% the test restarts the Controller. A brief delayed refresh is expected. Verify the rollout ID and the five assignments persist. Finish on the successful status and Grafana’s version count.
4. **Explain the injected regression.** Both trials configure 10% loss on traffic from the agents to the Registry. In the second trial, the first agent also reports degraded health on the candidate digest. This controlled health simulation triggers the rollback. The packet loss alone is not the trigger.
5. **Prove recovery.** In Recent audit events, expand Rollback started and Rollback completed. The canary verifies its cached baseline and sends a healthy heartbeat. The other 19 stay on the baseline. Confirm all 20 report version 1.0.0 in Grafana and that no second stage began. There are 45 seconds to inspect the dashboards before cleanup.

For a failed setup, use the accompanying `W08_Demo_Recording.mp4` and `demo-evidence/`. The timing source is the Controller audit log. Healthy duration runs from creation to the terminal event. Recovery runs from the accepted degraded heartbeat to the last required healthy baseline confirmation. Dashboard refreshes and presentation pauses are excluded. Retain only the evidence directory for sharing. Keep every runtime folder, private key and token local.
