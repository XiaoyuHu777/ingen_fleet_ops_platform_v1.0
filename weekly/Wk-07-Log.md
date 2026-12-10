# Week 7 Decision Log

I kept Compose as the local service definition and used Terraform to own its
Docker network and lifecycle. I considered defining another set of Docker
containers directly in Terraform. That would have let Terraform describe
each container, and it would also have required maintaining a second copy of
the ports, credentials, health checks and volume mounts used in the simulator.
The chosen layout uses the same Registry, Controller and dependencies we had
already exercised. I isolated each local run by project and kept its generated
credentials in the ignored run directory. A clean clone applied the database
migrations, brought up six services, and passed the authenticated API and
Prometheus scrape checks. A second Terraform plan reported no changes, and
destroy removed containers and the network while preserving the data volumes.

The Azure configuration defines private storage, networking, PostgreSQL,
Container Apps, image registry and monitoring. I used the Terraform provider
schema and mocked plans to check the graph without company subscription access.
The release pipeline builds and scans Git SHA-tagged images and tests the
storage policy on pull requests. Configuring a Blob container as public
caused Checkov to reject the negative case. The company deployment path
requires a GitHub Environment reviewer and an OIDC identity. No company sandbox
was available for live planning or deployment.

The rollout with a database interruption and a killed Controller completed in
119.042 seconds across 20 simulated robots, with zero duplicate assignments.
The MinIO drill preserved 573,440 bytes of an incomplete download. Once
storage recovered, the canary reused those bytes and reached the healthy
candidate. The Registry rejected a corrupted signed package and an unsigned
package before creating a record. A separate pilot rotated the signing key,
confirmed a healthy new version and rejected the retired signature on both
the Registry and Agent. I reran rotation in a fresh project after the
Registry connection dropped during the first combined attempt. The harness
now stops the 19 idle agents before the signing-key pilot. A complete replay
then passed all five cases. The separate 10-percent packet-loss rollback
restored all 20 robots in 4.030 seconds.

For the next review, the most useful handoff is the runbook and the raw
evidence together. The runbook names the first command for each likely
dependency failure. The evidence shows the status or log returned by that
command and the heartbeat or audit record required to call recovery complete.

[Week 7 review](../week-07/README.md) · [Drill evidence](../week-07/evidence/) ·
[Operational runbook](../docs/runbook.md)
