#!/usr/bin/env bash
# Ask the Only-You Elf for today's list through the OpenClaw gateway.
#   scripts/run.sh                          # default morning prompt
#   scripts/run.sh "❌ deals@snowmart.example"
# OYL_MODEL=provider/model overrides the model; OYL_SESSION reuses a session.
set -uo pipefail
. "$(dirname "$0")/lib.sh"

MESSAGE="${*:-Good morning. Run my Only-You List for today.}"
SESSION="${OYL_SESSION:-only-you-$(date +%Y%m%d-%H%M%S)}"
if [ -f "$HOME/.openclaw/.env" ]; then set -a; . "$HOME/.openclaw/.env"; set +a; fi

echo "session: $SESSION"
openclaw agent --agent main --session-id "$SESSION" ${OYL_MODEL:+--model "$OYL_MODEL"} \
  --message "$MESSAGE" --timeout "${OYL_TIMEOUT:-300}"
