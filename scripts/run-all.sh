#!/usr/bin/env bash
# Offline checks, then the live run on Studionet. Usage: bash scripts/run-all.sh [--skip-slow] [--only focal,scattered]
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/check.sh
[ -f .env ] || node scripts/keys.mjs
set -a; . ./.env; set +a
exec node scripts/e2e.mjs "$@"
