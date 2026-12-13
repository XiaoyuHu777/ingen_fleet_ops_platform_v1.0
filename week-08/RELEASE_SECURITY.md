# Application image review

**Keep the release on an isolated local simulator.** All three application
images still have unresolved Critical and High findings. Use loopback ports,
disposable credentials and test keys. The CI scanner reports findings without
enforcing a severity cutoff. Production deployment requires a separate risk review.

## What changed

The Week 8 Dockerfiles upgrade Debian packages during the build and remove
pip, setuptools, wheel and uv from the final runtime. The project now pins
`cryptography` 50.0.0. Syft identified this version in all three rebuilt images.

| Application image | Earlier Critical | Earlier High | Rebuilt Critical | Rebuilt High | Rebuilt Critical or High with a listed fix |
| --- | ---: | ---: | ---: | ---: | ---: |
| Registry | 9 | 126 | 2 | 69 | 0 |
| Controller | 9 | 126 | 2 | 69 | 0 |
| Agent | 9 | 125 | 2 | 69 | 0 |

The earlier scans covered revision `a2afe355`. A clean checkout of `74388843`
provided the rebuilt images on 12 December 2026 in New York. Both runs used
Trivy 0.77.0 on local Linux ARM64 images. The vulnerability database changed
between runs, so the count difference also reflects advisory updates. Other
architectures, infrastructure images and model packaging tools need separate review.

## Remaining findings per image

- **Critical.** Trivy reports SQLite (`CVE-2025-7458`, affected) and zlib
  (`CVE-2023-45853`, will not fix). The scan lists no fixed Debian version.
- **High.** All 69 package matches come from Debian and cover 23 distinct
  advisory IDs. Four Kerberos packages account for 56 matches. Trivy lists
  no fixed version for any High finding. Application reachability is unverified.
- **Medium.** Of 139 matches, one lists a fix. Test an update of
  `opentelemetry-api` from 1.45.1 to 1.45.2 for `CVE-2026-126360`.
  Review the remaining package findings with the distribution maintainers'
  assessments before considering deployment.

The [audit summary](image-audit.json) includes source revision, configuration
digests, timestamps, severity totals, advisory IDs and SHA-256 hashes for the
image inventories and raw reports. Each package and path can count separately.

## Verification before wider use

Rebuild for the intended architecture. From the repository root, run
`bash .github/scripts/scan-release-image.sh IMAGE REPORT.json` on each image
and use `syft scan docker:IMAGE -o spdx-json=INVENTORY.json` for a fresh
inventory. Compare package versions, reassess the unresolved advisories and
rerun signing, rotation and rollback tests. Document any approved exceptions
with an owner and expiry date. This review grants no exceptions.
