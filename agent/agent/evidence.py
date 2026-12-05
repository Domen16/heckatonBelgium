"""One structure per sentence: the text, its clickable sources, and both checks (Domen, 2026-12-05:
"the verification and links is important so this needs to be combined").

  {"text": "...", "citations": [{type, id, label, publisher, url, value, happened_at, published_at, learned_at}],
   "code_check": {"ok": true}, "verification": {"verdict", "reason", "model"} or null}

Removed sentences stay visible: {"text", "removed_by": "code" | "verifier", "reason"}.
render() turns sentences into Markdown that reads like:
  The highest price was 780.8 EUR/MWh at 14:15 UTC. [Elia ods134 · 3 Dec 14:15 UTC · published 5 Dec](url) ✓ verified
"""
from __future__ import annotations

import re
from urllib.parse import quote

from . import citations

MARK = {"supported": "✓ verified", "partly": "◐ interpretation, partly supported",
        "not_verified": "⚠ not verified", None: "⚠ not verified"}


def _iso(ts):
    return ts.isoformat() if ts else None


def _safe_url(url: str) -> str:
    # Elia API URLs hold spaces and quotes; percent-encode them so Markdown links stay clickable.
    return quote(url, safe=":/?&=%#+,;@!$*()~.-_") if url else url


def lookup(conn, items: set[tuple[str, int]]) -> dict[tuple[str, int], dict]:
    """Source details for every cited item, read from the approved views."""
    out: dict = {}
    ids = {k: [i for kk, i in items if kk == k] for k in ("claim", "source", "doc")}
    with conn.cursor() as cur:
        if ids["claim"]:
            cur.execute("""SELECT c.id, c.subject, c.predicate, c.value_num, c.unit, c.happened_at, c.published_at,
                                  c.learned_at, s.publisher, s.url
                           FROM approved_claims c JOIN approved_sources s ON s.id = c.source_id
                           WHERE c.id = ANY(%s)""", (ids["claim"],))
            for i, subj, pred, val, unit, hap, pub, lea, publisher, url in cur:
                ds = re.search(r"datasets/(\w+)", url or "")
                publisher = f"{publisher} {ds.group(1)}" if ds else publisher
                out[("claim", i)] = {
                    "type": "claim", "id": i, "publisher": publisher, "url": _safe_url(url),
                    "value": f"{val:g} {unit or ''}".strip(), "metric": pred,
                    "label": f"{publisher} · {pred} {val:g} {unit or ''} · {hap:%d %b %H:%M} UTC"
                             + (f" · published {pub:%d %b}" if pub else ""),
                    "happened_at": _iso(hap), "published_at": _iso(pub), "learned_at": _iso(lea)}
        if ids["source"]:
            cur.execute("""SELECT id, publisher, url, published_at, fetched_at
                           FROM approved_sources WHERE id = ANY(%s)""", (ids["source"],))
            for i, publisher, url, pub, fetched in cur:
                day = re.search(r"(\d{4}-\d{2}-\d{2})T00", url or "")
                out[("source", i)] = {
                    "type": "source", "id": i, "publisher": publisher, "url": _safe_url(url),
                    "label": f"{publisher} data" + (f" for {day.group(1)}" if day else "")
                             + f" · fetched {fetched:%d %b %H:%M} UTC",
                    "happened_at": None, "published_at": _iso(pub), "learned_at": _iso(fetched)}
        if ids["doc"]:
            cur.execute("""SELECT c.id, s.publisher, s.title, s.url, s.published_at, c.learned_at
                           FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id
                           WHERE c.id = ANY(%s)""", (ids["doc"],))
            for i, publisher, title, url, pub, lea in cur:
                out[("doc", i)] = {
                    "type": "doc", "id": i, "publisher": publisher, "url": _safe_url(url), "title": title,
                    "label": f"{publisher}: {title}" + (f" · published {pub:%d %b %Y}" if pub else ""),
                    "happened_at": None, "published_at": _iso(pub), "learned_at": _iso(lea)}
    conn.rollback()
    return out


def build(conn, kept: list[str], verdicts: dict[str, dict] | None, model: str | None,
          labels: list[str] | None = None) -> list[dict]:
    """kept: sentences that passed the code check (and the verifier). verdicts: sentence -> verifier verdict."""
    cited = [[(k.lower(), int(i)) for k, i in citations.CITE.findall(s)] for s in kept]
    info = lookup(conn, {c for cs in cited for c in cs})
    out = []
    for n, (s, cs) in enumerate(zip(kept, cited)):
        v = (verdicts or {}).get(s)
        out.append({
            "text": s,
            "section": labels[n] if labels else None,
            "citations": [info[c] for c in dict.fromkeys(cs) if c in info],
            "code_check": {"ok": True},
            "verification": ({"verdict": v["verdict"], "reason": v["reason"], "model": model} if v else None)})
    return out


def removed(dropped: list[str]) -> list[dict]:
    """'sentence   <- reason' strings -> structured audit rows."""
    rows = []
    for d in dropped:
        text, _, reason = d.partition("   <- ")
        rows.append({"text": text.strip().lstrip("-• "), "reason": reason,
                     "removed_by": "verifier" if reason.startswith("verifier:") else "code"})
    return rows


def render(sentence: dict, bullet: bool = False) -> str:
    """Markdown: text without raw tags, then a link per source, then the verification mark."""
    text = citations.CITE.sub("", sentence["text"])
    text = re.sub(r"\[\s*\]|\(\s*\)", "", text)
    text = re.sub(r"\s+([.,;:])", r"\1", re.sub(r"\s{2,}", " ", text)).strip().lstrip("-• ")
    links = " ".join(f"[{c['label']}]({c['url']})" for c in sentence["citations"])
    v = sentence["verification"]
    mark = MARK.get(v["verdict"] if v else None, "⚠ not verified")
    if not v and not sentence["citations"]:
        mark = ""          # a plain "I don't know" states no fact: nothing to verify, no warning
    line = " ".join(x for x in (text, links, mark) if x)
    return f"- {line}" if bullet else line
