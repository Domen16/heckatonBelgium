"""A stand-in for a Teams Workflow webhook, to test alerts without a real Teams channel.

  python scripts/mock_teams.py            (listens on http://localhost:8765/webhook)
  then, for one test run:  docker compose run --rm -e TEAMS_WEBHOOK_URL=http://host.docker.internal:8765/webhook collector watch match

It checks what Teams' Workflows trigger expects (a message with an Adaptive Card attachment, under 28 KB),
prints a short view of the card, saves it to logs/mock_teams/, and answers 202 like Teams does.
"""
from __future__ import annotations

import json
import pathlib
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

OUT = pathlib.Path(__file__).resolve().parent.parent / "logs" / "mock_teams"
OUT.mkdir(parents=True, exist_ok=True)


def check(body: bytes) -> list[str]:
    problems = []
    if len(body) > 28 * 1024:
        problems.append(f"too big: {len(body)} bytes (Teams limit 28 KB)")
    try:
        msg = json.loads(body)
    except ValueError:
        return problems + ["not JSON"]
    att = (msg.get("attachments") or [{}])[0]
    if msg.get("type") != "message":
        problems.append("type is not 'message'")
    if att.get("contentType") != "application/vnd.microsoft.card.adaptive":
        problems.append("attachment is not an Adaptive Card")
    card = att.get("content") or {}
    if card.get("type") != "AdaptiveCard" or not card.get("body"):
        problems.append("card has no body")
    return problems


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        problems = check(body)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        (OUT / f"card-{stamp}-{time.monotonic_ns() % 10**6}.json").write_bytes(body)
        try:
            card = json.loads(body)["attachments"][0]["content"]
            lines = [b.get("text", "") for b in card["body"] if b.get("type") == "TextBlock"]
            print(f"\n--- card received ({len(body)} bytes) ---\n" + "\n".join(l[:160] for l in lines)
                  + "\nbuttons: " + ", ".join(a["title"] for a in card.get("actions", [])))
        except (KeyError, IndexError, ValueError):
            pass
        print("OK: valid Teams Workflow card" if not problems else f"PROBLEMS: {problems}")
        sys.stdout.flush()
        self.send_response(400 if problems else 202)
        self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles: show the marks
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"mock Teams webhook on http://localhost:{port}/webhook  (cards saved in {OUT})")
    sys.stdout.flush()
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
