#!/usr/bin/env bash
set -euo pipefail

terraform_root=${1:-infra/terraform}
report_dir=${2:-reports/policy}
mkdir -p "$report_dir"
report_dir=$(cd "$report_dir" && pwd)
temporary_dir=$(mktemp -d)
trap 'rm -rf "$temporary_dir"' EXIT

scan_policy() {
  local module_directory=$1
  local destination=$2
  shift 2
  checkov --directory "$module_directory" --framework terraform \
    --skip-download --quiet --compact --output json "$@" > "$destination"
}

# Run all applicable Terraform checks on the modules. Exceptions belong beside
# the affected resource, with a reason visible during code review.
baseline_status=0
scan_policy "$terraform_root/modules" "$report_dir/azure.json" || baseline_status=$?
jq -r '.summary, (.results.failed_checks[]? | [.check_id, .resource, .check_name] | @tsv)' \
  "$report_dir/azure.json"
jq -e '.summary | .parsing_errors == 0 and .passed > 0' "$report_dir/azure.json" >/dev/null
if [ "$baseline_status" -ne 0 ]; then
  exit "$baseline_status"
fi

# Exercise the same public-container policy against an isolated, static fixture.
# No provider or cloud API is used by this negative control.
mkdir "$temporary_dir/storage"
python3 - "$terraform_root/modules/storage/main.tf" "$temporary_dir/storage/main.tf" <<'PY'
import re
import sys
from pathlib import Path

canonical, fixture = map(Path, sys.argv[1:])
altered, count = re.subn(
    r'(?m)^(\s*container_access_type\s*=\s*)"private"',
    r'\1"blob"',
    canonical.read_text(encoding="utf-8"),
    count=1,
)
if count != 1:
    raise SystemExit("Expected a private artifact container in the storage module")
fixture.write_text(altered, encoding="utf-8")
PY
set +e
scan_policy "$temporary_dir/storage" "$report_dir/public-container-negative.json" --check CKV_AZURE_34
negative_status=$?
set -e
if [ "$negative_status" -ne 1 ]; then
  echo "Expected Checkov to reject the public artifact container, exit was $negative_status" >&2
  exit 1
fi
jq -e '[.results.failed_checks[]? | select(.check_id == "CKV_AZURE_34")] | length > 0' \
  "$report_dir/public-container-negative.json" >/dev/null
echo "Verified that CKV_AZURE_34 rejects a public container."
