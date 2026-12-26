#!/usr/bin/env bash
# One-time setup in a fresh checkout or a GitHub Codespace.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install --quiet -r requirements.txt || python3 -m pip install --quiet --break-system-packages -r requirements.txt
npm install --no-audit --no-fund
echo "Done. Next: node scripts/keys.mjs   then   bash scripts/run-all.sh"
