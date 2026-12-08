"""The resolver agent: one thing, one bubble.

  python -m agent resolve run [--dry-run] [--no-llm]     find duplicates; merge the certain ones, queue the rest
  python -m agent resolve review list                     the open queue, with the LLM's suggestion
  python -m agent resolve review accept ID --as ana [--reason "..."]
  python -m agent resolve review reject ID --as ana [--reason "..."]
  python -m agent resolve undo MERGE_ID --as ana --reason "..."
  python -m agent resolve log                             every merge and undo, newest first

How it decides, for every pair of bubbles of compatible kinds:
  certain (merged by the agent, logged as 'resolver-agent'):
    normalised  same name after dropping case, accents, punctuation, "the" and legal forms (SA, NV, GmbH, ...)
    acronym     one name is the initials of the other ("NEMO" = "nominated electricity market operator")
    bracket     "inside information platforms (IIPs)" = "IIPs"
  uncertain (queued for a person with the approve permission):
    spelling    near-identical spelling (score 0.80-0.97), e.g. "REMIT Quarterly" / "REMIT Quarterlies"
    words       one name's words are all inside the other's ("BSP managing director" / "managing director of BSP")
  never proposed: two names that both carry reference numbers and share none ("Projet de décision 3129" /
    "Projet de décision 2687", "Directive 2024/1788" / "Directive (EU) 2024/1711"): different documents.
  The LLM (LLM_MODEL, gpt-5-nano) writes a suggestion next to each queued pair: same / different / unsure.
  It never merges anything. Nothing is deleted: merges and undos are rows in entity_merges.
"""
from __future__ import annotations

import contextlib
import difflib
import json
import os
import re
import sys
import uuid

from common.ontology import refs_conflict

from .graph import norm

LEGAL = {"sa", "nv", "bv", "bvba", "sprl", "srl", "gmbh", "ag", "se", "ltd", "plc", "inc", "llc", "spa", "oy", "ab",
         "as", "asa", "kg", "co", "company", "group"}
STOP = {"the", "of", "for", "and", "de", "du", "des", "la", "le", "les", "l", "d", "het", "van", "voor", "en", "der",
        "die", "a", "an", "on", "to", "in"}
AUTO_METHODS = ("normalised", "acronym", "bracket")
QUEUE_MIN = 0.80
COMPATIBLE = [{"organisation", "regulator", "tso", "project"}, {"regulation"}, {"product"}, {"place"}, {"commodity"},
              {"technology"}]
AGENT = "resolver-agent"


def key(name: str) -> str:
    """Normalised name without legal forms: 'Fluxys Belgium SA' -> 'fluxys belgium'."""
    # a kind written into the name by mistake ("REGULATOR_CREG") is not part of it
    name = re.sub(r"^(?:regulator|tso|organisation|organization|product|regulation)_", "", name.strip(), flags=re.I)
    toks = norm(name).split()
    while len(toks) > 1 and toks[-1] in LEGAL:
        toks.pop()
    return " ".join(t for t in toks if t not in ("the",))


def _singular(t: str) -> str:
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"                     # quarterlies -> quarterly
    return t[:-1] if t.endswith("s") and len(t) > 3 and not t.endswith("ss") else t


def initials(name: str) -> str:
    return "".join(t[0] for t in key(name).split() if t not in STOP and t not in LEGAL)


def _bracket(name: str) -> tuple[str, str] | None:
    m = re.match(r"(.+?)\s*\(([^)]+)\)\s*$", name)
    return (key(m.group(1)), key(m.group(2))) if m else None


def compare(a: str, b: str) -> tuple[float, str, str] | None:
    """(score, method, evidence) when a and b may be the same thing, else None."""
    ka, kb = key(a), key(b)
    if not ka or not kb:
        return None
    if refs_conflict(a, b):            # different reference numbers: different documents, however alike the words
        return None
    if ka == kb:
        return 1.0, "normalised", f"'{a}' and '{b}' are the same name after normalising ('{ka}')"
    for x, y, kx, ky in ((a, b, ka, kb), (b, a, kb, ka)):
        br = _bracket(x)
        if br and ky in br:
            return 0.98, "bracket", f"'{x}' writes '{y}' in brackets"
        short = re.sub(r"s$", "", ky.replace(" ", ""))          # IIPs -> iip, NEMOs -> nemo
        if 2 <= len(short) <= 6 and " " not in ky and len(kx.split()) >= 2:
            full = initials(re.sub(r"\([^)]*\)", "", x))
            if full == short or _singular(full) == short:
                return 0.97, "acronym", f"'{y}' is the initials of '{x}'"
    ta = {_singular(t) for t in ka.split() if t not in STOP}
    tb = {_singular(t) for t in kb.split() if t not in STOP}
    if ta == tb and ta:
        return 0.95, "words", f"same words in another order or form: {sorted(ta)}"
    ratio = difflib.SequenceMatcher(None, ka, kb).ratio()
    if ratio >= QUEUE_MIN:
        return round(ratio, 3), "spelling", f"spelling {ratio:.0%} alike: '{ka}' / '{kb}'"
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(small) >= 2 and small <= big:
        return 0.80, "words", f"all words of the shorter name are in the longer one: {sorted(small)}"
    return None


MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
VALUE = re.compile(
    r"^\s*(?:[€$£]|eur\b|usd\b)?\s*[\d.,]+\s*(?:%|[kmgt]?wh?|gw|mw|kw|eur|euro|million|billion|bn|m)?\s*$"   # 150,000 / 0.49 GW
    r"|^\s*[€$£]"                                                                                 # €150,000 ...
    r"|^\s*(?:" + MONTHS + r")\s+\d{4}\s*$"                                                       # July 2027
    r"|^\s*\d{1,4}\s+(?:countries|member states|days|years|months|hours|quarter-hours)\s*$"       # 8 countries
    r"|^\s*(?:19|20)\d{2}(?:/\d{2,4})?\s*$",                                                      # 2025, 2020/2021
    re.I)


def is_value(name: str) -> bool:
    """'€150,000', '0.49 GW', 'July 2027', '8 countries', '2025' are values, not things."""
    return bool(VALUE.search(name))


def flag_values(conn, dry_run: bool) -> list[str]:
    rows = conn.execute("""SELECT e.id, e.name FROM entities e
                           WHERE e.kind NOT IN ('document', 'event')
                             AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = e.id)""").fetchall()
    hits = [(i, n) for i, n in rows if is_value(n)]
    if not dry_run:
        for i, n in hits:
            conn.execute("""INSERT INTO entity_flags (entity_id, flag, actor, reason)
                            VALUES (%s, 'not_an_entity', %s, %s)""",
                         (i, AGENT, f"'{n}' is a value (amount, date or count), not a thing"))
    return [n for _, n in hits]


def _compatible(k1: str, k2: str) -> bool:
    return any(k1 in g and k2 in g for g in COMPATIBLE)


def _entities(conn) -> list[dict]:
    """Current bubbles (not merged away), with how many verified lines they have."""
    rows = conn.execute("""
        SELECT e.id, e.kind, e.name, e.created_by,
               (SELECT count(*) FROM graph_lines g WHERE e.id IN (g.subject_cid, g.object_cid)) AS lines
        FROM entities e
        WHERE e.kind NOT IN ('document', 'event') AND canonical_entity(e.id) = e.id
          AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = e.id)""").fetchall()
    # Only bubbles someone can see: seeded ones, or ones with at least one verified line. Names the extractor
    # proposed in lines that were then rejected ("8 countries") are not worth a reviewer's time.
    return [dict(zip(("id", "kind", "name", "created_by", "lines"), r)) for r in rows
            if r[3] == "seed" or r[4] > 0]


def _winner(x: dict, y: dict) -> tuple[dict, dict]:
    """(disappears, stays): known (seeded) bubbles stay, then the one with more lines, then the older one."""
    rank = lambda e: (e["created_by"] == "seed", e["lines"], -e["id"])
    return (x, y) if rank(x) < rank(y) else (y, x)


@contextlib.contextmanager
def _with_actor(conn, actor: str):
    """One transaction that tells the database who is acting (the role trigger reads app.actor)."""
    with conn.transaction():
        conn.execute("SELECT set_config('app.actor', %s, true)", (actor,))
        yield


def run(conn, dry_run: bool = False, use_llm: bool = True) -> int:
    values = flag_values(conn, dry_run)
    print(f"NOT A THING (values flagged, they leave the graph): {len(values)}")
    for n in values:
        print(f"  '{n}'")
    ents = _entities(conn)
    before = len(ents)
    merged, queued, seen_pairs = [], [], set()
    by_id = {e["id"]: e for e in ents}
    for i, x in enumerate(ents):
        for y in ents[i + 1:]:
            hit = compare(x["name"], y["name"])
            if not hit:
                continue
            score, method, evidence = hit
            if not _compatible(x["kind"], y["kind"]):
                # The extractor sometimes gives one thing two kinds ("REMIT Quarterly" as regulation and as
                # organisation). Only near-identical names cross kinds, and only through review.
                if score < 0.95:
                    continue
                method, evidence = "kind", f"{evidence}; but the kinds differ ({x['kind']} / {y['kind']})"
            gone, stays = _winner(x, y)
            if method in AUTO_METHODS:
                merged.append((gone, stays, score, method, evidence))
            else:
                queued.append((gone, stays, score, method, evidence))
            seen_pairs.add((gone["id"], stays["id"]))

    # A bubble disappears once; later certain matches for it are skipped (the chain handles the rest).
    done, auto = set(), []
    for gone, stays, score, method, evidence in sorted(merged, key=lambda m: -m[2]):
        if gone["id"] in done or stays["id"] in done:
            continue
        done.add(gone["id"])
        auto.append((gone, stays, score, method, evidence))

    print(f"bubbles before: {before} (documents and events not counted)")
    print(f"\nCERTAIN, merged by the agent: {len(auto)}")
    for gone, stays, score, method, evidence in auto:
        print(f"  '{gone['name']}' -> '{stays['name']}'   [{method} {score}] {evidence}")
    open_q = [q for q in queued if q[0]["id"] not in done and q[1]["id"] not in done]
    print(f"\nUNCERTAIN, for review: {len(open_q)}")

    if dry_run:
        for gone, stays, score, method, evidence in open_q:
            print(f"  '{gone['name']}' ? '{stays['name']}'   [{method} {score}] {evidence}")
        print("\n(dry run: nothing saved)")
        return 0

    for gone, stays, score, method, evidence in auto:
        with _with_actor(conn, AGENT):
            conn.execute("""INSERT INTO entity_merges (actor, action, from_id, into_id, method, score, reason)
                            VALUES (%s, 'merge', %s, %s, %s, %s, %s)""",
                         (AGENT, gone["id"], stays["id"], method, score, evidence))
        _alias_all(conn, gone["id"], stays["id"])

    new_props = []
    for gone, stays, score, method, evidence in open_q:
        a, b = sorted((gone["id"], stays["id"]))
        row = conn.execute("""INSERT INTO resolver_proposals (entity_a, entity_b, score, method, evidence, pair_key)
                              VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (pair_key) DO NOTHING RETURNING id""",
                           (gone["id"], stays["id"], score, method, evidence, f"{a}:{b}")).fetchone()
        if row:
            new_props.append((row[0], gone, stays, evidence))
    if use_llm and new_props:
        _suggest(conn, new_props)
    after = len(_entities(conn))
    print(f"  {len(new_props)} new in the queue (pairs already proposed before are not asked again)")
    print(f"\nbubbles after: {after}  (merged {before - after})")
    return review_list(conn)


def _alias_all(conn, gone: int, stays: int):
    """Every name of the merged bubble becomes a name of the bubble it went into, so new text resolves straight."""
    conn.execute("""INSERT INTO entity_aliases (alias_norm, alias, entity_id, origin)
                    SELECT alias_norm, alias, %s, 'rule' FROM entity_aliases WHERE entity_id = %s
                    ON CONFLICT DO NOTHING""", (stays, gone))


SUGGEST = """You help a person decide whether two names from energy-market documents are the SAME real-world thing.
For each pair answer "same", "different" or "unsure", with a reason of at most 15 words.
Same = the same organisation, regulation, product or document series (singular/plural, abbreviation, word order).
Different = related but distinct things (a report vs its series, a company vs its subsidiary, two editions).
Return JSON only: {"answers":[{"n":1,"suggestion":"same|different|unsure","reason":"..."}]}"""


def _suggest(conn, props: list) -> None:
    import litellm

    from . import llm
    from .__main__ import log, spent_today
    if spent_today(conn) >= llm.DAILY_BUDGET:
        print("  (no LLM suggestions: daily budget reached)")
        return
    lines = "\n".join(f"{n}. '{g['name']}' ({g['kind']}) vs '{s['name']}' ({s['kind']}); code: {ev}"
                      for n, (_, g, s, ev) in enumerate(props, 1))
    resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=2000, reasoning_effort="minimal",
                              response_format={"type": "json_object"},
                              messages=[{"role": "system", "content": SUGGEST}, {"role": "user", "content": lines}])
    u = resp.usage
    usage = llm.Usage(int(u.prompt_tokens or 0), int(u.completion_tokens or 0))
    log(conn, uuid.uuid4(), 1, f"resolver suggestions for {len(props)} pairs", usage)
    try:
        answers = {int(a["n"]): a for a in json.loads(resp.choices[0].message.content or "{}").get("answers", [])}
    except (json.JSONDecodeError, KeyError, ValueError):
        answers = {}
    # Proposals are append-only, so the suggestion is its own row (resolver_suggestions), one per proposal.
    for n, (pid, _, _, _) in enumerate(props, 1):
        a = answers.get(n)
        if a and a.get("suggestion") in ("same", "different", "unsure"):
            conn.execute("""INSERT INTO resolver_suggestions (proposal_id, suggestion, reason, model)
                            VALUES (%s, %s, %s, %s) ON CONFLICT (proposal_id) DO NOTHING""",
                         (pid, a["suggestion"], str(a.get("reason", ""))[:200], llm.MODEL))
    print(f"  LLM suggestions: {len(answers)} pairs, ${usage.cost:.6f}")


def review_list(conn) -> int:
    rows = conn.execute("""
        SELECT q.id, ea.name, ea.kind, eb.name, eb.kind, q.score, q.method, q.evidence, s.suggestion, s.reason
        FROM resolver_queue q JOIN entities ea ON ea.id = q.entity_a JOIN entities eb ON eb.id = q.entity_b
        LEFT JOIN resolver_suggestions s ON s.proposal_id = q.id ORDER BY q.score DESC, q.id""").fetchall()
    print(f"\nREVIEW QUEUE: {len(rows)} open")
    for pid, a, ka, b, kb, score, method, evidence, sug, why in rows:
        print(f"  #{pid}  '{a}' ({ka})  ->  '{b}' ({kb})   score {score} [{method}]")
        print(f"        code: {evidence}")
        if sug:
            print(f"        LLM suggests: {sug.upper()} ({why})")
    if rows:
        print("\n  decide: python -m agent resolve review accept ID --as ana --reason \"...\"   (or reject)")
    return 0


def decide(conn, pid: int, decision: str, actor: str, reason: str) -> int:
    p = conn.execute("""SELECT entity_a, entity_b, score FROM resolver_queue WHERE id = %s""", (pid,)).fetchone()
    if not p:
        print(f"#{pid} is not in the open queue (decided already, or its bubbles were merged another way).")
        return 1
    a, b, score = p
    try:
        with _with_actor(conn, actor):
            conn.execute("""INSERT INTO resolver_decisions (proposal_id, actor, decision, reason)
                            VALUES (%s, %s, %s, %s)""", (pid, actor, decision, reason))
            if decision == "accept":
                conn.execute("""INSERT INTO entity_merges (actor, action, from_id, into_id, method, score, reason,
                                                           proposal_id)
                                VALUES (%s, 'merge', %s, %s, 'review', %s, %s, %s)""",
                             (actor, a, b, score, reason, pid))
        if decision == "accept":
            _alias_all(conn, a, b)
    except Exception as e:      # role check in the database: only approvers decide
        print(f"REFUSED: {getattr(getattr(e, 'diag', None), 'message_primary', None) or e}")
        return 1
    names = dict(conn.execute("SELECT id, name FROM entities WHERE id = ANY(%s)", ([a, b],)).fetchall())
    print(f"#{pid} {decision}ed by {actor}: '{names[a]}' " + ("is now part of" if decision == "accept" else "stays apart from")
          + f" '{names[b]}'.")
    return 0


def undo(conn, mid: int, actor: str, reason: str) -> int:
    m = conn.execute("SELECT from_id, into_id FROM active_merges WHERE id = %s", (mid,)).fetchone()
    if not m:
        print(f"Merge {mid} is not in force (unknown, or undone already).")
        return 1
    try:
        with _with_actor(conn, actor):
            conn.execute("""INSERT INTO entity_merges (actor, action, from_id, into_id, method, reason, undoes)
                            VALUES (%s, 'undo', %s, %s, 'undo', %s, %s)""", (actor, m[0], m[1], reason, mid))
    except Exception as e:
        print(f"REFUSED: {getattr(getattr(e, 'diag', None), 'message_primary', None) or e}")
        return 1
    print(f"Merge {mid} undone by {actor}. Both bubbles are separate again; the history keeps both rows.")
    return 0


def merge_log(conn) -> int:
    for mid, at, actor, action, a, b, method, score, reason, undoes in conn.execute("""
            SELECT m.id, m.at, m.actor, m.action, ea.name, eb.name, m.method, m.score, m.reason, m.undoes
            FROM entity_merges m JOIN entities ea ON ea.id = m.from_id JOIN entities eb ON eb.id = m.into_id
            ORDER BY m.id DESC LIMIT 60"""):
        what = f"undo of merge {undoes}" if action == "undo" else f"{method} {score or ''}"
        print(f"  {mid:4} {at:%Y-%m-%d %H:%M} {actor:15} '{a}' -> '{b}'  [{what}] {reason[:90]}")
    return 0


def main(argv: list[str]) -> int:
    import psycopg

    def opt(name, default=None):
        return argv[argv.index(name) + 1] if name in argv else default

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if argv[:1] == ["run"]:
            return run(conn, "--dry-run" in argv, "--no-llm" not in argv)
        if argv[:2] == ["review", "list"]:
            return review_list(conn)
        if argv[:2] in (["review", "accept"], ["review", "reject"]) and len(argv) > 2 and opt("--as"):
            return decide(conn, int(argv[2]), argv[1], opt("--as").lower(),
                          opt("--reason", f"{argv[1]}ed in review"))
        if argv[:1] == ["undo"] and len(argv) > 1 and opt("--as") and opt("--reason"):
            return undo(conn, int(argv[1]), opt("--as").lower(), opt("--reason"))
        if argv[:1] == ["log"]:
            return merge_log(conn)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
