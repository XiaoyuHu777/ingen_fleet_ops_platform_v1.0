# Fleet operations runbook

Use this runbook for the Week 7 Terraform-managed local stack. The commands
assume the default project `ingen-week7-local` and its loopback ports. Confirm
that name with `docker ps -a --filter label=com.docker.compose.project=ingen-week7-local`.
The [local quickstart](../week-07/README.md#start-the-complete-local-stack)
lists endpoints and prerequisites.

## PostgreSQL unavailable during a rollout

The Registry and Controller readiness endpoints return HTTP 503. Registry
liveness can remain HTTP 200. A rollout depends on committed PostgreSQL state,
so check the database before restarting the API or submitting another rollout.

1. Run these two commands and read the Registry's `dependencies.database` field
   and the Controller's HTTP status.

   ```sh
   curl -sS -i http://127.0.0.1:8035/readyz
   curl -sS -i http://127.0.0.1:8036/readyz
   ```

2. Check `docker inspect -f '{{.State.Status}}' ingen-week7-local-postgres-1` and
   `docker logs --tail 40 ingen-week7-local-postgres-1`. If the database is
   stopped and the underlying fault is cleared, run
   `docker start ingen-week7-local-postgres-1`. Keep its persistent volume attached.
3. Re-run both readiness commands. Expect HTTP 200 and Registry database
   `ok`. Use the Operator Dashboard to confirm the original rollout ID, stage
   and cohort. Check its audit events for fresh progress and unique assignments.
   If the original rollout is terminal, confirm the version distribution and
   review the terminal reason before considering another rollout.

## Object storage unavailable during Agent downloads

Registry readiness shows the object store failing, and Agent logs show a
`bundle_download` event with status 503 and the existing byte offset. A robot
can continue running the previously verified slot while the candidate is incomplete.

1. Run `curl -sS -i http://127.0.0.1:8035/readyz`. Check
   `dependencies.object_store` and record the reported and desired digests from
   the incident's fleet view.
2. Inspect `docker inspect -f '{{.State.Status}}' ingen-week7-local-minio-1`
   and `docker logs --tail 40 ingen-week7-local-minio-1`. Once the underlying
   fault is cleared, start a stopped local service with
   `docker start ingen-week7-local-minio-1`. Preserve the Agent state volume
   and staged file so Range resume can reuse verified offsets.
3. Expect Registry HTTP 200 with object storage `ok`. On the affected Agent,
   look for `download_complete` with `resumed_bytes`, then
   `artifact_activated` and a fresh healthy heartbeat for the target digest.
   If a verification error follows recovery, keep the current active slot and
   inspect the signed manifest and public trust keys before reassigning.

## Controller process stopped mid-stage

Controller readiness is unreachable while Registry readiness remains healthy.
The Controller stores stage and assignment records in PostgreSQL.

1. Run `docker inspect -f '{{.State.Status}} {{.State.ExitCode}}' ingen-week7-local-controller-1`.
   Write down the status and exit code. Check Registry readiness and the
   Controller's last logs with `docker logs --tail 40 ingen-week7-local-controller-1`.
2. If Registry and PostgreSQL are healthy and the Controller is stopped, run
   `docker start ingen-week7-local-controller-1`. Wait for
   `curl -fsS http://127.0.0.1:8036/readyz` to print a ready response.
3. Open the dashboard at `http://127.0.0.1:8036/dashboard`. Confirm the same
   rollout ID, stage and assignments using the audit events. Watch a fresh
   heartbeat arrive before concluding the Controller resumed successfully.

## Signing-key rotation and corrupted bundles

For rotation, provision the new public key alongside the current one in the
Registry and a pilot Agent. Confirm the pilot reports an approved artifact
signed by the new key. Roll the trust and signed artifacts through the fleet
before retiring the previous key. Check that the Registry returns 422
`wrong_key` and the pilot logs `verification_failed` when offered the retired
signature. The drill modifies only an isolated trust directory. Record any
offline devices that have yet to receive the new trust.

If an upload returns 422 `payload_hash_mismatch` or `unsigned`, record the
request ID, check the signed package and source-of-truth SHA-256, and confirm
the Registry has no matching artifact from the rejected request. Re-upload the
verified original. Expect HTTP 201 with the artifact in `published`, then
complete evaluation and approval before assigning it to agents.

For each incident, preserve the diagnostics and timestamps with credentials
omitted. Record first detection, recovery action, last confirmed digest and
terminal outcome. See the [Week 7 drill report](W07_Drill_Report.docx) for the
measured local examples.
