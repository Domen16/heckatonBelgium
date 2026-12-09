"""Serve the fitted Laya to the app: one card in, the triage decision out.

Runs on the Mac itself, not in Docker, so the reader can use the GPU (MPS); the app reaches it at
http://host.docker.internal:8765/v1 (LAYA_API=laya in .env). It loads the shipped model, puts the
heads and calibration from policy/ (written by fit_laya.py) on top, and asks the same questions
the heads were fitted on.

    .venv/bin/python serve_laya.py                 # 127.0.0.1:8765, policy/, mps when there is one

    GET  /v1/models    the model's name, its questions and its fit results (the app's reachability check)
    POST /v1/ask       {"state": "...", "questions": {...}} -> {"answers": {id: {choice, probabilities, score}}}
    POST /v1/decide    {"card": "COLLEAGUE ..."} ->
                       {"important": true, "p_important": 0.81, "level": 2, "level_name": "important",
                        "score": 62, "agents": [{"id": "balancing", "p": 0.77}, ...], "seconds": 6.2}

Laya answers typed questions with probabilities; it writes no text. The app builds the reason and
each specialist's question from templates, and the evidence from the technique (app/ai/laya.py).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("USE_TF", "0")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fit_laya import LEVEL_MID, LEVELS, agents_from_app, questions  # noqa: E402

MAX_CARD = 60_000   # characters; a card is about 6,000


def load(policy: Path, device: str | None, api: str):
    import laya

    qs_file = policy.with_suffix(".questions.json")   # written by fit_laya.py next to the policy
    qs = json.loads(qs_file.read_text()) if qs_file.exists() else questions(agents_from_app(api))
    t = time.perf_counter()
    agent = laya.Agent(vegaml=True, device=device)
    fitted = policy.exists() and any(policy.iterdir())
    if fitted:
        agent.load_calibration(str(policy))
    print(f"loaded {agent!r} on {agent.device} in {time.perf_counter() - t:.0f}s; "
          f"{'fitted heads from ' + str(policy) if fitted else 'no fitted heads, zero-shot'}", file=sys.stderr)
    return agent, qs, fitted


def decide(agent, qs: dict, card: str) -> dict:
    t = time.perf_counter()
    res = agent.predict(card, qs)
    ans = res["answers"]

    def p_yes(qid: str) -> float:
        a = ans.get(qid) or {}
        p = (a.get("probabilities") or {}).get("yes")
        return float(p) if p is not None else (1.0 if a.get("choice") == "yes" else 0.0)

    lvl = ans.get("level", {}).get("score")
    level = min(3, max(0, int(round(float(lvl))))) if lvl is not None else 1
    important = (ans.get("important") or {}).get("choice") == "yes"
    agents = sorted(({"id": q[len("agent_"):], "p": round(p_yes(q), 3)} for q in qs if q.startswith("agent_")),
                    key=lambda a: -a["p"])
    return {"important": important, "p_important": round(p_yes("important"), 3), "level": level,
            "level_name": LEVELS[level], "score": LEVEL_MID[level], "agents": agents,
            "seconds": round(time.perf_counter() - t, 2)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--policy", default=str(HERE / "policy"))
    ap.add_argument("--device", default=None, help="mps, cpu or cuda (default: vegaml picks)")
    ap.add_argument("--api", default=os.environ.get("API", "http://localhost:8080"))
    a = ap.parse_args()

    agent, qs, fitted = load(Path(a.policy), a.device, a.api)
    name = "laya-fitted" if fitted else "laya-zero-shot"
    # What Admin -> Laya shows: the questions, and how this fit scored on the held-out cards (fit_laya.py).
    results = HERE.parent / "results" / f"{name}.json"
    manifest = Path(a.policy) / "manifest.json"
    info = {"id": name, "engine": agent.model_id, "questions": qs,
            "fitted_at": datetime.fromtimestamp(manifest.stat().st_mtime).astimezone().isoformat() if fitted and manifest.exists() else None,
            "fit": json.loads(results.read_text()) if results.exists() else None}
    zs_news = HERE.parent / "results" / "laya-zero-shot-news.json"   # the shipped model on the same news items
    info["zero_shot_news"] = json.loads(zs_news.read_text()).get("news") if zs_news.exists() else None
    lock = threading.Lock()   # one card at a time on the GPU; the app calls one by one anyway

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if self.path.rstrip("/") in ("/v1/models", "/health"):
                return self._send(200, {"data": [info]})
            self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path.rstrip("/") == "/v1/ask":
                return self._ask()
            if self.path.rstrip("/") != "/v1/decide":
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                card = json.loads(self.rfile.read(min(n, MAX_CARD * 2)) or b"{}").get("card") or ""
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": "send JSON: {\"card\": \"...\"}"})
            if not card.strip() or len(card) > MAX_CARD:
                return self._send(400, {"error": f"card must be 1 to {MAX_CARD} characters"})
            with lock:
                try:
                    out = decide(agent, qs, card)
                except Exception as e:   # noqa: BLE001 - the app falls back to the rules on any error
                    return self._send(500, {"error": f"{type(e).__name__}: {str(e)[:300]}"})
            self._send(200, {"model": name, **out})

        def _ask(self):
            """Any typed questions on any state (the app's news classification uses this). Questions the heads were
            fitted on use them; the rest are answered by the shipped model."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, MAX_CARD * 4)) or b"{}")
                state, questions = body.get("state") or "", body.get("questions") or {}
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": "send JSON: {\"state\": \"...\", \"questions\": {...}}"})
            if not state.strip() or len(state) > MAX_CARD or not isinstance(questions, dict) or not 0 < len(questions) <= 40:
                return self._send(400, {"error": f"state must be 1 to {MAX_CARD} characters, with 1 to 40 questions"})
            with lock:
                t = time.perf_counter()
                try:
                    res = agent.predict(state, questions)
                except Exception as e:   # noqa: BLE001
                    return self._send(500, {"error": f"{type(e).__name__}: {str(e)[:300]}"})
            answers = {q: {k: a.get(k) for k in ("choice", "probabilities", "score") if a.get(k) is not None}
                       for q, a in (res.get("answers") or {}).items()}
            self._send(200, {"model": name, "answers": answers, "seconds": round(time.perf_counter() - t, 2)})

        def log_message(self, fmt, *args):
            print(f"{self.address_string()} {fmt % args}", file=sys.stderr)

    print(f"Laya ({name}) on http://{a.host}:{a.port}/v1", file=sys.stderr)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
