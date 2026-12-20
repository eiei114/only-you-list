#!/usr/bin/env bash
# Start/stop the North Pole mock services (calendar, mail, board, dashboard).
#   scripts/northpole.sh start|stop|restart|status
# The dashboard listens on 127.0.0.1 (human side, approvals happen here).
# The sandbox reaches the same API on the Docker bridge IP ($NORTHPOLE_IP).
set -uo pipefail
. "$(dirname "$0")/lib.sh"

LOG="$OYL_STATE/northpole.log"
running() { pgrep -f "mock/northpole.py" >/dev/null; }

start() {
  if running; then echo "already running"; return 0; fi
  setsid -f python3 "$ROOT/mock/northpole.py" --bind 127.0.0.1 --bind "$NORTHPOLE_IP" --port "$NORTHPOLE_PORT" \
    >"$LOG" 2>&1 </dev/null
  for _ in 1 2 3 4 5; do
    curl -fsS "http://127.0.0.1:$NORTHPOLE_PORT/api/today" >/dev/null 2>&1 && break
    sleep 1
  done
  status
}

stop() { pkill -f "mock/northpole.py" && echo "stopped" || echo "not running"; }

status() {
  if running; then
    echo "running: dashboard http://127.0.0.1:$NORTHPOLE_PORT/  sandbox API http://$NORTHPOLE_IP:$NORTHPOLE_PORT/api/"
    curl -fsS "http://127.0.0.1:$NORTHPOLE_PORT/api/today" && echo
  else
    echo "not running (log: $LOG)"
    return 1
  fi
}

case "${1:-status}" in
  start) start ;;
  stop) stop ;;
  restart) stop; sleep 1; start ;;
  status) status ;;
  *) echo "usage: $0 start|stop|restart|status" >&2; exit 2 ;;
esac
