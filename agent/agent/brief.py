"""The briefer: one page per watch, from that watch's notifications.

  python -m agent digest --as ana [--watch ID] [--period daily|weekly|all]
  python -m agent digests --as ana              (list stored digests)

Code does everything that must be exact: pick and rank the items, fetch each item's evidence
(peak claim, averages, document text) with its citation. The model ONLY writes the page from
those items. Then the citation checker verifies every sentence (documents need an exact quote)
and code builds the sources list. Then the verifier model (verify.py) reads every remaining
sentence next to the same items and removes what does not follow from them.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import uuid

from psycopg.types.json import Jsonb

from common import channels

from . import citations, evidence, llm, tools, verify

PERIOD = {"daily": dt.timedelta(days=1), "weekly": dt.timedelta(days=7), "all": dt.timedelta(days=3650)}
SEV = {"major": 0, "notable": 1, "info": 2}
MAX_ITEMS = 8
DOC_RULES = ("new_document", "document_version")
SECTIONS = (("Headlines", "HEADLINES"), ("Why this matters for you", "WHY THIS MATTERS"), ("Watch next", "WATCH NEXT"))

PROMPT = """You write a one-page market briefing for {name}, {job} (products: {products}; regions: {regions}).
Use ONLY the numbered items below. Never add facts, causes, sources or numbers that are not in an item.
Style for this reader: {style}
Write exactly these three sections, each header on its own line:
HEADLINES
Exactly {n} bullets: one per item, in the given order. Rewrite each item as ONE short plain sentence in
your own words (do not copy the item line), ending with that item's citation before the period.
- data item: state the key number and the date. Example of the style:
  - The imbalance price peaked at 780.8 EUR/MWh on 3 Dec at 14:15 UTC [claim:617].
{doc_rule}WHY THIS MATTERS
1 to 3 sentences on why these items matter for a {job}. No numbers.
WATCH NEXT
1 or 2 sentences on which items to follow up. No predictions, no numbers."""

DOC_RULE = """- document item: say who published what and when, and you MUST include a short exact quote (5 to 12 words)
  copied word for word from its text, in double quotes. A document sentence without a quote is deleted.
  Example of the style:
  - ACER reported on 13 Nov that E-Control "has fined the managing director of a balancing service provider" [doc:120].
  Only document items get quotes.
"""
ECHO = re.compile(r"\b(?:data|document)\s*\||\bcite as\b|\btext:|<<|>>", re.I)   # copied item lines


def _items(conn, owner: str, watch_id: int, since: dt.datetime):
    rows = conn.execute("""
        SELECT c.id, c.rule, c.severity, c.summary, c.happened_from, c.new_value, c.old_value, c.claim_ids,
               c.source_ids, c.products, c.regions, c.baseline
        FROM notifications n JOIN approved_changes c ON c.id = n.change_id
        WHERE n.owner = %s AND n.watch_id = %s AND n.created_at >= %s""", (owner, watch_id, since)).fetchall()
    return rows


def _rank(rows, products, regions):
    def key(r):
        match = len(set(r[9]) & set(products or [])) + len(set(r[10]) & set(regions or []))
        return (SEV[r[2]], -match, -r[4].timestamp())
    return sorted(rows, key=key)[:MAX_ITEMS]


def _evidence(conn, row, seen: tools.Seen) -> str:
    """One item for the model, with its ready-made citation; registers what may be cited."""
    cid, rule, sev, summary, when, new, old, claim_ids, source_ids, *_ = row
    if rule == "graph_fact":
        # a verified graph fact: cite the document part its line was read from
        ids = (row[11] or {}).get("relation_ids", [])
        ch = conn.execute("""
            SELECT c.id, c.text, g.quote FROM graph_lines g JOIN approved_chunks c ON c.id = g.chunk_id
            WHERE g.id = ANY(%s) ORDER BY g.quote ~ '[0-9]' DESC, g.id LIMIT 1""", (ids,)).fetchone()
        if ch:
            seen.chunks.add(ch[0])
            # the verified quote, cut to at most 12 words: small models copy a given quote, but rarely pick one
            words = ch[2].split()
            quote = " ".join(words[:12])
            if getattr(seen, "quotes", None) is not None:
                seen.quotes[ch[0]] = quote
            what = summary.split(': "')[0]                 # "E-Control fines ..." without the long quote
            return (f'document | {what} | quote to copy exactly: "{quote}" '
                    f"| cite as [doc:{ch[0]}] | text: <<{ch[1][:600]}>>")
        return f"{summary} (no document text available; do not cite it)"
    if rule in DOC_RULES:
        ch = conn.execute("""
            SELECT c.id, c.text FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id
            WHERE s.url = (SELECT url FROM approved_sources WHERE id = %s)
            ORDER BY c.chunk_index LIMIT 1""", (source_ids[-1],)).fetchone()
        if ch:
            seen.chunks.add(ch[0])
            return f"document | {summary} | cite as [doc:{ch[0]}] | text: <<{ch[1][:600]}>>"
        return f"{summary} (no document text available; do not cite it)"
    if new is not None and claim_ids:
        peak = conn.execute("SELECT id FROM approved_claims WHERE id = ANY(%s) AND value_num = %s LIMIT 1",
                            (claim_ids, new)).fetchone()
        if peak:
            seen.claims.add(peak[0])
            if old is not None and len(claim_ids) > 1:          # revisions cite old and new
                seen.claims.update(claim_ids)
                return f"data | {summary} | cite old value as [claim:{claim_ids[0]}], new value as [claim:{peak[0]}]"
            return f"data | {summary} | cite {new:g} as [claim:{peak[0]}]"
    if not source_ids:      # e.g. source_health alerts: about a source, not from one
        return f"{summary} (no source document; do not cite it)"
    # averages (daily_move): the whole fetch is the source; the two averages are known values
    seen.sources.update(source_ids)
    seen.values.update(float(v) for v in (new, old) if v is not None)
    return f"data | {summary} | cite as [source:{source_ids[-1]}]"


def _add_quote(line: str, quotes: dict[int, str]) -> str:
    """A headline that cites a graph fact's document but quotes nothing gets that fact's VERIFIED quote,
    added by code (small models rarely copy one). The quote is exact by construction; the citation check
    and the verifier still judge the whole sentence."""
    m = re.search(r"\[doc:(\d+)\]", line)
    if not m or '"' in line or "“" in line or int(m.group(1)) not in quotes:
        return line
    return line[:m.start()].rstrip().rstrip(".") + f' ("{quotes[int(m.group(1))]}") ' + line[m.start():]


def _sections(text: str) -> dict[str, str]:
    out, cur = {"HEADLINES": [], "WHY THIS MATTERS": [], "WATCH NEXT": []}, None
    for line in text.splitlines():
        head = line.strip().strip("#*: ").upper()
        if head in out:
            cur = head
        elif cur and line.strip():
            out[cur].append(line.strip())
    return {k: "\n".join(v) for k, v in out.items()}


def build(conn, owner: str, watch_id: int | None, period: str | None) -> dict:
    """Builds, verifies and stores one digest. Returns it as data (used by the CLI and the API)."""
    from .__main__ import Refused, log, spent_today            # same cost log and budget as `ask`
    user = conn.execute("""SELECT u.display_name, u.job_title, u.products, u.regions, p.digest
                           FROM app_users u LEFT JOIN role_packs p ON p.key = u.role_pack
                           WHERE u.username = %s AND u.active""", (owner,)).fetchone()
    if not user:
        raise Refused(f"{owner} is not an active user", 1)
    name, job, products, regions, pack = user
    pack = pack or {}                     # role pack (migration 22): how many headlines, in which style
    n_items = max(1, min(int(pack.get("headlines", 5)), MAX_ITEMS))
    style = pack.get("style", "Clear and short.")
    w = conn.execute("""SELECT id, name, timing, channel FROM watches WHERE owner = %s AND active
                        AND (%s::bigint IS NULL OR id = %s) ORDER BY id LIMIT 1""",
                     (owner, watch_id, watch_id)).fetchone()
    if not w:
        raise Refused(f"{owner} has no active watch" + (f" with id {watch_id}" if watch_id else ""), 1)
    wid, wname, timing, channel = w
    period = period or ("weekly" if timing == "weekly" else "daily")
    now = dt.datetime.now(dt.timezone.utc)
    since = now - PERIOD[period]

    rows = _rank(_items(conn, owner, wid, since), products, regions)[:n_items]
    head = (f"# Briefing: {wname}\n_For {name} ({job}) | {period} digest, "
            f"{since:%Y-%m-%d %H:%M} to {now:%Y-%m-%d %H:%M} UTC_\n")
    usage, dropped, used = llm.Usage(0, 0), [], {"claim": set(), "source": set(), "doc": set()}
    vcost, vlat, verified = 0.0, 0.0, "off"
    sentences_out: list[dict] = []
    if not rows:
        md = head + "\nNothing new for this watch in this period.\n"          # no model call, $0
    else:
        if spent_today(conn) >= llm.DAILY_BUDGET:
            raise Refused(f"Daily budget of ${llm.DAILY_BUDGET} reached.", 3)
        seen = tools.Seen()
        quotes: dict[int, str] = {}          # doc chunk -> verified quote (graph facts), see _add_quote
        seen.quotes = quotes
        shown = rows[:n_items]
        items = "\n".join(f"{i}. {_evidence(conn, r, seen)}" for i, r in enumerate(shown, 1))
        has_doc = "document |" in items
        msgs = [{"role": "system", "content": PROMPT.format(
                    name=name, job=job, products=", ".join(products or []) or "any",
                    regions=", ".join(regions or []) or "any", n=len(shown), doc_rule=DOC_RULE if has_doc else "",
                    style=style)},
                {"role": "user", "content": "ITEMS\n" + items}]
        msg, usage = llm.chat(msgs, max_tokens=900)
        log(conn, uuid.uuid4(), 1, f"digest watch {wid} for {owner}", usage)
        if os.environ.get("BRIEF_DEBUG"):
            print("RAW MODEL OUTPUT:\n" + msg["content"] + "\n----")
        parts = _sections(msg["content"])
        sections = {}
        for title, key in SECTIONS:
            raw_lines = parts[key].splitlines()
            if key == "HEADLINES":
                raw_lines = [_add_quote(l, quotes) for l in raw_lines]
            echoes = [l for l in raw_lines if ECHO.search(l)]
            dropped += [f"{l.strip()}   <- copied an item line instead of writing a sentence" for l in echoes]
            kept, drop, _ = citations.check(conn, "\n".join(l for l in raw_lines if not ECHO.search(l)),
                                            seen, require_quotes=True)
            dropped += drop
            lines, cited = [], set()
            for l in (l.lstrip("-• ").strip() for l in kept.splitlines()):
                if not l or re.fullmatch(r"(DATA|DOCUMENT)\W*", l):          # stray item labels
                    continue
                key_c = frozenset(citations.CITE.findall(l))
                if key == "HEADLINES" and key_c and key_c in cited:           # same item twice
                    continue
                cited.add(key_c)
                lines.append(l)
            sections[key] = lines[:5] if key == "HEADLINES" else lines

        # Second check: the verifier model reads every remaining sentence next to the items the briefer got.
        verify_note = " Verifier off (VERIFY=off)."
        vmap = vmodel = None
        if verify.enabled():
            every = [(key, l) for key, ls in sections.items() for l in ls]
            v = verify.judge(conn, [l for _, l in every], seen, kind="digest", ref=f"watch {wid} for {owner}",
                             shared_evidence=items,
                             labels=["headline" if k == "HEADLINES" else "interpretation" for k, _ in every],
                             reader=f"{name}, {job}; products {', '.join(products or []) or 'any'}; "
                                    f"regions {', '.join(regions or []) or 'any'}")
            vcost, vlat = v["cost_usd"], v["latency_s"]
            verified = f"not verified ({v['error']})" if v["error"] else f"yes, by {v['model']}"
            if v["error"]:
                verify_note = f" NOT VERIFIED by the verifier model ({v['error']})."
            else:
                vmap, vmodel = {x["sentence"]: x for x in v["verdicts"]}, v["model"]
                gone = {s for s, _ in v["removed"]}
                dropped += [f"{s}   <- {why}" for s, why in v["removed"]]
                sections = {k: [l for l in ls if l not in gone] for k, ls in sections.items()}
                verify_note = f" Verified by {v['model']}: {len(gone)} of them removed by the verifier."
                if not any(sections.values()):
                    sections["HEADLINES"] = [verify.IDK]
        for ls in sections.values():
            for l in ls:
                for k, i in citations.CITE.findall(l):
                    if int(i) in {"claim": seen.claims, "source": seen.sources, "doc": seen.chunks}[k.lower()]:
                        used[k.lower()].add(int(i))
        # Each sentence carries its clickable sources and its verification mark (evidence.py).
        body = []
        for title, key in SECTIONS:
            label = "headline" if key == "HEADLINES" else "interpretation"
            part = evidence.build(conn, sections[key], vmap, vmodel, [label] * len(sections[key]))
            sentences_out += part
            text = "\n".join(evidence.render(s, bullet=True) for s in part)
            body.append(f"\n## {title}\n{text or '_(nothing verifiable)_'}")
        footer = citations.sources_footer(conn, used)
        audit = "\n".join(f"- ~~{r['text'][:160]}~~ ({r['removed_by']}: {r['reason'][:140]})"
                          for r in evidence.removed(dropped))
        md = (head + "".join(body) + "\n\n## Sources\n"
              + "\n".join(f"- {l.strip()}" for l in footer.splitlines())
              + (f"\n\n## Removed by the checks (audit)\n{audit}" if audit else "")
              + f"\n\n_Checked: {len(dropped)} sentence(s) removed.{verify_note} Model {llm.MODEL}, "
                f"{usage.tokens_in} in / {usage.tokens_out} out = ${usage.cost:.6f}"
                + (f"; verifier ${vcost:.6f}, {vlat:.1f}s" if vcost else "") + "._\n")

    # Optional: one more small-model call for "what this may mean for Elia", labelled an estimate (estimate.py).
    est = None
    if rows:
        from . import cards as intel, estimate
        try:
            est = estimate.make(conn, intel.top(conn, owner), "digest", owner=owner)
        except Exception as e:                       # an estimate must never break a digest
            print(f"estimate skipped: {type(e).__name__}: {e}")
            conn.rollback()
        if est:
            md += estimate.markdown(est)
    removed = evidence.removed(dropped)
    did = conn.execute("""INSERT INTO digests (watch_id, owner, period_from, period_to, markdown, change_ids, dropped,
                                               model, tokens_in, tokens_out, cost_usd, sentences, removed)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                       (wid, owner, since, now, md, [r[0] for r in rows], Jsonb(dropped), llm.MODEL,
                        usage.tokens_in, usage.tokens_out, float(usage.cost) + vcost,
                        Jsonb(sentences_out), Jsonb(removed))).fetchone()[0]
    delivery = None
    if channel != "feed":
        delivery = channels.send(conn, owner, channel, digest_message(wname, name, period, sentences_out),
                                 watch_id=wid, digest_id=did)
    return {"id": did, "watch_id": wid, "owner": owner, "period": period, "period_from": since.isoformat(),
            "period_to": now.isoformat(), "markdown": md, "change_ids": [r[0] for r in rows], "dropped": dropped,
            "tokens_in": usage.tokens_in, "tokens_out": usage.tokens_out, "cost_usd": float(usage.cost) + vcost,
            "sentences": sentences_out, "removed": removed,
            "delivery": delivery, "verified": verified, "verifier_cost_usd": vcost, "verifier_latency_s": vlat, "model": llm.MODEL,
            "estimate": est}


def digest(conn, owner: str, watch_id: int | None, period: str | None) -> int:
    from .__main__ import Refused
    try:
        d = build(conn, owner, watch_id, period)
    except Refused as e:
        print(f"REFUSED: {e}")
        return e.code
    print(d["markdown"])
    if d["dropped"]:
        print("REMOVED BY THE CHECKER:\n" + "\n".join(f"  - {x}" for x in d["dropped"]))
    return 0


def list_digests(conn, owner: str) -> int:
    for did, wid, at, n, cost in conn.execute("""SELECT id, watch_id, created_at, cardinality(change_ids), cost_usd
                                                 FROM digests WHERE owner = %s ORDER BY id""", (owner,)):
        print(f"digest {did}  watch {wid}  {at:%Y-%m-%d %H:%M}  {n} item(s)  ${cost:.6f}")
    return 0


def run_due(conn, force: bool = False) -> int:
    """Pipeline step: one digest for every active watch that is due.

    Due = a daily watch (or an instant one, whose owner still gets a daily summary) with no digest in the
    last 20 hours; a weekly watch with none in the last 6.5 days. --force builds them all now.
    Stops cleanly at the daily budget (exit 3): the digests already built are kept.
    """
    from .__main__ import Refused
    watches = conn.execute("""
        SELECT w.id, w.owner, w.name, w.timing,
               (SELECT max(d.created_at) FROM digests d WHERE d.watch_id = w.id)
        FROM watches w WHERE w.active ORDER BY w.id""").fetchall()
    now = dt.datetime.now(dt.timezone.utc)
    built = 0
    for wid, owner, wname, timing, last in watches:
        gap = dt.timedelta(days=6.5) if timing == "weekly" else dt.timedelta(hours=20)
        if not force and last and now - last < gap:
            print(f"  watch {wid} ({owner}, '{wname}'): not due, last digest {last:%Y-%m-%d %H:%M} UTC")
            continue
        try:
            d = build(conn, owner, wid, "weekly" if timing == "weekly" else "daily")
        except Refused as e:
            print(f"  STOPPED at watch {wid}: {e}")
            return e.code
        built += 1
        print(f"  watch {wid} ({owner}, '{wname}'): digest {d.get('id', '?')} built, {len(d.get('sentences') or [])} "
              f"sentence(s), {len(d.get('dropped') or [])} removed by the checks, ${d.get('cost_usd', 0):.6f}")
    print(f"{built} digest(s) built")
    return 0


def digest_message(wname: str, name: str, period: str, sentences: list[dict]) -> channels.Message:
    """A digest as a channel message: the headlines, each with its check mark and source links."""
    marks = {"supported": "✓", "partly": "◐", "not_supported": "⚠"}
    items = []
    for s in sentences:
        if s.get("section") not in (None, "headline"):
            continue
        v = (s.get("verification") or {}).get("verdict")
        links = [(c.get("label") or c.get("publisher") or "source", c["url"]) for c in s.get("citations", [])
                 if c.get("url")][:2]
        text = re.sub(r"\s*\[(?:claim|source|doc)\s*:\s*\d+\]", "", s["text"]).strip().lstrip("-•* ")   # links replace [claim:617]
        items.append(channels.Item(text, marks.get(v, "⚠" if v else ""), links))
    return channels.Message(kind="digest", title=f"{period.capitalize()} briefing: {wname}",
                            items=items or [channels.Item("Nothing new for this watch in this period.")],
                            facts=[("For", name)],
                            footer="✓ = checked against its source by a second model. Full page in the app.")
