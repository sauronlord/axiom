#!/usr/bin/env bash
# Plays ONE practice run (20 per team). The pass is typed hidden and never saved.
set -euo pipefail
cd "$(dirname "$0")"
[[ -f run-benchmark.sh ]] || curl -fsSL https://hack.produck.dev/flame/run-benchmark.sh -o run-benchmark.sh
if [[ -z "${RESUME:-}" ]]; then
  read -rp 'Name to show on the public leaderboard: ' NAME
  read -rsp 'Flame team pass (hidden while you type): ' PASS; echo
  [[ -n "$NAME" && -n "$PASS" ]] || { echo 'Both a name and a pass are needed. Nothing was sent.' >&2; exit 2; }
  export NAME PASS
fi
export PORT="${PORT:-8787}" ENGINE_NAME="${ENGINE_NAME:-Agent search engine}" MODE=practice
export ENGINE_CMD="python3 server.py --port $PORT"
exec bash run-benchmark.sh
