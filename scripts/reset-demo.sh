#!/usr/bin/env bash
# Put the demo back to its starting state: fresh mock data, fresh agent state, fresh sandboxes.
set -uo pipefail
. "$(dirname "$0")/lib.sh"

say "Mock services"
"$ROOT/scripts/northpole.sh" restart

say "Agent state in $OYL_WORKSPACE"
rm -f "$OYL_WORKSPACE"/state/{candidates,decisions}.json "$OYL_WORKSPACE/state/history.jsonl"
rm -rf "$OYL_WORKSPACE/lists"
mkdir -p "$OYL_WORKSPACE/lists"
cp "$ROOT/workspace-template/state/muted.json" "$OYL_WORKSPACE/state/muted.json"

say "OpenClaw sandboxes"
timeout 120 openclaw sandbox recreate --all --force 2>&1 | tail -3 || warn "sandbox recreate did not finish; check 'openshell sandbox list'"
