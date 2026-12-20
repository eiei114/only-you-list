#!/usr/bin/env bash
# Follow OpenShell's decisions for the agent's newest sandbox (handy next to the chat in a demo).
#   scripts/watch-denials.sh            # allowed + denied
#   scripts/watch-denials.sh --denied   # denied only
set -uo pipefail
. "$(dirname "$0")/lib.sh"

SB="${OYL_SANDBOX:-$(openshell sandbox list 2>/dev/null | awk '$1 ~ /^oc-/ {print $2" "$3" "$1}' | sort | tail -1 | awk '{print $3}')}"
[ -n "$SB" ] || { warn "no OpenClaw sandbox yet; run scripts/run.sh first"; exit 1; }
FILTER='ALLOWED|DENIED'
[ "${1:-}" = "--denied" ] && FILTER='DENIED'
say "Watching $SB"
openshell logs "$SB" --source sandbox --tail 2>/dev/null \
  | grep --line-buffered -E "$FILTER" | grep --line-buffered -vE "SSH:|PROC" \
  | sed -u -E 's/^\[[0-9.]+\] \[sandbox\] \[OCSF \] \[ocsf\] //'
