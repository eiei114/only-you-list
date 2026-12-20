#!/usr/bin/env bash
# One-time setup on the Linux/WSL host that runs OpenClaw and OpenShell.
#   - builds the sandbox image
#   - renders the OpenShell policy
#   - installs the workspace (AGENTS.md, USER.md, skill) for the Only-You Elf
#   - points OpenClaw at that workspace and at the OpenShell sandbox backend
# Safe to re-run. Your model/provider settings are not touched.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

for bin in docker openshell openclaw python3 curl; do need "$bin" || exit 1; done

say "Sandbox image $OYL_IMAGE"
if ! docker image inspect "$OYL_IMAGE" >/dev/null 2>&1; then
  docker build -t "$OYL_IMAGE" "$ROOT/image"
else
  echo "already built"
fi

say "OpenShell policy -> $OYL_POLICY (mock API at $NORTHPOLE_IP:$NORTHPOLE_PORT)"
render_policy

say "Workspace -> $OYL_WORKSPACE"
if [ -d "$OYL_WORKSPACE" ] && [ ! -f "$OYL_WORKSPACE/.only-you-workspace" ] && [ -n "$(ls -A "$OYL_WORKSPACE")" ]; then
  backup="$OYL_WORKSPACE.bak-$(date +%Y%m%d-%H%M%S)"
  warn "existing workspace moved to $backup"
  mv "$OYL_WORKSPACE" "$backup"
fi
mkdir -p "$OYL_WORKSPACE/skills" "$OYL_WORKSPACE/state" "$OYL_WORKSPACE/lists"
for f in AGENTS.md SOUL.md USER.md IDENTITY.md; do
  cp "$ROOT/workspace-template/$f" "$OYL_WORKSPACE/$f"
done
[ -f "$OYL_WORKSPACE/state/muted.json" ] || cp "$ROOT/workspace-template/state/muted.json" "$OYL_WORKSPACE/state/muted.json"
rm -rf "$OYL_WORKSPACE/skills/only-you-list"
cp -r "$ROOT/skills/only-you-list" "$OYL_WORKSPACE/skills/only-you-list"
rm -f "$OYL_WORKSPACE/BOOTSTRAP.md"
printf '{\n  "api": "http://%s:%s"\n}\n' "$NORTHPOLE_IP" "$NORTHPOLE_PORT" > "$OYL_WORKSPACE/oyl.config.json"
touch "$OYL_WORKSPACE/.only-you-workspace"

say "OpenShell plugin for OpenClaw"
if ! openclaw plugins list 2>/dev/null | grep -qi openshell; then
  openclaw plugins install @openclaw/openshell-sandbox
else
  echo "already installed"
fi

say "OpenClaw config"
openclaw config patch --stdin <<JSON
{
  "agents": {
    "defaults": {
      "workspace": "$OYL_WORKSPACE",
      "skipBootstrap": true,
      "sandbox": { "mode": "all", "backend": "openshell", "scope": "session", "workspaceAccess": "rw" }
    }
  },
  "plugins": {
    "entries": {
      "openshell": {
        "enabled": true,
        "config": {
          "command": "$(command -v openshell)",
          "gateway": "$OPENSHELL_GATEWAY",
          "from": "$OYL_IMAGE",
          "mode": "mirror",
          "autoProviders": false,
          "policy": "$OYL_POLICY",
          "remoteWorkspaceDir": "/sandbox/workspace",
          "remoteAgentWorkspaceDir": "/sandbox/agent"
        }
      }
    }
  }
}
JSON
openclaw config validate

say "Done. Next:"
echo "  scripts/northpole.sh start     # mock calendar, mail and board + dashboard"
echo "  scripts/policy-check.sh        # prove what the sandbox can and cannot do"
echo "  scripts/run.sh                 # ask the agent for today's Only-You List"
echo "  (restart the OpenClaw gateway if it was already running, so it picks up the config)"
