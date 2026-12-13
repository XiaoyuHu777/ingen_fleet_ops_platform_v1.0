#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
p=.venv/bin/python
DEMO=week-08/run_final_demo.py
if ! test -x "$p"; then
    echo "Run make setup from the repository root first." >&2
    exit 1
fi
case "${1:-}" in
prepare)
    if test -e .week8/keys || test -e .week8/package || test -e .week8/fixtures; then
        echo "Existing inputs found. Reuse them or prepare in a fresh checkout." >&2
        exit 1
    fi
    "$p" -m eval.golden.fetch
    "$p" -m pipeline.package fetch .week8/checkpoint
    "$p" -m pipeline.sign keygen .week8/keys
    "$p" -m pipeline.package benchmark --checkpoint .week8/checkpoint --out .week8/benchmark.json
    "$p" -m pipeline.package build --checkpoint .week8/checkpoint \
      --benchmark .week8/benchmark.json --out .week8/package
    "$p" -m pipeline.sign sign .week8/package --key .week8/keys/signing.pem --out .week8/model.tar
    "$p" -m sim.rollout_fixtures --baseline .week8/model.tar --trust .week8/keys/public \
      --signing-key .week8/keys/signing.pem --out .week8/fixtures
    echo "Ready for healthy and rollback trials."
    ;;
healthy|rollback|both)
    test -s .week8/fixtures/candidate.tar || { echo "Run bash week-08/demo.sh prepare first." >&2; exit 1; }
    unset W06_BUILD_SHA
    session=$(mktemp -d "$PWD/.week8/readout.XXXXXX")
    for trial in healthy rollback; do
      if [[ "$1" != both && "$1" != "$trial" ]]; then continue; fi
      printf 'Demo folder %s\n' "$session/$trial"
      "$p" "$DEMO" --repo . --scenario "$trial" \
        --fixtures .week8/fixtures --trust .week8/keys/public \
        --run-dir "$session/$trial/private" --evidence "$session/$trial/evidence" \
        --start-delay 25 --linger 45
    done
    ;;
*) echo "Usage: bash week-08/demo.sh prepare|healthy|rollback|both" >&2; exit 2 ;;
esac
