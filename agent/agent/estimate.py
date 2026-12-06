"""'What this may mean for Elia': one short interpretation by the small model, always labelled status=estimate.

One model call per digest (or per summary refresh). Rules, checked by code before anything is stored:
  - it cites at least one of the verified cards it was given, as [card:<id>], and no other id
  - every number in it appears in the cards it cites (no new figures)
  - it uses cautious words (may / could / might / likely): it is an interpretation, never a fact
If a check fails, nothing is stored and the digest simply has no estimate line.
ESTIMATE=off switches it off. The daily budget applies.
"""
from __future__ import annotations

import json
import os
import re
import uuid

from psycopg.types.json import Jsonb

from . import llm

PROMPT = """You help Elia, the Belgian electricity transmission system operator (TSO; also owns 50Hertz in Germany).
Below are VERIFIED CARDS (facts with sources). Write ONE or TWO short, plain sentences on what these may mean for
Elia (grid operation, balancing costs, investments, regulation, suppliers). This is an interpretation, not a fact:
use cautious words (may, could, might). Do not add numbers, dates or names that are not in the cards you cite.
Cite the cards you rely on right after the sentence, like [C1][C3]. Use only the labels from the list.
Return JSON only: {"text": "...", "cards": ["C1", ...]}"""
CAUTIOUS = re.compile(r"\b(may|might|could|likely|possibly|suggests?)\b", re.I)
CITE = re.compile(r"\[card:([^\]]+)\]")
NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def enabled() -> bool:
    return os.environ.get("ESTIMATE", "on").lower() not in ("off", "0", "false", "no")


TIME = re.compile(r"\b\d{1,2}:\d{2}\b")


def _nums(text: str) -> set[float]:
    """Numbers in a text. A clock time (04:45) is one token, not the numbers 4 and 45."""
    out = {t for t in TIME.findall(text)}
    for t in NUM.findall(TIME.sub(" ", text)):
        try:
            out.add(round(float(t.replace(",", "")), 2))
        except ValueError:
            pass
    return out


def check(text: str, cited: list[str], cards: dict[str, dict]) -> str | None:
    """None when the estimate may be stored, else the reason it may not. Pure."""
    if not text.strip():
        return "empty"
    if not cited:
        return "cites no card"
    unknown = [c for c in cited if c not in cards]
    if unknown:
        return f"cites cards it was not given: {unknown}"
    if not CAUTIOUS.search(text):
        return "states it as a fact (no may / could / might)"
    allowed = set()
    for c in cited:
        k = cards[c]
        allowed |= _nums(" ".join(str(k.get(f) or "") for f in ("title", "headline", "text")))
        allowed |= _nums(" ".join(str(s.get("published_at") or "") for s in k.get("sources", [])))
    new = [n for n in _nums(CITE.sub("", text)) if n not in allowed]
    if new:
        return f"numbers not in the cited cards: {new}"
    return None


def make(conn, cards: list[dict], scope: str = "summary", digest_id: int | None = None,
         owner: str | None = None) -> dict | None:
    """One model call. Returns the stored estimate (as a dict) or None (off, nothing to say, or a check failed)."""
    from .__main__ import log, spent_today
    if not enabled() or not cards or spent_today(conn) >= llm.DAILY_BUDGET:
        return None
    by_id = {c["id"]: c for c in cards[:10] if c["status"] == "verified"}
    if not by_id:
        return None
    alias = {f"C{i}": cid for i, cid in enumerate(by_id, 1)}      # short labels: easier for a small model
    lines = "\n".join(f"[{a}] {by_id[cid]['title']} | {by_id[cid]['headline'] or ''} | {by_id[cid]['text'][:300]}"
                      for a, cid in alias.items())
    msg, u = llm.chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": "CARDS\n" + lines}],
                      max_tokens=1200)
    log(conn, uuid.uuid4(), 1, f"estimate {scope}" + (f" digest {digest_id}" if digest_id else ""), u)
    try:
        data = json.loads(re.search(r"\{.*\}", msg["content"] or "", re.S).group(0))
        text = str(data.get("text", "")).strip()
        named = [*re.findall(r"\[(C\d+)\]", text), *[str(x).strip("[] ") for x in data.get("cards", [])]]
        cited = list(dict.fromkeys(alias.get(x, x) for x in named))
        text = re.sub(r"\[(C\d+)\]", lambda m: f"[card:{alias.get(m.group(1), m.group(1))}]", text)
    except Exception:
        print(f"estimate not stored: no JSON in the answer ({(msg.get('content') or '')[:120]!r})")
        return None
    why = check(text, cited, by_id)
    if why:
        print(f"estimate not stored: {why}")
        return None
    shown = [{"id": c, "title": by_id[c]["title"], "sources": by_id[c]["sources"]} for c in cited]
    row = conn.execute("""INSERT INTO intel_estimates (scope, digest_id, owner, text, card_ids, cards, model,
                                                       tokens_in, tokens_out, cost_usd)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, created_at""",
                       (scope, digest_id, owner, text, cited, Jsonb(shown, dumps=lambda o: json.dumps(o, default=str)),
                        llm.MODEL, u.tokens_in, u.tokens_out, u.cost)).fetchone()
    return {"id": row[0], "created_at": row[1], "status": "estimate", "text": text, "based_on": shown,
            "model": llm.MODEL, "cost_usd": float(u.cost),
            "note": "An interpretation by a small model, not a fact. Check the cards it cites."}


def markdown(e: dict) -> str:
    """The digest section: clearly marked as an estimate, with the cards it rests on."""
    based = "; ".join(c["title"] for c in e["based_on"])
    return (f"\n\n## What this may mean for Elia (estimate, not a fact)\n{CITE.sub('', e['text']).strip()}\n"
            f"_Based on: {based}. Interpretation by {e['model']}; check the cited items._\n")
