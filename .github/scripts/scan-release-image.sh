#!/usr/bin/env bash
set -euo pipefail

image=${1:?Usage: scan-release-image.sh IMAGE REPORT.json}
report=${2:?Usage: scan-release-image.sh IMAGE REPORT.json}
mkdir -p "$(dirname "$report")"
report_dir=$(cd "$(dirname "$report")" && pwd)
report_name=$(basename "$report")
archive_dir=$(mktemp -d)
trap 'rm -rf "$archive_dir"' EXIT
cache_dir=${TRIVY_CACHE_DIR:-$archive_dir/cache}
mkdir -p "$cache_dir"

# Trivy 0.77.0, pinned to the upstream multi-architecture image manifest.
scanner=ghcr.io/aquasecurity/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
docker image save --output "$archive_dir/image.tar" "$image"
docker run --rm \
  --user "$(id -u):$(id -g)" \
  --env HOME=/tmp \
  --env TRIVY_CACHE_DIR=/cache \
  --volume "$cache_dir:/cache" \
  --volume "$archive_dir:/image:ro" \
  --volume "$report_dir:/report" \
  "$scanner" image --input /image/image.tar \
  --scanners vuln --format json --output "/report/$report_name" \
  --no-progress --timeout 10m
jq -r --arg image "$image" '
  [$image, ("CRITICAL " + ([.Results[]?.Vulnerabilities[]? | select(.Severity == "CRITICAL")] | length | tostring)),
  ("HIGH " + ([.Results[]?.Vulnerabilities[]? | select(.Severity == "HIGH")] | length | tostring))]
  | join("  ")
' "$report_dir/$report_name"
