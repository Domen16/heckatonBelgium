#!/usr/bin/env python3
"""Score a classifier endpoint against labelled items (standard library only).

    python eval.py --url http://localhost:8088/v1  --model default_model    --data data/test.jsonl --name lora-v1
    python eval.py --url http://localhost:11434/v1 --model llama3.1:latest  --data data/test.jsonl --name llama8b-baseline

data/test.jsonl holds colleagues' labels (the gold set); data/valid.jsonl holds Claude's labels.

Laya's triage (important? which agents?) is scored with --task laya on its own gold set:
    python eval.py --task laya --url http://localhost:8088/v1 --model default_model --data data/test_laya.jsonl --name laya-lora-v1
Results are printed and saved to results/<name>.json so runs can be compared.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.ai import taxonomy  # noqa: E402  (stdlib-only module shared with the app)


# Laya's answer (the app's laya.SCHEMA without bounds; that module needs the database, this script does not).
LAYA_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["important", "score", "reason", "agents"],
               "properties": {"important": {"type": "boolean"}, "score": {"type": "integer"}, "reason": {"type": "string"},
                              "agents": {"type": "array", "items": {
                                  "type": "object", "additionalProperties": False, "required": ["id", "evidence", "question"],
                                  "properties": {"id": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}},
                                                 "question": {"type": "string"}}}}}}


def call(url: str, model: str, messages: list[dict], fmt: str, schema: dict | None = None) -> tuple[str, float]:
    body = {"model": model, "messages": messages, "temperature": 0, "max_tokens": 600, "stream": False}
    if fmt == "json_schema":
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "label", "schema": schema or taxonomy.SCHEMA, "strict": True}}
    req = urllib.request.Request(f"{url.rstrip('/')}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.load(r)
    return out["choices"][0]["message"]["content"] or "", time.monotonic() - t0


def f1(pairs) -> float | None:
    tp = fp = fn = 0
    for p, g in pairs:
        p, g = set(p), set(g)
        tp, fp, fn = tp + len(p & g), fp + len(p - g), fn + len(g - p)
    return round(2 * tp / (2 * tp + fp + fn), 3) if tp + fp + fn else None


def _laya(text: str) -> dict:
    d = taxonomy.parse_json(text)
    return {"important": bool(d["important"]), "score": int(d.get("score") or 0),
            "agents": [a["id"] for a in (d.get("agents") or []) if isinstance(a, dict) and a.get("id")]}


def eval_laya(a, rows: list[dict]) -> dict:
    preds, golds, secs = [], [], []
    for i, row in enumerate(rows, 1):
        msgs = row["messages"]
        golds.append(_laya(msgs[-1]["content"]))
        try:
            text, s = call(a.url, a.model, msgs[:-1], a.response_format, LAYA_SCHEMA)
            preds.append(_laya(text))
            secs.append(s)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            preds.append(None)
        except urllib.error.URLError as e:
            sys.exit(f"cannot reach {a.url}: {e}")
        print(f"\r{i}/{len(rows)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    ok = [(p, g) for p, g in zip(preds, golds) if p is not None]
    tp = sum(p["important"] and g["important"] for p, g in ok)
    pp, gp = sum(p["important"] for p, _ in ok), sum(g["important"] for _, g in ok)
    both = [(p, g) for p, g in ok if p["important"] and g["important"]]
    return {
        "task": "laya", "name": a.name or a.model, "model": a.model, "url": a.url, "data": a.data, "items": len(rows),
        "valid_json": round(len(ok) / len(rows), 3),
        "important_accuracy": round(sum(p["important"] == g["important"] for p, g in ok) / len(rows), 3),
        "important_precision": round(tp / pp, 3) if pp else None,
        "important_recall": round(tp / gp, 3) if gp else None,
        "said_important": round(pp / len(ok), 3) if ok else None,   # an untrained model says yes to almost everything
        "agents_f1": f1([(p["agents"], g["agents"]) for p, g in both]),   # on stories both call important
        "score_mae": round(statistics.mean(abs(p["score"] - g["score"]) for p, g in ok), 1) if ok else None,
        "median_seconds": round(statistics.median(secs), 2) if secs else None,
    }


def save(res: dict) -> None:
    print(json.dumps(res, indent=2))
    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    (out / f"{res['name'].replace('/', '_').replace(':', '_')}.json").write_text(json.dumps(res, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", default="news", choices=["news", "laya"])
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", default="data/test.jsonl")
    ap.add_argument("--name", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--response-format", default="json_schema", choices=["json_schema", "none"])
    a = ap.parse_args()

    rows = [json.loads(line) for line in Path(a.data).read_text().splitlines() if line.strip()]
    if a.limit:
        rows = rows[:a.limit]
    if not rows:
        sys.exit(f"{a.data} is empty")
    if a.task == "laya":
        return save(eval_laya(a, rows))
    preds, golds, secs, invalid = [], [], [], 0
    for i, row in enumerate(rows, 1):
        msgs = row["messages"]
        gold = taxonomy.normalise(json.loads(msgs[-1]["content"]))
        try:
            text, s = call(a.url, a.model, msgs[:-1], a.response_format)
            pred = taxonomy.normalise(taxonomy.parse_json(text))
            secs.append(s)
        except (ValueError, KeyError, json.JSONDecodeError):
            invalid += 1
            pred = None
        except urllib.error.URLError as e:
            sys.exit(f"cannot reach {a.url}: {e}")
        preds.append(pred)
        golds.append(gold)
        print(f"\r{i}/{len(rows)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)

    ok = [(p, g) for p, g in zip(preds, golds) if p is not None]
    rel = lambda x: x["importance"] != "none"  # noqa: E731
    tp = sum(rel(p) and rel(g) for p, g in ok)
    pp, gp = sum(rel(p) for p, _ in ok), sum(rel(g) for _, g in ok)
    res = {
        "name": a.name or a.model, "model": a.model, "url": a.url, "data": a.data, "items": len(rows),
        "valid_json": round(len(ok) / len(rows), 3),
        "relevant_accuracy": round(sum(rel(p) == rel(g) for p, g in ok) / len(rows), 3),  # invalid output counts as wrong
        "relevant_precision": round(tp / pp, 3) if pp else None,
        "relevant_recall": round(tp / gp, 3) if gp else None,
        "importance_exact": round(sum(p["importance"] == g["importance"] for p, g in ok) / len(rows), 3),
        "products_f1": f1([(p["products"], g["products"]) for p, g in ok]),
        "item_type_exact": round(sum(p["item_type"] == g["item_type"] for p, g in ok) / len(rows), 3),
        "median_seconds": round(statistics.median(secs), 2) if secs else None,
    }
    save(res)


if __name__ == "__main__":
    main()
