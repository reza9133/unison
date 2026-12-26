#!/usr/bin/env bash
# Everything that can be checked without the network: compile, lint, schema against the exact runner Studionet
# executes, the direct-mode suite and the JavaScript syntax. Usage: bash scripts/check.sh   (FUZZ_SEEDS=30 for more fuzzing)
set -euo pipefail
cd "$(dirname "$0")/.."
export GENVM_VERSION="${GENVM_VERSION:-v0.6.0-rc16}"
echo "== python: $(python3 --version), genlayer-test $(pip show genlayer-test 2>/dev/null | awk '/^Version/{print $2}'), genvm-linter $(pip show genvm-linter 2>/dev/null | awk '/^Version/{print $2}'), runner $GENVM_VERSION"
echo "== compile";  python3 -m py_compile contracts/unison.py && echo ok
echo "== lint";     genvm-lint lint contracts/unison.py
echo "== schema";   python3 scripts/schema.py contracts/unison.py
echo "== javascript syntax"; for f in scripts/*.mjs; do node --check "$f"; done; echo ok
echo "== e2e plan"; node scripts/e2e.mjs --dry > /dev/null && echo ok
echo "== direct-mode suite"; python3 -m pytest -q
echo "ALL CHECKS PASSED"
