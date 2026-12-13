# Changelog

## 1.0.0

First release of the InGen Fleet Operations Platform prototype. The release
covers local model delivery and credential-free Azure infrastructure validation.

### Platform

- Added a versioned Fleet Registry API with inventory, heartbeat, desired state,
  robot credentials and append-only audit history.
- Added deterministic ONNX packaging, SHA-256 manifests, Ed25519 signing, immutable
  artifact publication, resumable downloads and on-agent verification.
- Added a frozen 140-image evaluation dataset, slice regression policies and
  separate evaluation and operator approval events.
- Added the Robot Agent, A/B slots, a 20-agent simulator, Prometheus metrics and
  Grafana dashboards.
- Added staged rollout, automatic rollback, an operator dashboard and restart-safe
  coordination through PostgreSQL state and advisory locks.

### Delivery and reliability

- Added a complete local Compose deployment through Terraform, six reusable Azure
  modules, a subscription-free mocked plan and policy checks.
- Added commit-tagged image builds and Trivy scanning. The company-only Azure
  workflow uses OIDC and environment approval for plan, deploy and cleanup.
- Added measured drills for PostgreSQL and object-store outages, controller
  failure, signing-key rotation and upload corruption. The 20-agent replay
  completed its rollout in 116.982 seconds. A separate configured 10% packet loss
  drill rolled all 20 agents back in 4.030 seconds.
- Aligned the package, APIs and Agent with 1.0.0 without changing either API schema beyond its version.
- Added recovery tests and per-component coverage. Upgraded Debian runtime packages and cryptography, removed build tools from the runtime and documented remaining [scan findings](week-08/RELEASE_SECURITY.md).
- Replayed a 20-agent rollout in 94.640 s and a separate automatic rollback in 4.033 s, each with 10% configured packet loss.
- Added [two end-to-end trials](week-08/README.md), a recorded demo, the capstone, MIT licensing, third-party attribution and Syft inventories.

See the [Week 7 validation](week-07/README.md) for the scripts and raw evidence,
and the [release validation](docs/W08_Release_Validation.md) for deployment
limits and vulnerability triage.
