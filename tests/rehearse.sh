#!/usr/bin/env bash
# Runs scripts/e2e.mjs against the local rehearsal chain (no network). Usage: bash tests/rehearse.sh [e2e options]
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${REHEARSAL_PORT:-4777}"
python3 tests/rehearsal.py --port "$PORT" > /tmp/unison-rehearsal.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT
for i in $(seq 1 60); do curl -s -o /dev/null -X POST "http://127.0.0.1:$PORT/rpc" -d '{"method":"eth_chainId"}' && break; sleep 1; done
export UNISON_REHEARSAL="http://127.0.0.1:$PORT"
for n in HOST PLAYER1 PLAYER2 PLAYER3 PLAYER4 STRANGER; do export ${n}_KEY="0x$(openssl rand -hex 32)"; done
REPORT_DIR="${REPORT_DIR:-/tmp/unison-rehearsal-reports}" node scripts/e2e.mjs "$@"
