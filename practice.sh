#!/usr/bin/env bash
# Plays ONE practice run (50 per team). It can never start a final.
# Your email goes only to the organizers' benchmark.
set -euo pipefail
cd "$(dirname "$0")"
[[ "${MODE:-practice}" == practice ]] || { echo 'This script only does practice runs. Nothing was sent.' >&2; exit 2; }
root=$PWD
ref=${ENGINE_REF:-engine-stable}  # a finished, committed version, so work in progress is never scored
git rev-parse -q --verify "$ref^{commit}" >/dev/null || ref=HEAD  # a fresh clone has no such tag

[[ -f run-benchmark.sh ]] || curl -fsSL https://hack.produck.dev/flame/run-benchmark.sh -o run-benchmark.sh
grep -q TEAM_NAME run-benchmark.sh || { echo 'run-benchmark.sh is an old version. Delete it and run this again.' >&2; exit 2; }

if [[ -z "${RESUME:-}" ]]; then
  # .team can hold three lines, the names, the team and the email, so they need not be typed. It is not committed.
  if [[ -f .team ]]; then
    { read -r NAME; read -r TEAM_NAME; read -r EMAIL; } <.team || true
    echo "Names: $NAME"; echo "Team: $TEAM_NAME"
    [[ -z "${EMAIL:-}" ]] || echo "Email (only the organizers see it): $EMAIL"
  else
    read -rp 'Your name (public on the leaderboard): ' NAME
    read -rp 'Team name (public on the leaderboard): ' TEAM_NAME
  fi
  [[ -n "${EMAIL:-}" ]] || read -rp 'Contact email (private, for the organizers): ' EMAIL
  [[ -n "${NAME// }" && -n "${TEAM_NAME// }" && "$EMAIL" == ?*@?*.?* ]] || { echo 'A name, a team name and a valid email are needed. Nothing was sent.' >&2; exit 2; }
  read -rp 'This uses 1 of your 50 practice runs. Start? (yes/no): ' go
  [[ "$go" == [Yy]* ]] || { echo 'Stopped. Nothing was sent.'; exit 0; }
  export NAME TEAM_NAME EMAIL
fi

if [[ -e .practice ]]; then
  [[ -z "$(git -C .practice status --porcelain --untracked-files=no)" ]] || { echo 'The .practice folder has changes in it, so it was left alone. Nothing was sent.' >&2; exit 2; }
  git -C .practice checkout -q --detach "$ref"
else
  git worktree prune
  git worktree add -q --detach .practice "$ref"
fi
if [[ -f .env ]]; then ln -sf "$root/.env" .practice/.env; fi
echo "Engine version: $(git -C .practice log -1 --format='%h %s')"

name=$(sed -n 's/^export const NAME = "\(.*\)";.*/\1/p' "$root/web/dom.js")  # rename.sh changes it
[[ -n "$name" ]] || { echo 'No name was found in web/dom.js. Nothing was sent.' >&2; exit 2; }
# Its own port, so the demo on 8787 can stay open.
export PORT="${PORT:-8795}" ENGINE_NAME="${ENGINE_NAME:-$name}" MODE=practice
printf -v ENGINE_CMD '%q server.py --port %q' "$root/.venv/bin/python" "$PORT"
export ENGINE_CMD
export ENGINE_CALL_LOG="$root/practice-calls-$(date +%m%d-%H%M).log"  # stays on this computer and is never committed
cd .practice
exec bash "$root/run-benchmark.sh"
