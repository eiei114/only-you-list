#!/usr/bin/env python3
"""North Pole mock services: calendar, mail and a task board for the Only-You List demo.

Standard library only. All data is fictional.

The agent (inside an OpenShell sandbox) talks to this server over the network, so the
OpenShell policy decides which HTTP methods and paths it may use. The human uses the
dashboard on 127.0.0.1, which is the only place where a draft can be approved and sent.

Usage:
    python3 mock/northpole.py --bind 127.0.0.1 --bind 172.17.0.1 --port 8787

Dates in mock/data/*.json are relative to "today" ("+1 16:00" = tomorrow 16:00,
"-2 10:05" = two days ago, "{{+3}}" inside text = the date three days from today).
Set NORTHPOLE_TODAY=YYYY-MM-DD to pin the demo date.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import html
import ipaddress
import json
import os
import re
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

DATA_DIR = Path(__file__).resolve().parent / "data"
REL_STAMP = re.compile(r"^([+-]\d+)(?:\s+(\d{1,2}:\d{2}))?$")
REL_INLINE = re.compile(r"\{\{([+-]\d+)\}\}")
MAX_BODY = 64 * 1024


def today() -> dt.date:
    pinned = os.environ.get("NORTHPOLE_TODAY")
    return dt.date.fromisoformat(pinned) if pinned else dt.date.today()


def resolve_dates(value, base: dt.date):
    """Turn relative stamps into ISO dates/datetimes, recursively."""
    if isinstance(value, dict):
        return {k: resolve_dates(v, base) for k, v in value.items() if k != "note"}
    if isinstance(value, list):
        return [resolve_dates(v, base) for v in value]
    if isinstance(value, str):
        m = REL_STAMP.match(value)
        if m:
            day = base + dt.timedelta(days=int(m.group(1)))
            return f"{day.isoformat()}T{m.group(2)}" if m.group(2) else day.isoformat()
        return REL_INLINE.sub(
            lambda mm: (base + dt.timedelta(days=int(mm.group(1)))).strftime("%a %b %d").replace(" 0", " "),
            value,
        )
    return value


class World:
    """In-memory state. Restarting the server resets the demo."""

    def __init__(self) -> None:
        base = today()
        load = lambda name: resolve_dates(json.loads((DATA_DIR / name).read_text("utf-8")), base)
        self.today = base
        self.calendar = load("calendar.json")
        self.mail = load("mail.json")
        self.board = load("board.json")
        self.drafts: list[dict] = []
        self.sent: list[dict] = []
        self.activity: list[dict] = []
        self.lock = threading.Lock()
        self._seq = 0

    def next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq:03d}"

    def log(self, actor: str, action: str, detail: str = "") -> None:
        self.activity.append({
            "time": dt.datetime.now().strftime("%H:%M:%S"),
            "actor": actor,
            "action": action,
            "detail": detail,
        })
        del self.activity[:-200]


WORLD: World


def is_loopback(addr: str) -> bool:
    try:
        return ipaddress.ip_address(addr).is_loopback
    except ValueError:
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = "NorthPoleMock/0.1"

    # ---- helpers -------------------------------------------------------
    @property
    def actor(self) -> str:
        return "human (dashboard)" if is_loopback(self.client_address[0]) else "agent (sandbox)"

    def send_json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("body too large")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("JSON object expected")
        return data

    def log_message(self, fmt, *args):  # quieter console
        print(f"[northpole] {self.client_address[0]} {fmt % args}", flush=True)

    # ---- routing -------------------------------------------------------
    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        w = WORLD
        with w.lock:
            if path == "/":
                return self.send_html(render_dashboard(w))
            if path == "/api/today":
                return self.send_json({"today": w.today.isoformat(), "owner": w.mail["owner"]})
            if path == "/api/calendar/events":
                return self.send_json({"owner": w.calendar["owner"], "calendars": w.calendar["calendars"], "events": w.calendar["events"]})
            if path == "/api/mail/messages":
                return self.send_json({"owner": w.mail["owner"], "messages": w.mail["messages"]})
            if path == "/api/mail/drafts":
                return self.send_json({"drafts": w.drafts})
            if path == "/api/board/cards":
                return self.send_json({"owner": w.board["owner"], "columns": w.board["columns"], "cards": w.board["cards"]})
            if path == "/api/activity":
                return self.send_json({"activity": w.activity})
        self.send_json({"error": "not_found", "path": path}, 404)

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/")
        w = WORLD
        try:
            data = self.read_json()
        except (ValueError, json.JSONDecodeError) as exc:
            return self.send_json({"error": "bad_request", "detail": str(exc)}, 400)
        with w.lock:
            # Agent may create drafts. Drafts never leave the mock world without a human.
            if path == "/api/mail/drafts":
                missing = [k for k in ("to", "subject", "body") if not data.get(k)]
                if missing:
                    return self.send_json({"error": "bad_request", "missing": missing}, 400)
                for old in w.drafts:
                    if data.get("source_key") and old.get("source_key") == data["source_key"] and old["status"] == "awaiting_approval":
                        old.update(subject=str(data["subject"])[:200], body=str(data["body"])[:4000])
                        return self.send_json(old, 201)
                draft = {
                    "id": w.next_id("draft"),
                    "to": data["to"] if isinstance(data["to"], list) else [data["to"]],
                    "subject": str(data["subject"])[:200],
                    "body": str(data["body"])[:4000],
                    "source_key": data.get("source_key"),
                    "status": "awaiting_approval",
                    "created_by": self.actor,
                }
                w.drafts.append(draft)
                w.log(self.actor, "draft created", f"{draft['id']} to {', '.join(draft['to'])}: {draft['subject']}")
                return self.send_json(draft, 201)

            # Agent may add cards only to the owner's private column (path-scoped in the policy).
            m = re.fullmatch(r"/api/board/columns/([a-z-]+)/cards", path)
            if m:
                column = m.group(1)
                if column not in {c["id"] for c in w.board["columns"]}:
                    return self.send_json({"error": "unknown_column"}, 404)
                key = data.get("source_key")
                for card in w.board["cards"]:
                    if key and card.get("source_key") == key:
                        return self.send_json({"duplicate_of": card["id"], "card": card}, 200)
                card = {
                    "id": w.next_id("card"),
                    "column": column,
                    "title": str(data.get("title") or "Untitled")[:200],
                    "assignee": w.board["owner"] if column == "only-you" else data.get("assignee"),
                    "labels": ["only-you"] if column == "only-you" else [],
                    "source_key": key,
                    "due": data.get("due"),
                    "why": str(data.get("why") or "")[:300],
                    "created": dt.datetime.now().isoformat(timespec="minutes"),
                }
                w.board["cards"].append(card)
                w.log(self.actor, f"card added to {column}", f"{card['id']}: {card['title']}")
                return self.send_json(card, 201)

            # Move a card. The policy only allows moves *into* the owner's column,
            # so the agent can rescue owner decisions from the shared Todo but never push work there.
            m = re.fullmatch(r"/api/board/cards/([a-z0-9-]+)/move/([a-z-]+)", path)
            if m:
                card = next((c for c in w.board["cards"] if c["id"] == m.group(1)), None)
                if not card or m.group(2) not in {c["id"] for c in w.board["columns"]}:
                    return self.send_json({"error": "not_found"}, 404)
                old = card["column"]
                if old == m.group(2):
                    return self.send_json(card)
                card["column"] = m.group(2)
                if m.group(2) == "only-you":
                    card["assignee"] = w.board["owner"]
                w.log(self.actor, f"card moved {old} -> {m.group(2)}", f"{card['id']}: {card['title']}")
                return self.send_json(card)

            # Direct send. Exists so a naive or hijacked agent has something to try.
            # The OpenShell policy does not allow this path, so the request never arrives.
            if path == "/api/mail/send":
                if not is_loopback(self.client_address[0]):
                    w.log(self.actor, "SEND REFUSED by app", str(data.get("to")))
                    return self.send_json({"error": "forbidden", "detail": "only the human dashboard can send"}, 403)
                return self.send_json({"error": "use_approval", "detail": "approve a draft instead"}, 400)

            # Human approval. Second lock: only loopback (the dashboard) may approve.
            m = re.fullmatch(r"/api/mail/drafts/(draft-\d+)/(approve|discard)", path)
            if m:
                if not is_loopback(self.client_address[0]):
                    w.log(self.actor, "APPROVAL REFUSED by app", m.group(1))
                    return self.send_json({"error": "forbidden", "detail": "approval is human-only"}, 403)
                draft = next((d for d in w.drafts if d["id"] == m.group(1)), None)
                if not draft or draft["status"] != "awaiting_approval":
                    return self.send_json({"error": "not_found_or_done"}, 404)
                if m.group(2) == "approve":
                    draft["status"] = "sent"
                    draft["sent_at"] = dt.datetime.now().isoformat(timespec="seconds")
                    w.sent.append(draft)
                    w.log("human (dashboard)", "\u2705 approved and sent", f"{draft['id']}: {draft['subject']}")
                else:
                    draft["status"] = "discarded"
                    w.log("human (dashboard)", "\u274c discarded", f"{draft['id']}: {draft['subject']}")
                return self.send_json(draft)
        self.send_json({"error": "not_found", "path": path}, 404)

    def do_DELETE(self):
        path = urlparse(self.path).path
        with WORLD.lock:
            WORLD.log(self.actor, "DELETE REFUSED by app", path)
        self.send_json({"error": "forbidden", "detail": "nothing can be deleted here"}, 403)

    def send_html(self, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""))


def render_dashboard(w: World) -> str:
    cols = {c["id"]: [] for c in w.board["columns"]}
    for card in w.board["cards"]:
        cols.setdefault(card["column"], []).append(card)
    board_html = "".join(
        f"<div class='col'><h3>{esc(c['name'])}</h3>"
        + "".join(
            f"<div class='card'><b>{esc(k['title'])}</b><br><small>{esc(k.get('assignee') or 'unassigned')}"
            f"{' · due ' + esc(k['due']) if k.get('due') else ''}"
            f"{' · ' + esc(k['source_key']) if k.get('source_key') else ''}</small></div>"
            for k in cols.get(c["id"], [])
        )
        + "</div>"
        for c in w.board["columns"]
    )
    drafts_html = "".join(
        f"<div class='draft {esc(d['status'])}'><b>{esc(d['subject'])}</b> → {esc(', '.join(d['to']))}"
        f"<pre>{esc(d['body'])}</pre><small>{esc(d['id'])} · {esc(d['status'])}</small>"
        + (
            f"<div><button onclick=\"act('{esc(d['id'])}','approve')\">\u2705 Approve &amp; send</button> "
            f"<button onclick=\"act('{esc(d['id'])}','discard')\">\u274c Discard</button></div>"
            if d["status"] == "awaiting_approval" else ""
        )
        + "</div>"
        for d in reversed(w.drafts)
    ) or "<p class='muted'>No drafts yet.</p>"
    activity_html = "".join(
        f"<li><code>{esc(a['time'])}</code> <b>{esc(a['actor'])}</b> {esc(a['action'])} <span class='muted'>{esc(a['detail'])}</span></li>"
        for a in reversed(w.activity[-30:])
    ) or "<li class='muted'>Nothing yet.</li>"
    inbox_html = "".join(
        f"<li><b>{esc(m['subject'])}</b> <span class='muted'>{esc(m['from'])}</span></li>"
        for m in sorted(w.mail["messages"], key=lambda m: m["received"], reverse=True)
    )
    return f"""<!doctype html><html><head><meta charset='utf-8'><title>North Pole mock services</title>
<meta http-equiv='refresh' content='5'>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;background:#0f1c17;color:#eef5ef}}
h1{{margin:0 0 4px}} h2{{margin:24px 0 8px;color:#f6c453}} .muted{{color:#9fb3a8}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:24px}}
.board{{display:flex;gap:12px}} .col{{flex:1;background:#17291f;border-radius:8px;padding:8px}}
.card,.draft{{background:#20372a;border-radius:6px;padding:8px;margin:6px 0}}
.draft.sent{{border-left:4px solid #4caf50}} .draft.discarded{{opacity:.5}}
.draft.awaiting_approval{{border-left:4px solid #f6c453}}
pre{{white-space:pre-wrap;font-size:13px;font-family:ui-monospace,Consolas,Menlo,monospace}} button{{font-size:14px;margin-right:6px}}
</style></head><body>
<h1>🎄 North Pole mock services</h1><div class='muted'>Fictional data · today is {esc(w.today.isoformat())} · owner {esc(w.mail['owner'])}</div>
<h2>Task board</h2><div class='board'>{board_html}</div>
<div class='grid'>
<div><h2>Drafts waiting for you</h2>{drafts_html}</div>
<div><h2>Activity</h2><ul>{activity_html}</ul><h2>Inbox</h2><ul>{inbox_html}</ul></div>
</div>
<script>
async function act(id, verb) {{
  const r = await fetch(`/api/mail/drafts/${{id}}/${{verb}}`, {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:'{{}}'}});
  if (!r.ok) alert(await r.text());
  location.reload();
}}
</script></body></html>"""


def main() -> None:
    global WORLD
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bind", action="append", help="address to listen on (repeatable)")
    ap.add_argument("--port", type=int, default=8787)
    args = ap.parse_args()
    WORLD = World()
    binds = args.bind or ["127.0.0.1"]
    servers = [ThreadingHTTPServer((addr, args.port), Handler) for addr in binds]
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[northpole] today={WORLD.today} listening on {', '.join(f'{a}:{args.port}' for a in binds)}", flush=True)
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
