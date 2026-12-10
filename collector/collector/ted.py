"""The Infrastructure & procurement agent: EU public procurement notices from TED (Tenders Electronic Daily).
Plain code, no model, $0.

Source: the TED Search API v3 (POST https://api.ted.europa.eu/v3/notices/search, anonymous, read-only; checked
on 6 Dec 2026 against https://docs.ted.europa.eu/api/latest/search.html and the API's OpenAPI file).
A registry source of type 'custom' with config {"adapter": "ted_search", ...}:
  lists      [{"key": "elia_group", "query": "... publication-date >= {since} ...", "buyer_pattern": REGEX}, ...]
             `{since}` becomes today minus days_back (YYYYMMDD). buyer_pattern (optional) keeps only notices with
             a matching buyer name: TED's `~` operator is fuzzy ("Elia" also finds "Sant'Elia"), code decides.
  fields     the TED fields to ask for; days_back; limit (per list, max 250)

Each kept notice becomes:
  1. a document (sources + chunks with embeddings): a short plain text of the notice, so Ask can find and cite it
  2. a procurement_notices row with the structured fields: buyer, title, CPV, value (only as stated), deadline,
     award (winner, date), URL, dates
A notice already stored (same publication number) is skipped. TED publishes changes as new notices.

  python -m collector ted dry-run <registry id> [--file PATH.json]   show what WOULD be stored (no writes)
  python -m collector ted scope                                       grid / not grid for each stored notice
Scope (migration 35): only grid notices reach cards and alerts; the rest stay stored, marked out of scope.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys

URL = "https://api.ted.europa.eu/v3/notices/search"
LANGS = ("eng", "nld", "fra", "deu")
TYPE_WORDS = {"cn-standard": "call for tenders", "cn-social": "call for tenders", "cn-desg": "design contest",
              "can-standard": "contract award", "can-social": "contract award", "can-modif": "contract change",
              "can-desg": "design contest result", "pin-only": "prior information", "pin-buyer": "prior information",
              "pin-rtl": "prior information", "pin-cfc-standard": "prior information / call",
              "qu-sy": "qualification system", "corr": "correction", "veat": "voluntary transparency notice"}


def _text(v) -> str | None:
    """A TED multilingual value ({"eng": [...]} or {"eng": "..."}) -> one string, English first."""
    if v is None:
        return None
    if isinstance(v, dict):
        for lang in LANGS + tuple(v):
            if lang in v and v[lang]:
                x = v[lang]
                return html.unescape(x[0] if isinstance(x, list) else x)
        return None
    if isinstance(v, list):
        return html.unescape(str(v[0])) if v else None
    return html.unescape(str(v))


def _names(v) -> list[str]:
    if isinstance(v, dict):
        langs = [lang for lang in LANGS if lang in v] or list(v)
        vals = v[langs[0]] if langs else []
    else:
        vals = v or []
    out = []
    for x in (vals if isinstance(vals, list) else [vals]):
        x = html.unescape(str(x)).split(":")[0].strip()       # "Elia Asset S.A.: contracting entity for lot 6"
        if x and x not in out:
            out.append(x)
    return out


def _date(v) -> dt.date | None:
    """'2027-01-07Z' / '2026-12-09+01:00' / a list of them -> the earliest date."""
    vals = v if isinstance(v, list) else [v] if v else []
    days = []
    for x in vals:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(x))
        if m:
            days.append(dt.date(*map(int, m.groups())))
    return min(days) if days else None


def _value(v) -> float | None:
    """Only a value the notice states. TED uses 0 and 1 as placeholders: those are 'not stated'."""
    vals = v if isinstance(v, list) else [v] if v is not None else []
    nums = []
    for x in vals:
        try:
            nums.append(float(x))
        except (TypeError, ValueError):
            pass
    nums = [n for n in nums if n > 1]
    return max(nums) if nums else None


def parse(n: dict, list_key: str) -> dict:
    """One API notice -> the structured fields we store. Pure."""
    pid = n["publication-number"]
    buyers = _names(n.get("buyer-name"))
    winners = _names(n.get("winner-name"))
    cpv = sorted(set(n.get("classification-cpv") or []))
    countries = sorted(set(n.get("buyer-country") or []))
    title = _text(n.get("notice-title")) or "(no title)"
    value = _value(n.get("total-value"))
    cur = _text(n.get("total-value-cur"))
    if value is None:
        value, cur = _value(n.get("estimated-value-glo")), _text(n.get("estimated-value-cur-glo"))
    if value is None:
        value, cur = _value(n.get("estimated-value-lot")), _text(n.get("estimated-value-cur-lot"))
    return {"notice_id": pid, "notice_type": n.get("notice-type"), "buyer": "; ".join(buyers) or "(unknown)",
            "buyers": buyers, "country": ", ".join(countries), "title": title, "cpv_codes": cpv,
            "value": value, "currency": cur if value is not None else None,
            "deadline": _date(n.get("deadline-receipt-tender-date-lot")),
            "award_date": _date(n.get("contract-conclusion-date")), "winner": "; ".join(winners) or None,
            "published": _date(n.get("publication-date")), "matched": [list_key],
            "url": f"https://ted.europa.eu/en/notice/{pid}/html"}


def document_text(p: dict) -> str:
    """The plain text stored as the notice's document (what Ask searches and cites)."""
    kind = TYPE_WORDS.get(p["notice_type"] or "", p["notice_type"] or "notice")
    lines = [f"TED notice {p['notice_id']} ({kind}), published {p['published']}.",
             f"Buyer: {p['buyer']} ({p['country'] or 'country not stated'}).", f"Title: {p['title']}.",
             f"CPV codes: {', '.join(p['cpv_codes']) or 'not stated'}."]
    lines.append(f"Value as stated: {p['value']:,.0f} {p['currency'] or ''}." if p["value"] is not None
                 else "No value stated.")
    if p["deadline"]:
        lines.append(f"Deadline for tenders: {p['deadline']}.")
    if p["winner"]:
        lines.append(f"Awarded to: {p['winner']}" + (f" on {p['award_date']}." if p["award_date"] else "."))
    return "\n".join(lines)


def search(src: dict, today: dt.date | None = None) -> list[dict]:
    """Run every list of the config. Returns the parsed notices to keep (one per publication number)."""
    from . import web
    cfg = src["config"]
    since = ((today or dt.date.today()) - dt.timedelta(days=int(cfg.get("days_back", 90)))).strftime("%Y%m%d")
    out: dict[str, dict] = {}
    for lst in cfg["lists"]:
        body = {"query": lst["query"].replace("{since}", since), "fields": cfg["fields"],
                "limit": min(int(cfg.get("limit", 100)), 250), "page": 1, "scope": "ALL"}
        data = web.post_json(URL, body, allowed_domains=src["allowed_domains"],
                             min_interval=src["min_interval_s"]).json()
        out.update(keep(data.get("notices", []), lst, out))
    return list(out.values())[: src["max_items"]]


def keep(notices: list[dict], lst: dict, already: dict | None = None) -> dict[str, dict]:
    pat = re.compile(lst["buyer_pattern"], re.I) if lst.get("buyer_pattern") else None
    got: dict[str, dict] = {}
    for n in notices:
        p = parse(n, lst["key"])
        if pat and not any(pat.search(b) for b in p["buyers"]):
            continue
        prev = (already or {}).get(p["notice_id"]) or got.get(p["notice_id"])
        if prev:
            prev["matched"] = sorted(set(prev["matched"]) | {lst["key"]})
            continue
        p["raw"] = n
        got[p["notice_id"]] = p
    return got


def save(conn, src: dict, p: dict) -> str:
    """One notice -> a document (sources + chunks) and a procurement_notices row, in one transaction."""
    from psycopg.types.json import Jsonb

    from common import embeddings

    from . import chunking, docs, store
    if conn.execute("SELECT 1 FROM procurement_notices WHERE notice_id = %s", (p["notice_id"],)).fetchone():
        conn.rollback()
        return "unchanged"
    text = document_text(p)
    published = dt.datetime.combine(p["published"], dt.time(), dt.timezone.utc) if p["published"] else None
    doc = docs.Doc(url=p["url"], title=f"TED {p['notice_id']}: {p['title']}"[:300], text=text,
                   published_at=published, publisher="TED", kind="procurement_notice")
    pieces = chunking.chunk(f"{doc.title}\n{text}")
    vectors = [embeddings.to_pgvector(v) for v in embeddings.embed_passages(pieces)]
    res = store.save_document(conn, doc, store.sha256(text), pieces, vectors, registry_id=src["id"])
    with conn.transaction():
        conn.execute("""INSERT INTO procurement_notices (notice_id, notice_type, buyer, buyer_group, country, title,
                            cpv_codes, value_eur, currency, deadline, award_date, winner, matched, url, published_at,
                            source_id, raw)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (p["notice_id"], p["notice_type"], p["buyer"],
                      "Elia group" if "elia_group" in p["matched"] else None, p["country"], p["title"],
                      p["cpv_codes"], p["value"], p["currency"], p["deadline"], p["award_date"], p["winner"],
                      p["matched"], p["url"], published, res["source_id"], Jsonb(p["raw"])))
    return "new"


def collect(conn, src: dict) -> tuple[int, int]:
    """The 'ted_search' adapter for collect.py (runs only for APPROVED sources)."""
    new = unchanged = 0
    for p in search(src):
        r = save(conn, src, p)
        if r == "new":
            new += 1
            print(f"    +  {p['published']}  {p['notice_id']}  {p['buyer'][:30]}: {p['title'][:60]}")
        else:
            unchanged += 1
    score(conn, verbose=True)
    return new, unchanged


# ---------------------------------------------------------------- scope: is the notice about the grid?
SCOPE_RULE = "grid-v2"
# Grid operators (TSOs, DSOs, grid companies and municipal utilities that run a grid). Any notice of theirs is kept.
GRID_BUYER = re.compile(
    r"\b(Elia|50Hertz|Amprion|TenneT|TransnetBW|Energinet|Fluvius|ORES|Sibelga|RESA|AIEG|AIESH|Infrabel|"
    r"DB Energie|Stromnetz|Westnetz|Bayernwerk|E\.DIS|Avacon|Mitnetz|Distributienet|e-netz|enercity|EnBW|EAM|WSW|"
    r"Stadtwerke|Städtische werke|Versorgungsbetriebe|Energie und Wasser|infra fürth|"
    r"[\w-]*Netze?( GmbH| AG|service)?)\b", re.I)
NOT_GRID_OPERATOR = re.compile(r"\bDB (Netz|InfraGO)\b", re.I)       # rail track, not power
# Main CPV (the first code of the notice) that is grid equipment or grid works.
GRID_CPV = ("3117",       # transformers (incl. 31171 liquid dielectric, 31174 power supply transformers)
            "3121",       # switchgear, switching and protecting apparatus (31210-31219, incl. 31218 busbars)
            "3132",       # power distribution cables, HV / MV / LV cable (31320, 31321...)
            "31682300",   # medium-voltage equipment
            "45231400",   # construction work for electricity power lines
            "45232200",   # ancillary works for electricity power lines
            "45232210",   # overhead line construction
            "4523222",    # substation construction (45232220) and transformer substation (45232221)
            "44212222", "44212224",   # transmission pylons, poles for overhead lines
            "45315400", "45315700", "45317200")   # HV installation, switching station, transformer installation
# Buyers that are not grid operators: a grid CPV from them is in-house electrics (schools, hospitals, labs ...).
NOT_GRID_BUYER = re.compile(
    r"(Klinik|Krankenhaus|Hochschul|Universit|Schul|Fraunhofer|Helmholtz|Forschung|Stiftung|Bauamt|Liegenschaft|"
    r"Entwässerung|Abwasser|Kläranlage|Gemeinde|Stadtverwaltung|Schloss|Wasserstraßen|Bundesamt|Endlagerung|"
    r"Brainergy|Internationale Zusammenarbeit|Joint Research|SCK CEN|Feuerwehr|Vermögen und Bau|Wissenschaftsstadt|"
    r"Universitätsstadt|Bau Gesellschaft|Gebäudemanagement)", re.I)


def main_cpv(p: dict) -> str | None:
    """TED lists the main CPV first; our sorted cpv_codes do not keep that order, the raw field does."""
    raw = (p.get("raw") or {}).get("classification-cpv") or p.get("cpv_codes") or []
    return str(raw[0]) if raw else None


def scope(p: dict) -> tuple[bool, str]:
    """(in scope, reason). Pure and deterministic. Keep: a grid operator's notice, or a grid-equipment main CPV
    from a buyer that is not a school / hospital / lab / municipality etc."""
    buyers = p.get("buyers") or [b.strip() for b in (p.get("buyer") or "").split(";")]
    op = next((b for b in buyers if GRID_BUYER.search(b) and not NOT_GRID_OPERATOR.search(b)), None)
    if op:
        return True, f"grid operator buyer: {op[:60]}"
    cpv = main_cpv(p) or ""
    grid = cpv.startswith(GRID_CPV) and not cpv.startswith("31321700")      # signalling cable is rail, not grid
    other = next((b for b in buyers if NOT_GRID_BUYER.search(b) or NOT_GRID_OPERATOR.search(b)), None)
    if grid and not other:
        return True, f"main CPV {cpv} is grid equipment / grid works"
    if grid:
        return False, f"main CPV {cpv} is grid-type, but the buyer ({other[:50]}) is not a grid operator: in-house electrics"
    return False, f"not a grid operator, and main CPV {cpv or '(none)'} is not grid equipment"


def score(conn, verbose: bool = False) -> dict:
    """Write a scope decision (rule SCOPE_RULE) for every stored notice that has none yet. Append-only."""
    out = {"in": 0, "out": 0, "dropped": []}
    # The SELECT must be inside the transaction block: on a non-autocommit connection a bare SELECT opens an
    # implicit transaction that nobody commits, the block below becomes a mere savepoint, and every later write of
    # the collect run (other sources' runs and documents) sits uncommitted until one error rolls it all back.
    with conn.transaction():
        rows = conn.execute("""SELECT p.notice_id, p.buyer, p.cpv_codes, p.raw FROM procurement_notices p
                               WHERE NOT EXISTS (SELECT 1 FROM procurement_scope s
                                                 WHERE s.notice_id = p.notice_id AND s.rule = %s)""",
                            (SCOPE_RULE,)).fetchall()
        for nid, buyer, cpv, raw in rows:
            ok, why = scope({"buyer": buyer, "cpv_codes": cpv, "raw": raw})
            conn.execute("INSERT INTO procurement_scope (notice_id, rule, in_scope, reason) VALUES (%s,%s,%s,%s) "
                         "ON CONFLICT DO NOTHING", (nid, SCOPE_RULE, ok, why))
            out["in" if ok else "out"] += 1
            if not ok:
                out["dropped"].append((nid, buyer, why))
    if verbose:
        print(f"  scope {SCOPE_RULE}: {out['in']} in scope, {out['out']} out of scope (kept stored, not shown)")
        for nid, buyer, why in out["dropped"][:12]:
            print(f"    out  {nid:12} {buyer[:40]:40} {why}")
    return out


def dry_run(conn, sid: int, path: str | None = None, show: int = 12) -> list[dict]:
    from psycopg.rows import dict_row
    with conn.cursor(row_factory=dict_row) as cur:
        src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (sid,)).fetchone()
    if not src or src["config"].get("adapter") != "ted_search":
        raise SystemExit(f"source {sid} is not a ted_search source")
    if path:     # a saved API answer: {"<list key>": {"notices": [...]}, ...}
        saved, got = json.load(open(path, encoding="utf-8")), {}
        for lst in src["config"]["lists"]:
            got.update(keep(saved.get(lst["key"], {}).get("notices", []), lst, got))
        notices = list(got.values())
    else:
        notices = search(src)
    today = dt.date.today()
    print(f"[{sid}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)")
    print(f"  {len(notices)} notices would be stored as documents + procurement_notices rows")
    by = {}
    for p in notices:
        for m in p["matched"]:
            by[m] = by.get(m, 0) + 1
    print(f"  by list: {by}")
    sc = [(p, *scope(p)) for p in notices]
    print(f"  scope {SCOPE_RULE}: {sum(1 for x in sc if x[1])} in scope, {sum(1 for x in sc if not x[1])} out of scope")
    open_ = sorted((p for p in notices if p["deadline"] and p["deadline"] >= today), key=lambda p: p["deadline"])
    print(f"  open tenders with a deadline: {len(open_)}")
    for p in open_[:5]:
        print(f"    deadline {p['deadline']}  {p['notice_id']}  {p['buyer'][:35]}: {p['title'][:70]}")
    print("  latest notices:")
    for p in sorted(notices, key=lambda p: p["published"] or dt.date.min, reverse=True)[:show]:
        val = f"{p['value']:,.0f} {p['currency']}" if p["value"] is not None else "no value stated"
        print(f"    {p['published']}  {p['notice_id']:12} {TYPE_WORDS.get(p['notice_type'], p['notice_type'])[:17]:17} "
              f"{p['buyer'][:28]:28} {val:>20}  {p['title'][:60]}" + (f"  -> {p['winner'][:40]}" if p["winner"] else ""))
    return notices


def add_parser(sub) -> None:
    d = sub.add_parser("ted", help="TED procurement notices: dry-run a source, or decide grid scope")
    d.add_argument("tcmd", choices=["dry-run", "scope"], help="scope: decide grid / not grid for stored notices")
    d.add_argument("source", type=int, nargs="?")
    d.add_argument("--file", help="a saved API answer (nothing is fetched)")
    d.add_argument("--show", type=int, default=12)
    d.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.tcmd == "scope":
            score(conn, verbose=True)
            return 0
        dry_run(conn, a.source, a.file, a.show)
    return 0
