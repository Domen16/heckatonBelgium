"""Fit Laya (convaiinnovations/laya, the `laya` package) to the triage labels, and score it.

Laya does not generate text. It reads a state (the change card) and answers typed questions with
calibrated probabilities. Triage becomes three kinds of question:

- important: send this story to the colleague now, yes or no;
- level: how important, on four steps (the label's 0-100 score, binned);
- agent_<id>: should this specialist investigate (asked only of stories labelled important).

`fit` keeps the reader frozen and learns one small head per question from the labelled cards in
data/train.jsonl, then calibrates on a held-out quarter of them. data/valid.jsonl is never fitted
on and gives the scores, next to the plain rarity rules on the same cards.

    .venv/bin/python fit_laya.py --zero-shot      # the shipped model, nothing learned
    .venv/bin/python fit_laya.py                  # fit, save to policy/, score on valid
    .venv/bin/python serve_laya.py                # then serve it to the app (LAYA_API=laya)
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("USE_TF", "0")
HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
LEVELS = ["routine, leave out", "worth a look", "important", "urgent, act today"]
LEVEL_MID = [15, 40, 62, 85]   # a level back to the 0-100 score scale, for the MAE

# Used when the app is not running; the app's own registry (GET /api/agents) wins.
AGENTS = {
    "balancing": "Balancing analyst: system imbalance, imbalance and activation prices",
    "grid": "Grid, flows and outages analyst: cross-border flows, power plant outages, neighbours' generation",
    "news": "News and regulation analyst: news, REMIT messages, regulator and TSO announcements",
    "prices": "Day-ahead price analyst: day-ahead prices, spreads, coupling",
    "renewables": "Renewables and forecasting analyst: wind, solar, load and their forecasts",
    "reserves": "Reserves and ancillary services analyst: FCR, aFRR, mFRR, area control error",
    "statistician": "Time-series statistician: checks whether a change is real or a data artefact",
}


def level_of(score: int) -> int:
    return 0 if score < 30 else 1 if score < 50 else 2 if score < 75 else 3


def agents_from_app(api: str) -> dict[str, str]:
    try:
        with urllib.request.urlopen(f"{api}/api/agents", timeout=5) as r:
            items = json.load(r)
        items = items.get("items") or items.get("agents") or items if isinstance(items, dict) else items
        out = {}
        for a in items:
            what = a.get("specialty") or a.get("description") or ""
            out[a["id"]] = f"{a.get('name') or a['id']}: {what}".rstrip(": ")
        return out or AGENTS
    except Exception:   # noqa: BLE001 - offline is fine, the built-ins cover the shipped agents
        return AGENTS


def questions(agents: dict[str, str]) -> dict:
    q = {
        "important": {"type": "choice",
                      "instructions": "You triage change alerts for the colleague described at the top of the card. "
                                      "Should this change story be sent to them now?",
                      "criteria": {"yes": "send it: rare, real and relevant to their work",
                                   "no": "leave it out: routine, seasonal, a copy, or not their field"}},
        "level": {"type": "score", "instructions": "How important is this change story for this colleague?",
                  "criteria": LEVELS},
    }
    for aid, desc in agents.items():
        q[f"agent_{aid}"] = {"type": "choice",
                             "instructions": f"This change story will be investigated. Should this specialist look at it? {desc}",
                             "criteria": {"yes": "yes, their field explains or is affected by it",
                                          "no": "no, not their field"}}
    return q


def load(split: str) -> list[dict]:
    rows = []
    for line in (DATA / f"{split}.jsonl").read_text().splitlines():
        m = json.loads(line)["messages"]
        if len(m) < 3 or not m[1]["content"].lstrip().startswith("COLLEAGUE"):
            continue   # news-label rows share the file; Laya's cards start with the colleague
        rows.append({"state": m[1]["content"], "label": json.loads(m[-1]["content"])})
    return rows


def gold(label: dict, agent_ids) -> dict:
    g = {"important": "yes" if label["important"] else "no", "level": level_of(int(label.get("score") or 0))}
    if label["important"]:
        chosen = {a["id"] for a in label.get("agents") or []}
        g.update({f"agent_{a}": "yes" if a in chosen else "no" for a in agent_ids})
    return g


def answer(res: dict, qid: str):
    a = res["answers"][qid]
    return a.get("choice", a.get("score"))


def score(agent, rows, qs, agent_ids) -> dict:
    preds, secs = [], []
    for i, r in enumerate(rows, 1):
        t = time.perf_counter()
        res = agent.predict(r["state"], qs)
        secs.append(time.perf_counter() - t)
        lvl = answer(res, "level")
        preds.append({"important": answer(res, "important") == "yes",
                      "p_important": res["answers"]["important"].get("probabilities", {}).get("yes"),
                      "score": LEVEL_MID[min(3, max(0, int(round(float(lvl)))))] if lvl is not None else 50,
                      "agents": {a for a in agent_ids if answer(res, f"agent_{a}") == "yes"},
                      "route": res.get("route")})
        print(f"\r{i}/{len(rows)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    golds = [r["label"] for r in rows]
    tp = sum(p["important"] and g["important"] for p, g in zip(preds, golds))
    pp, gp = sum(p["important"] for p in preds), sum(g["important"] for g in golds)
    f1s = []
    for p, g in zip(preds, golds):
        if p["important"] and g["important"]:
            want = {a["id"] for a in g.get("agents") or []}
            hit = len(p["agents"] & want)
            f1s.append(2 * hit / (len(p["agents"]) + len(want)) if (p["agents"] or want) else 1.0)
    return {"items": len(rows),
            "important_accuracy": round(sum(p["important"] == g["important"] for p, g in zip(preds, golds)) / len(rows), 3),
            "important_precision": round(tp / pp, 3) if pp else None,
            "important_recall": round(tp / gp, 3) if gp else None,
            "said_important": round(pp / len(rows), 3), "gold_important": round(gp / len(rows), 3),
            "agents_f1": round(statistics.mean(f1s), 3) if f1s else None,
            "score_mae": round(statistics.mean(abs(p["score"] - int(g.get("score") or 0)) for p, g in zip(preds, golds)), 1),
            "median_seconds": round(statistics.median(secs), 2)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zero-shot", action="store_true", help="score the shipped model without fitting")
    ap.add_argument("--reader", default=None, help='vegaml reader: default 0.8B, or "4b"')
    ap.add_argument("--device", default=None, help="mps, cpu or cuda (default: vegaml picks)")
    ap.add_argument("--out", default=str(HERE / "policy"), help="where the fitted heads and calibration go")
    ap.add_argument("--api", default=os.environ.get("API", "http://localhost:8080"))
    ap.add_argument("--limit", type=int, default=0, help="first N rows of each split only (a quick probe)")
    a = ap.parse_args()

    import laya

    agents = agents_from_app(a.api)
    qs = questions(agents)
    train, valid = load("train"), load("valid")
    if a.limit:
        train, valid = train[:a.limit], valid[:a.limit]
    print(f"{len(train)} train cards, {len(valid)} valid cards, {len(qs)} questions", file=sys.stderr)

    t = time.perf_counter()
    agent = laya.Agent(vegaml=a.reader or True, device=a.device)
    print(f"loaded {agent!r} on {agent.device} in {time.perf_counter() - t:.0f}s", file=sys.stderr)

    name = "laya-zero-shot" if a.zero_shot else "laya-fitted"
    report = None
    if not a.zero_shot:
        rows = [{"state": r["state"], "gold": gold(r["label"], agents)} for r in train]
        t = time.perf_counter()
        report = agent.fit(rows, qs)
        report["seconds"] = round(time.perf_counter() - t)
        agent.save_calibration(a.out)
        # serve_laya.py asks exactly these; next to the policy, whose manifest refuses files it does not list
        Path(a.out).with_suffix(".questions.json").write_text(json.dumps(qs, indent=2))
        print(f"fitted in {report['seconds']}s; heads serving: {report.get('serving')}", file=sys.stderr)

    res = {"name": name, "model": agent.model_id, "device": str(agent.device), **score(agent, valid, qs, list(agents))}
    if report:
        res["fit"] = {k: report[k] for k in ("n_rows", "n_fit", "n_calibrate", "serving", "kept", "seconds") if k in report}
        res["fit"]["heads"] = {q: {k: v for k, v in r.items() if k in ("fitted", "used_by_auto", "cv_accuracy", "engine_accuracy", "examples", "reason")}
                               for q, r in report["heads"].items()}
    print(json.dumps(res, indent=2, default=str))
    out = HERE.parent / "results"
    out.mkdir(exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
