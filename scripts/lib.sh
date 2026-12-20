# Shared settings for the Only-You List scripts. Source it; do not run it.
# Every value can be overridden from the environment.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$HOME/.local/opt/node/bin:$HOME/.local/npm-global/bin:$HOME/.local/bin:$PATH"

detect_bridge_ip() {
  ip -4 -o addr show docker0 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1
}

NORTHPOLE_IP="${NORTHPOLE_IP:-$(detect_bridge_ip)}"
NORTHPOLE_IP="${NORTHPOLE_IP:-172.17.0.1}"
NORTHPOLE_PORT="${NORTHPOLE_PORT:-8787}"
OYL_WORKSPACE="${OYL_WORKSPACE:-$HOME/only-you/workspace}"
OYL_CONF="${OYL_CONF:-$HOME/.config/only-you}"
OYL_STATE="${OYL_STATE:-$HOME/.local/state/only-you}"
OYL_IMAGE="${OYL_IMAGE:-only-you/agent-tools:0.1}"
OYL_POLICY="$OYL_CONF/openshell-policy.yaml"
OPENSHELL_GATEWAY="${OPENSHELL_GATEWAY:-local}"

mkdir -p "$OYL_CONF" "$OYL_STATE"

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*" >&2; }
need() { command -v "$1" >/dev/null 2>&1 || { warn "missing: $1"; return 1; }; }

render_policy() {
  sed -e "s/\${NORTHPOLE_IP}/$NORTHPOLE_IP/g" -e "s/\${NORTHPOLE_PORT}/$NORTHPOLE_PORT/g" \
    "$ROOT/policy/openshell-policy.yaml.tmpl" > "$OYL_POLICY"
  chmod 644 "$OYL_POLICY"
}

wait_ready() { # wait_ready <sandbox> [seconds]
  local sb="$1" limit="${2:-120}" start=$SECONDS
  while ((SECONDS - start < limit)); do
    if openshell sandbox get "$sb" 2>/dev/null | grep -q "Ready: True"; then
      echo "$sb ready after $((SECONDS - start))s"
      return 0
    fi
    sleep 2
  done
  warn "$sb is not Ready after ${limit}s."
  warn "Known OpenShell 0.1.12 race: restart the OpenShell gateway, then retry."
  return 1
}
