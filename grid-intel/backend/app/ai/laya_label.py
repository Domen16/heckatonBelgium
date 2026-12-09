"""Training data for Laya: Claude's teacher labels, colleagues' labels and thumbs, exported for the LoRA trainer.

    python -m app.ai.laya_label --build 30          # store cards for the stories of the last 30 days x every profile
    python -m app.ai.laya_label --dry-run           # show the prompt and a cost estimate, send nothing
    python -m app.ai.laya_label --limit 500         # Claude labels the cards (Message Batches API, 50% cheaper)
    python -m app.ai.laya_label --collect           # store the results of a batch started with --no-wait
    python -m app.ai.laya_label --mode sync --limit 20

The prompt is Laya's own (laya.SYSTEM and the stored card), so Claude answers exactly the task Laya learns. Labels go to
laya_labels with labeler = 'claude'. Target per card in the export: a colleague's label (admin page) first, then a thumb
on the alert (decides importance; the routing comes from Claude), then Claude's label.
Splits (fixed by decision id): test = cards a colleague labelled; valid = about 10% of the rest; train = the rest.
Credentials: ANTHROPIC_API_KEY, or on a laptop an `ant auth login` profile.
"""
from __future__ import annotations

import argparse
import copy
import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Iterator

from psycopg.rows import dict_row

from .. import config, db
from . import agents as agent_reg, laya
from .analysts import BXL

log = logging.getLogger("laya_label")
STATE_KEY = "labels:laya:batch"
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}
UNSUPPORTED = ("minimum", "maximum", "maxItems", "minItems")


def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else []


def _plain(schema):
    """The schema without numeric and length bounds (checked after parsing instead)."""
    if isinstance(schema, dict):
        return {k: _plain(v) for k, v in schema.items() if k not in UNSUPPORTED}
    if isinstance(schema, list):
        return [_plain(x) for x in schema]
    return schema


TEACHER_SCHEMA = _plain(copy.deepcopy(laya.SCHEMA))


# ---------------------------------------------------------------- cards for labelling

def build(days: int = 30, per_profile: int = 60) -> int:
    """Store a card (with the rules' decision) for each story of the last `days` days and each profile that has none,
    so Claude and colleagues can label more than the stories that happened to reach an inbox."""
    from . import notify, profile as profiles
    since = (datetime.now(timezone.utc) - timedelta(days=days)).astimezone(BXL).date()
    rows = _rows("SELECT * FROM findings WHERE day_to >= %s ORDER BY every_days DESC", (since,))
    names = {r["id"]: r["name"] for r in _rows("SELECT id, name FROM series")}
    made = 0
    for pr in _rows("SELECT id FROM profiles ORDER BY created_at"):
        p = profiles.get(str(pr["id"]))
        if p is None:
            continue
        base = notify.CHANGE_CUT.get(p.get("change_sensitivity") or "normal", 30.0)
        follow, maybe, moves = notify._follow_map(p)
        thumbs = notify._thumbs(str(p["id"]))
        fb_sig, fb_det = notify._feedback(str(p["id"]), thumbs)
        passing, ok, cuts = [], {}, {}
        for f in rows:
            rel = notify._relevance(f, follow, maybe, moves, names)
            if rel is None:
                continue
            cut = base * rel[0] * notify.feedback_factor(f, fb_sig, fb_det)
            if f["every_days"] < cut / config.LAYA_RELAX:
                continue
            ok[f["id"]], cuts[f["id"]] = f["every_days"] >= cut, cut
            passing.append((f, rel[0], f"{rel[1]}; the setting lets through changes rarer than about 1 in {int(round(cut))} days"))
        n = 0
        for story in notify._stories(passing):
            lead, _, why = max(story, key=notify._lead_key)
            if _rows("SELECT 1 FROM laya_decisions WHERE profile_id = %s AND finding_id = %s", (str(p["id"]), lead["id"])):
                continue
            ids = [f["id"] for f, _, _ in story]
            ctx = notify.context(lead, ids)
            laya.decide(p, [f for f, _, _ in story], lead, why, ctx, rules_important=any(ok[i] for i in ids),
                        run_mode="offline", feedback=notify._thumb_card(lead, thumbs), sent_today=0,
                        cut=cuts[lead["id"]], use_model=False)
            n += 1
            if n >= per_profile:
                break
        made += n
        print(f"profile {p['label']}: {n} cards")
    return made


# ---------------------------------------------------------------- Claude

def _client():
    import anthropic
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY or None)


def _select(limit: int) -> list[dict]:
    return _rows("""SELECT d.id, d.card, d.finding_id FROM laya_decisions d
                    WHERE NOT EXISTS (SELECT 1 FROM laya_labels l WHERE l.decision_id = d.id AND l.labeler = 'claude')
                    ORDER BY d.id DESC LIMIT %s""", (limit,))


def _params(item: dict, model: str) -> dict:
    return {
        "model": model,
        "max_tokens": 4000,
        "system": [{"type": "text", "text": laya.SYSTEM, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": item["card"]}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": TEACHER_SCHEMA}},
    }


def _save(decision_id: int, text: str, model: str) -> None:
    raw = json.loads(text)
    d = _rows("SELECT d.finding_id, f.* FROM laya_decisions d JOIN findings f ON f.id = d.finding_id WHERE d.id = %s",
              (decision_id,))
    lead = d[0] if d else {"detector": "shift"}
    out = laya.normalise(raw, lead, {a["id"] for a in agent_reg.all_agents()})
    laya.label(decision_id, "claude", out["important"], out["agents"], out["reason"], out["score"], model)


def estimate(items: list[dict], model: str, batch: bool) -> str:
    tin = sum(len(i["card"]) for i in items) / 3.5 + len(items) * 40
    tsys = len(laya.SYSTEM) / 3.5
    tout = len(items) * 500
    pin, pout = PRICES.get(model, (4.0, 20.0))
    cost = (tin + tsys * len(items)) / 1e6 * pin + tout / 1e6 * pout
    if batch:
        cost /= 2
    return (f"{len(items)} cards, ~{(tin + tsys * len(items)) / 1e3:,.0f}k input and ~{tout / 1e3:,.0f}k output tokens, "
            f"roughly ${cost:,.2f}")


def run_batch(items: list[dict], model: str, wait: bool) -> None:
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    client = _client()
    batch = client.messages.batches.create(requests=[
        Request(custom_id=f"laya-{it['id']}", params=MessageCreateParamsNonStreaming(**_params(it, model))) for it in items])
    db.set_state(STATE_KEY, info=json.dumps({"batch_id": batch.id, "model": model, "n": len(items)}))
    print(f"Batch {batch.id} created with {len(items)} requests.")
    if wait:
        collect(poll=True)
    else:
        print("Run with --collect later to store the results.")


def collect(poll: bool = True) -> None:
    st = db.get_state(STATE_KEY)
    if not st or not st.get("info"):
        sys.exit("No batch recorded. Start one first.")
    info = json.loads(st["info"])
    client = _client()
    while True:
        b = client.messages.batches.retrieve(info["batch_id"])
        if b.processing_status == "ended":
            break
        if not poll:
            sys.exit(f"Batch {b.id} is {b.processing_status}: {b.request_counts.processing} still processing.")
        print(f"{time.strftime('%H:%M:%S')} {b.processing_status}: {b.request_counts.processing} processing, "
              f"{b.request_counts.succeeded} done", flush=True)
        time.sleep(30)
    ok = bad = 0
    for res in client.messages.batches.results(info["batch_id"]):  # any order: key by custom_id
        did = int(res.custom_id.split("-", 1)[1])
        if res.result.type != "succeeded" or res.result.message.stop_reason != "end_turn":
            bad += 1
            continue
        try:
            _save(did, "".join(b.text for b in res.result.message.content if b.type == "text"), info["model"])
            ok += 1
        except (ValueError, KeyError) as e:
            log.warning("decision %s: %s", did, e)
            bad += 1
    db.set_state(STATE_KEY, done=True, info=json.dumps({**info, "stored": ok, "failed": bad}))
    print(f"Stored {ok} labels; {bad} failed or were declined.")


def run_sync(items: list[dict], model: str) -> None:
    import anthropic
    client = _client()

    def one(it: dict) -> bool:
        try:
            msg = client.messages.create(**_params(it, model))
        except anthropic.APIStatusError as e:
            log.warning("decision %s: HTTP %s %s", it["id"], e.status_code, e.message)
            return False
        if msg.stop_reason != "end_turn":
            log.warning("decision %s: stop_reason %s", it["id"], msg.stop_reason)
            return False
        _save(it["id"], "".join(b.text for b in msg.content if b.type == "text"), msg.model)
        return True

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(one, items))
    print(f"Stored {sum(results)} labels; {len(results) - sum(results)} failed.")


# ---------------------------------------------------------------- export

def _bucket(i: int) -> int:
    return (i * 2654435761) % 4294967296 % 100


def target(d: dict) -> tuple[dict, str] | None:
    """The label a card is trained towards, and where it came from."""
    labels = d["labels"] or {}
    claude, human, thumb = labels.get("claude"), labels.get("human"), labels.get("thumb")
    route = (claude or {}).get("agents") or (d["agents"] if d["important"] else []) or []
    if human:
        agents = human.get("agents") if human.get("agents") else route
        return {"important": human["important"], "score": human.get("score") or (80 if human["important"] else 15),
                "reason": human.get("reason") or (claude or {}).get("reason") or "",
                "agents": agents if human["important"] else []}, "human"
    if thumb:
        return {"important": thumb["important"], "score": 80 if thumb["important"] else 15,
                "reason": (claude or {}).get("reason") or "", "agents": route if thumb["important"] else []}, "thumb"
    if claude:
        return {"important": claude["important"], "score": claude.get("score") or 50, "reason": claude.get("reason") or "",
                "agents": (claude.get("agents") or []) if claude["important"] else []}, "claude"
    return None


def target_json(t: dict) -> str:
    return json.dumps({"important": t["important"], "score": t["score"], "reason": t["reason"], "agents": t["agents"]},
                      ensure_ascii=False, separators=(", ", ": "))


def _decisions() -> list[dict]:
    return _rows("""SELECT d.id, d.card, d.source, d.important, d.score, d.reason, d.agents,
                           (SELECT jsonb_object_agg(l.labeler, jsonb_build_object('important', l.important, 'score', l.score,
                               'agents', l.agents, 'reason', l.reason)) FROM laya_labels l WHERE l.decision_id = d.id) AS labels
                    FROM laya_decisions d ORDER BY d.id""")


def split_of(d: dict, origin: str) -> str:
    """Colleagues' labels are the test set; the rest go to valid (1 in 10, by id) or train."""
    return "test" if origin == "human" else ("valid" if _bucket(d["id"]) < 10 else "train")


def heldout(split: str = "valid") -> dict:
    """The rarity rules on the cards of one split, against their labels: the baseline for fit_laya.py, which scores
    Laya on the same cards."""
    rows = _rows("""SELECT d.id, d.source, d.important, d.rules_important, d.agents,
                           (SELECT jsonb_object_agg(l.labeler, jsonb_build_object('important', l.important, 'score', l.score,
                               'agents', l.agents, 'reason', l.reason)) FROM laya_labels l WHERE l.decision_id = d.id) AS labels
                    FROM laya_decisions d""")
    pairs = []
    for d in rows:
        t = target(d)
        if t is not None and split_of(d, t[1]) == split:
            pairs.append((bool(d["rules_important"]), bool(t[0]["important"])))
    return laya.metrics(pairs)


def export(split: str) -> Iterator[str]:
    """JSONL lines (mlx_lm chat format) for split in train | valid | test | dpo."""
    for d in _decisions():
        t = target(d)
        if t is None:
            continue
        label, origin = t
        if split == "dpo":
            if origin in ("human", "thumb") and d["source"] == "laya" and d["important"] != label["important"]:
                yield json.dumps({"system": laya.SYSTEM, "prompt": d["card"], "chosen": target_json(label),
                                  "rejected": target_json({"important": d["important"], "score": d["score"] or 50,
                                                           "reason": d["reason"] or "", "agents": d["agents"] or []})},
                                 ensure_ascii=False) + "\n"
            continue
        if split_of(d, origin) == split:
            yield json.dumps({"messages": [{"role": "system", "content": laya.SYSTEM}, {"role": "user", "content": d["card"]},
                                           {"role": "assistant", "content": target_json(label)}]}, ensure_ascii=False) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", type=int, metavar="DAYS", help="store cards for the stories of the last DAYS days first")
    ap.add_argument("--limit", type=int, default=500, help="cards to label (newest first)")
    ap.add_argument("--mode", choices=["batch", "sync"], default="batch")
    ap.add_argument("--model", default=config.LABEL_MODEL)
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    db.open_pool()
    db.init_schema()
    agent_reg.seed()
    if a.collect:
        collect(poll=True)
        return
    if a.build:
        print(f"Stored {build(a.build)} new cards.")
    items = _select(a.limit)
    if not items:
        print("Nothing to label (no cards without a Claude label). Create profiles, or run with --build 30.")
        return
    print(estimate(items, a.model, a.mode == "batch"))
    if a.dry_run:
        print("\n--- system prompt ---\n" + laya.SYSTEM + "\n\n--- first card ---\n" + items[0]["card"])
        return
    if a.mode == "batch":
        run_batch(items, a.model, wait=not a.no_wait)
    else:
        run_sync(items, a.model)


if __name__ == "__main__":
    main()
