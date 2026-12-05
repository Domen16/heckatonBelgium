"""Teacher labels: Claude labels news items so the small local model can learn from them.

    python -m app.ai.label_claude --dry-run            # show the prompt and a cost estimate, send nothing
    python -m app.ai.label_claude --limit 1500         # Message Batches API (50% cheaper, usually < 1 h)
    python -m app.ai.label_claude --collect            # fetch results of a batch started with --no-wait
    python -m app.ai.label_claude --mode sync --limit 50   # small runs, results immediately

Credentials: ANTHROPIC_API_KEY, or on a laptop an `ant auth login` profile.
Labels are stored in news_labels with labeler = 'claude'; human labels from the Review page always win.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from psycopg.rows import dict_row

from .. import config, db
from . import classifier, taxonomy

log = logging.getLogger("label_claude")
STATE_KEY = "labels:claude:batch"
# $ per million tokens (input, output), standard API prices; the batch API halves them.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


def _client():
    import anthropic
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY or None)


def _select(limit: int, general: int) -> list[dict]:
    """Unlabelled items, newest first, plus a sample of general news as negative examples."""
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT n.id, n.source, n.title, n.summary, n.language, n.published_at FROM news_items n
                           WHERE n.scope <> 'general' AND NOT EXISTS
                                 (SELECT 1 FROM news_labels l WHERE l.news_id = n.id AND l.labeler = 'claude')
                           ORDER BY n.published_at DESC NULLS LAST LIMIT %s""", (limit,))
            items = cur.fetchall()
            if general:
                cur.execute("""SELECT n.id, n.source, n.title, n.summary, n.language, n.published_at FROM news_items n
                               WHERE n.scope = 'general' AND NOT EXISTS
                                     (SELECT 1 FROM news_labels l WHERE l.news_id = n.id AND l.labeler = 'claude')
                               ORDER BY random() LIMIT %s""", (general,))
                items += cur.fetchall()
    return items


def _params(item: dict, model: str) -> dict:
    return {
        "model": model,
        "max_tokens": 4000,  # thinking counts toward this; labels themselves are ~100 tokens
        "system": [{"type": "text", "text": taxonomy.SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": taxonomy.item_text(item)}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": taxonomy.TEACHER_SCHEMA}},
    }


def _save(news_id: int, text: str, model: str) -> None:
    raw = json.loads(text)
    classifier.store(news_id, "claude", model, taxonomy.normalise(raw), reason=str(raw.get("reason", ""))[:500])


def estimate(items: list[dict], model: str, batch: bool) -> str:
    tin = sum(len(taxonomy.item_text(i)) for i in items) / 3.5 + len(items) * 60
    tsys = len(taxonomy.SYSTEM_PROMPT) / 3.5
    tout = len(items) * 400  # label + short reason + low-effort thinking, rough
    pin, pout = PRICES.get(model, (4.0, 20.0))
    cost = (tin + tsys * len(items)) / 1e6 * pin + tout / 1e6 * pout
    if batch:
        cost /= 2
    return f"{len(items)} items, ~{(tin + tsys * len(items)) / 1e3:,.0f}k input and ~{tout / 1e3:,.0f}k output tokens, roughly ${cost:,.2f}"


def run_batch(items: list[dict], model: str, wait: bool) -> None:
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    client = _client()
    batch = client.messages.batches.create(requests=[
        Request(custom_id=f"news-{it['id']}", params=MessageCreateParamsNonStreaming(**_params(it, model))) for it in items])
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
    for res in client.messages.batches.results(info["batch_id"]):  # results arrive in any order: key by custom_id
        news_id = int(res.custom_id.split("-", 1)[1])
        if res.result.type != "succeeded":
            bad += 1
            continue
        msg = res.result.message
        if msg.stop_reason != "end_turn":
            bad += 1
            continue
        try:
            _save(news_id, "".join(b.text for b in msg.content if b.type == "text"), info["model"])
            ok += 1
        except (ValueError, KeyError) as e:
            log.warning("news %s: %s", news_id, e)
            bad += 1
    db.set_state(STATE_KEY, done=True, info=json.dumps({**info, "stored": ok, "failed": bad}))
    print(f"Stored {ok} labels; {bad} failed or were declined.")


def run_sync(items: list[dict], model: str) -> None:
    import anthropic
    client = _client()
    fallback = model in ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")

    def one(it: dict) -> bool:
        kw = _params(it, model)
        if fallback:
            kw |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            msg = client.beta.messages.create(**kw)
        except anthropic.APIStatusError as e:
            log.warning("news %s: HTTP %s %s", it["id"], e.status_code, e.message)
            return False
        if msg.stop_reason != "end_turn":
            log.warning("news %s: stop_reason %s", it["id"], msg.stop_reason)
            return False
        _save(it["id"], "".join(b.text for b in msg.content if b.type == "text"), msg.model)
        return True

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(one, items))
    print(f"Stored {sum(results)} labels; {len(results) - sum(results)} failed.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=1500, help="energy/regulator/TSO items to label (newest first)")
    ap.add_argument("--general", type=int, default=150, help="general-news items to add as negative examples")
    ap.add_argument("--mode", choices=["batch", "sync"], default="batch")
    ap.add_argument("--model", default=config.LABEL_MODEL)
    ap.add_argument("--no-wait", action="store_true", help="batch mode: exit after creating the batch")
    ap.add_argument("--collect", action="store_true", help="store the results of the last batch")
    ap.add_argument("--dry-run", action="store_true", help="print a sample prompt and cost estimate; send nothing")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    db.open_pool()
    db.init_schema()
    if a.collect:
        collect(poll=True)
        return
    items = _select(a.limit, a.general)
    if not items:
        print("Nothing to label.")
        return
    print(estimate(items, a.model, a.mode == "batch"))
    if a.dry_run:
        print("\n--- system prompt ---\n" + taxonomy.SYSTEM_PROMPT + "\n\n--- first item ---\n" + taxonomy.item_text(items[0]))
        return
    if a.mode == "batch":
        run_batch(items, a.model, wait=not a.no_wait)
    else:
        run_sync(items, a.model)


if __name__ == "__main__":
    main()
