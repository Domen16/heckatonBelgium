"""The Technology agent: which documents are about which technology, and the verified "signals" in them.

  python -m agent technology classify                 technology topics for every current document (rules, $0)
  python -m agent technology signals [--limit N]      read each technology document once for signals (LLM)
  python -m agent technology run [--no-llm]           classify + signals (the daily step)
  python -m agent technology list [storage] [--region BE] [--kind milestone]
  python -m agent technology overview                 per technology: documents, signals, latest signal

Technologies are topics under the parent 'technology' (migration 37): storage, hydrogen, offshore_hvdc, solar,
electrification, grid_tech, nuclear. The Topics agent's rules place documents ($0): the title names the technology,
or the text names it at least 3 times. Unlike the Topics agent (regulators only) this reads every approved document
source, news feeds included, except TED notices (the Procurement agent owns those).

A signal is one of:
  milestone   a project announced, approved, started, commissioned, connected, delayed or cancelled
  capacity    an installed or planned amount (MW, GW, MWh, units)
  cost        a price or cost as stated
  policy      a target, subsidy, tender or rule for the technology
  innovation  a pilot, a first-of-its-kind, a new technology demonstrated
Code checks, before any model judges the meaning:
  1. the quote is in the document text (and the part it is in, for the [doc:ID] citation)
  2. the value and every number in the title are written in the quote (format-agnostic: 1.038,5 = 1,038.5)
  3. the date is written in the quote (day, month + year, or year); dates are never computed
  4. the technology is named in the quote or the document title
A value, date or project name that is not written as such is dropped (the signal stays without it); a number in
the signal's own title that is not in the quote refuses the signal.
  5. the quote or title touches the power system (GRID_TERMS: MW, grid, capacity, tender, storage ...): a car
     model, an app feature or sales figures are not a TSO's signal
Then the verifier (gpt-5-mini) checks the meaning. Regions come from code (country words in quote and title).
A document already read is never paid for twice.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import uuid
from decimal import Decimal

import litellm

from . import citations, llm, topics, verify

PARENT = "technology"
EXCLUDE_PUBLISHERS = ("TED",)
KINDS = ("milestone", "capacity", "cost", "policy", "innovation")
STAGES = ("announced", "planned", "approved", "under_construction", "operational", "delayed", "cancelled")
SAFETY_USD = Decimal("0.02")
DOC_CHARS = 6000
VERSION = "v9"           # a new version reads every technology document again (v2: project names, tech fit)
LABEL = "technology signals " + VERSION + " doc {}"
VERSION_NO = int(VERSION[1:])

# Country words -> region code. Matched as whole words in the quote and the document title.
REGIONS = {
    "BE": r"belgi\w*|belgique|belge|belgië|belgien|flanders|flemish|vlaanderen|wallonia|wallonie|brussels|bruxelles|"
          r"elia|doel|tihange|princess elisabeth|prinses elisabeth",
    "NL": r"netherlands|dutch|nederland\w*|niederland\w*|pays-bas|néerlandais",
    "FR": r"france|french|frankreich|français\w*|française",
    "DE": r"germany|german|deutschland|deutsch\w*|allemagne|allemand\w*|50hertz|amprion|tennet germany",
    "LU": r"luxembourg\w*|luxemburg\w*",
    "GB": r"UK|united kingdom|britain|british|england|scotland|großbritannien|royaume-uni|ofgem|neso",
    "EU": r"european union|european commission|\beu\b|europe\b|european|acer|entso-e",
}
_REGION_PATS = {k: re.compile(rf"(?<![\w-])(?:{v})(?![\w-])", re.I) for k, v in REGIONS.items()}
NEIGHBOURS = {"NL", "FR", "DE", "LU", "GB", "EU"}

UNITS = {"mw": ("mw", "megawatt"), "gw": ("gw", "gigawatt"), "kw": ("kw", "kilowatt"), "mwh": ("mwh",),
         "gwh": ("gwh",), "kwh": ("kwh",), "twh": ("twh",), "%": ("%", "percent", "per cent", "prozent", "pour cent"),
         "eur": ("€", "eur", "euro"), "eur million": ("€", "eur", "euro"), "eur billion": ("€", "eur", "euro"),
         "eur/mwh": ("€", "eur", "euro"), "eur/kw": ("€", "eur", "euro"), "eur/kwh": ("€", "eur", "euro"),
         "usd": ("$", "usd", "dollar"), "gbp": ("£", "gbp", "pound"), "gbp million": ("£", "gbp", "pound"), "km": ("km", "kilomet"), "units": ()}

# A signal matters to a TSO only if it touches the power system. Checked by code on the quote and the signal's title
# (EN/FR/DE/NL); a car model, an app feature or a company's sales figures do not pass.
GRID_TERMS = re.compile(
    r"(?<![\w-])(?:[MGT]Wh?p?|MWc|kV|grids?|power grid|electricity grid|network operators?|transmission|distribution "
    r"grid|grid connection|connected to the grid|interconnect\w*|capacity|capacities|tenders?|auctions?|subsid\w*|"
    r"targets?|TSOs?|DSOs?|Elia|50Hertz|TenneT|RTE|Amprion|regulat\w*|flexibilit\w*|balancing|curtail\w*|"
    r"charging (?:points?|stations?|parks?|corridors?|hubs?|infrastructure)|(?:energy|battery|electricity) storage|"
    r"storage (?:systems?|projects?|capacity|auctions?)|pumped[- ]storage|batter(?:y|ies) (?:parks?|systems?)|BESS|electroly[sz]\w*|heat pumps?|offshore|HVDC|reactors?|"
    r"Netz\w*|Stromnetz\w*|Netzanschluss\w*|Speicher\w*|Ausschreibung\w*|Kapazität\w*|"
    r"réseaux?|raccordement\w*|stockage d'énergie|stockage par batteries?|appels? d'offres|capacité\w*|"
    r"stroomnet\w*|netbeheerder\w*|aansluiting\w*|opslag)(?![\w-])", re.I)


# Posts that are not news about the technology: skipped before any model call ($0).
SKIP_TITLES = re.compile(r"recruit\w*|we are hiring|job offer|vacanc\w*|webinar|podcast|stellenangebot|"
                         r"offre d'emploi|vacature", re.I)


def grid_relevant(*texts: str) -> bool:
    return any(GRID_TERMS.search(t or "") for t in texts)


PROMPT = """You read ONE article or document published by {publisher} on {published}, about energy technology.
List the concrete SIGNALS it states that matter to a transmission system operator (TSO) such as Elia: things that
change what is connected to the power grid, how much, where, when, at what cost, or the rules for it.
- milestone: a project announced, approved, started, commissioned, connected to the grid, delayed or cancelled
- capacity: an installed or planned amount (MW, GW, MWh, number of units)
- cost: a price or cost
- policy: a target, subsidy, tender or rule for the technology
- innovation: a pilot, a first-of-its-kind, a new technology demonstrated
Return JSON only: {{"signals":[{{"kind":"milestone|capacity|cost|policy|innovation","tech":"one key from the list below",
"project":"the project or plant name as written, or null","title":"one plain line, max 15 words, name the organisation",
"value":number or null,"unit":"MW|GW|kW|MWh|GWh|kWh|TWh|%|EUR|EUR million|EUR billion|EUR/MWh|EUR/kW|EUR/kWh|USD|GBP|GBP million|km|units|null"
(the currency as written: £ is GBP, never EUR),
"date":"YYYY-MM-DD or YYYY-MM or YYYY if a date is written in the quote, else null",
"quote":"10-45 words copied EXACTLY from the text (same language), holding the value and the date"}}]}}
Rules: at most 4 signals, the most important for a TSO first; prefer signals with a number (MW, GW, MWh, a cost,
a share) and a date; only what the text states (never compute, convert or
guess a value or a date); the value is one number exactly as in the quote; never name people.
NOT signals: company finances or sales figures, car models, app or software features, events and webinars, job
offers, opinions and market commentary. An article with none of the above: {{"signals":[]}}.
The title says what THIS signal is in plain words (not the article headline).
TECHNOLOGY KEYS:
{keys}"""


# ---------------------------------------------------------------- classify ($0)

def tech_keys(conn) -> list[str]:
    return [k for (k,) in conn.execute("SELECT key FROM topics WHERE parent = %s ORDER BY key", (PARENT,))]


def _docs(conn):
    """Current approved documents (all publishers but TED) with their full text."""
    rows = conn.execute("""
        SELECT s.id, s.publisher, s.title, s.url, s.published_at,
               array_agg(c.text ORDER BY c.chunk_index) AS text   -- joined by citations.join_chunks (overlap removed)
        FROM approved_sources s JOIN approved_chunks c ON c.source_id = s.id
        WHERE NOT (s.publisher = ANY(%s))
        GROUP BY s.id, s.publisher, s.title, s.url, s.published_at
        ORDER BY s.published_at DESC NULLS LAST""", (list(EXCLUDE_PUBLISHERS),)).fetchall()
    return [(*r[:-1], citations.join_chunks(r[-1])) for r in rows]


SHINGLE = 8              # words per shingle
TEMPLATE_SHARE = 0.6     # a shingle in at least 60% of one publisher's documents is the site's template
TEMPLATE_MIN_DOCS = 4


def strip_templates(docs) -> dict[int, str]:
    """{source_id: text without the publisher's site template}. News pages carry the same menus and link lists on
    every article (pv magazine lists 'heat pumps' and 'hydrogen' in its menu): any run of 8 words found in at least
    60% of a publisher's documents is template, not article, and is cut out before rules count words or a model
    reads the text. Publishers with fewer than 4 documents are kept as they are."""
    by_pub: dict[str, list] = {}
    for d in docs:
        by_pub.setdefault(d[1], []).append(d)
    out: dict[int, str] = {}
    for pub, ds in by_pub.items():
        toks = {d[0]: (d[5] or "").split() for d in ds}
        if len(ds) < TEMPLATE_MIN_DOCS:
            out.update({sid: " ".join(t) for sid, t in toks.items()})
            continue
        low = {sid: [w.lower() for w in t] for sid, t in toks.items()}
        df: dict[tuple, int] = {}
        for sid, t in low.items():
            for sh in {tuple(t[i:i + SHINGLE]) for i in range(max(0, len(t) - SHINGLE + 1))}:
                df[sh] = df.get(sh, 0) + 1
        need = max(2, TEMPLATE_SHARE * len(ds))
        for sid, t in low.items():
            cut = [False] * len(t)
            for i in range(max(0, len(t) - SHINGLE + 1)):
                if df.get(tuple(t[i:i + SHINGLE]), 0) >= need:
                    cut[i:i + SHINGLE] = [True] * SHINGLE
            words, gap = [], False
            for w, c in zip(toks[sid], cut):
                if c:
                    gap = True
                    continue
                if gap and words:
                    words.append("…")
                words.append(w)
                gap = False
            out[sid] = " ".join(words)
    return out


def classify(conn) -> int:
    """Technology topics by rules for every current document, including those the Topics agent placed before the
    technologies existed. Insert-only and idempotent ($0). Rules see the text without the site template."""
    keys = set(tech_keys(conn))
    pats = {k: v for k, v in topics._patterns(conn).items() if k in keys}
    n_docs = n_rows = 0
    docs = _docs(conn)
    clean = strip_templates(docs)
    for sid, pub, title, url, published, text in docs:
        found = topics.rule_topics(pats, title, clean[sid])
        for key, conf, ev in found:
            r = conn.execute("""INSERT INTO document_topics (source_id, topic_key, confidence, method, evidence)
                                VALUES (%s,%s,%s,'rule',%s) ON CONFLICT DO NOTHING RETURNING id""",
                             (sid, key, conf, ev)).fetchone()
            n_rows += bool(r)
        n_docs += bool(found)
    print(f"technology topics: {n_docs} documents about a technology, {n_rows} new topic rows ($0)")
    for key, n in conn.execute("""SELECT topic_key, count(*) FROM approved_document_topics
                                  WHERE topic_key IN (SELECT key FROM topics WHERE parent = %s)
                                  GROUP BY 1 ORDER BY 2 DESC""", (PARENT,)):
        print(f"  {key:16} {n} documents")
    return 0


# ---------------------------------------------------------------- code checks

def regions_of(*texts: str) -> list[str]:
    hay = " ".join(t or "" for t in texts)
    return [k for k, p in _REGION_PATS.items() if p.search(hay)]


def _numbers(text: str) -> list[str]:
    return citations.NUM.findall(text or "")


def number_in(value, text: str) -> bool:
    """Is this number written in the text? 1.5 = '1.5' or '1,5'; 1038.25 = '1.038,25'; 2000 = '2,000' or '2 000'."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return False
    toks = _numbers(text) + [m.replace(" ", "").replace(" ", "") for m in
                             re.findall(r"\d{1,3}(?:[  ]\d{3})+", text or "")]
    for t in toks:
        for cand in (t, t.replace(".", "").replace(",", "."), t.replace(",", "")):
            try:
                if abs(float(cand) - v) < 1e-9:
                    return True
            except ValueError:
                pass
    return False


def tok_in(tok: str, text: str) -> bool:
    """A number token as written in a title ('1,5', '1.038,25', '2,000', '2030') is also written in the text."""
    for cand in (tok, tok.replace(".", "").replace(",", "."), tok.replace(",", "")):
        try:
            if number_in(float(cand), text):
                return True
        except ValueError:
            pass
    return False


def unit_in(unit: str | None, text: str) -> bool:
    if not unit or unit.lower() in ("null", "units"):
        return True
    words = UNITS.get(unit.lower().strip())
    if words is None:                    # a unit outside the list counts only when the word itself is in the text
        return unit.lower().strip() in (text or "").lower()
    low = (text or "").lower()
    return not words or any(w in low for w in words)


def parse_date(s) -> tuple[dt.date | None, str | None]:
    s = str(s or "").strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return dt.date.fromisoformat(s), "day"
        if re.fullmatch(r"\d{4}-\d{2}", s):
            return dt.date(int(s[:4]), int(s[5:7]), 1), "month"
        if re.fullmatch(r"\d{4}", s):
            return dt.date(int(s), 1, 1), "year"
    except ValueError:
        pass
    return None, None


def date_in_quote(day: dt.date, precision: str, quote: str) -> bool:
    if precision == "day":
        return topics.date_in_quote(day, quote)
    if not re.search(rf"(?<!\d){day.year}(?!\d)", quote):
        return False
    if precision == "year":
        return True
    q = quote.lower()
    return (any(re.search(rf"\b{re.escape(m)}\b", q) for m in topics.MONTHS[day.month].split())
            or f"{day.month:02d}/{day.year}" in q or f"{day.month:02d}.{day.year}" in q
            or f"{day.year}-{day.month:02d}" in q)


def named(pats, key: str, *texts: str) -> bool:
    hay = " ".join(t or "" for t in texts)
    return any(p.search(hay) for _, p in pats.get(key, []))


def check(sig: dict, *, keys, pats, title: str, text: str,
          doc_techs: list[str] = ()) -> tuple[dict | None, str | None, str | None]:
    """(row fields, None, None) if the code checks pass, else (partial row, verdict, reason).
    A value (with its unit) or a date that is not written in the quote is dropped (the signal stays without it);
    values and dates are never converted or computed.
    The technology must be named in the quote or the document title; one named in the quote wins over the model's
    pick (a stadium's solar panels in an article titled 'hydrogen' are solar). A
    project name that is not written in the document is dropped."""
    quote = re.sub(r"\s+", " ", str(sig.get("quote") or "")).strip()[:700]
    kind = sig.get("kind") if sig.get("kind") in KINDS else None
    tech = sig.get("tech") if sig.get("tech") in keys else None
    stage = None          # not asked any more (v6): a guessed stage is a claim the text often does not make
    project = (str(sig.get("project") or "").strip() or None)
    if project and project.lower() in ("null", "none", "n/a"):
        project = None
    stitle = str(sig.get("title") or "").strip()[:200]
    value = sig.get("value")
    if isinstance(value, str):
        try:
            value = float(value.replace(",", ""))
        except ValueError:
            value = None
    unit = (str(sig.get("unit") or "").strip() or None)
    if unit and unit.lower() == "null":
        unit = None
    if value is not None and not (number_in(value, quote) and unit_in(unit, quote)):
        value = None                     # converted or not as written (4.2 GW -> "4200 MW"): dropped, never stored
    if value is None:
        unit = None
    day, prec = parse_date(sig.get("date"))
    if day and not date_in_quote(day, prec, quote):
        day, prec = None, None
    if tech and not named(pats, tech, quote):
        tech = next((k for k in [*doc_techs, *keys] if named(pats, k, quote)), tech)
    if project and citations._norm(project) not in citations._norm(f"{title} {text}"):
        project = None                   # a description, not a name written in the document
    row = {"tech_key": tech, "kind": kind, "stage": stage, "project": project, "title": stitle or title[:200],
           "value": value, "unit": unit, "event_date": day, "date_precision": prec, "quote": quote,
           "regions": regions_of(quote, title)}
    if not kind or not tech:
        return row, "bad", "kind or technology not in the fixed list"
    if len(quote.split()) < 6 or citations._norm(quote) not in citations._norm(f"{title} {text}"):
        return row, "quote_not_found", "the quote is not in the text"
    stray = [n for n in _numbers(stitle) if not tok_in(n, quote)]
    if stray:
        return row, "number_not_in_quote", f"the title's number(s) {', '.join(stray)} are not in the quote"
    if not grid_relevant(quote, stitle):
        return row, "off_topic", "neither the quote nor the title touches the power system (code check)"
    if not named(pats, tech, quote, title):
        return row, "not_named", f"the technology ({tech}) is named neither in the quote nor in the document title"
    return row, None, None


# ---------------------------------------------------------------- signals (LLM)

def _store(conn, row: dict) -> bool:
    r = conn.execute("""INSERT INTO tech_signals (tech_key, source_id, chunk_id, kind, stage, project, title, value,
                            unit, event_date, date_precision, regions, quote, verdict, verdict_reason,
                            extractor_model, verifier_model, run_id, dedup_key, agent_version)
                        VALUES (%(tech_key)s, %(source_id)s, %(chunk_id)s, %(kind)s, %(stage)s, %(project)s,
                                %(title)s, %(value)s, %(unit)s, %(event_date)s, %(date_precision)s, %(regions)s,
                                %(quote)s, %(verdict)s, %(verdict_reason)s, %(extractor_model)s, %(verifier_model)s,
                                %(run_id)s, %(dedup_key)s, %(agent_version)s)
                        ON CONFLICT (dedup_key) DO NOTHING RETURNING id""", row).fetchone()
    return bool(r)


def _sentence(pub: str, doc_title: str, row: dict, tech_name: str) -> str:
    parts = [f'{pub} document "{doc_title}" reports: {row["title"]}.']       # the fact only, not our labels
    if row["project"]:
        parts.append(f"Project: {row['project']}.")
    if row["stage"]:
        parts.append(f"Stage: {row['stage'].replace('_', ' ')}.")
    if row["value"] is not None:
        parts.append(f"Value: {row['value']:g} {row['unit'] or ''}.".replace(" .", "."))
    if row["event_date"]:
        fmt = {"day": "%d %B %Y", "month": "%B %Y", "year": "%Y"}[row["date_precision"]]
        parts.append(f"Date: {row['event_date']:{fmt}}.")
    parts.append(f'Quote: "{row["quote"]}"')
    return " ".join(parts)


def signals(conn, limit: int | None = None) -> int:
    from .__main__ import log, spent_today
    keys = tech_keys(conn)
    names = dict(conn.execute("SELECT key, name FROM topics WHERE parent = %s", (PARENT,)).fetchall())
    descr = dict(conn.execute("SELECT key, description FROM topics WHERE parent = %s", (PARENT,)).fetchall())
    pats = {k: v for k, v in topics._patterns(conn).items() if k in keys}
    read = {r[0] for r in conn.execute("SELECT question FROM llm_usage WHERE question LIKE %s",
                                       (LABEL.format("") + "%",))}
    doc_techs: dict = {}
    for sid, key in conn.execute("SELECT source_id, topic_key FROM approved_document_topics WHERE topic_key = ANY(%s)",
                                 (keys,)):
        doc_techs.setdefault(sid, []).append(key)
    docs = _docs(conn)
    clean = strip_templates(docs)                 # the model reads the article, not the site's menus
    todo = [d for d in docs if d[0] in doc_techs and LABEL.format(d[0]) not in read
            and not SKIP_TITLES.search(d[2] or "")][: limit or None]
    print(f"technology documents to read: {len(todo)}")
    run_id = uuid.uuid4()
    tot = {"docs": 0, "proposed": 0, "quote_not_found": 0, "number_not_in_quote": 0, "date_not_in_quote": 0,
           "not_named": 0, "off_topic": 0, "duplicate": 0, "bad": 0, "supported": 0, "rejected": 0, "extract_usd": 0.0, "verify_usd": 0.0}
    for sid, pub, title, url, published, text in todo:
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print(f"STOPPED: daily budget nearly used (${spent_today(conn):.4f} of ${llm.DAILY_BUDGET}); "
                  "the rest waits for the next run")
            return 3
        body = clean[sid][:DOC_CHARS]
        when = f"{published:%Y-%m-%d}" if published else "unknown date"
        try:
            resp = litellm.completion(model=llm.MODEL, timeout=90, max_tokens=2000, reasoning_effort="minimal",
                                      response_format={"type": "json_object"},
                                      messages=[{"role": "system", "content": PROMPT.format(
                                          publisher=pub, published=when,
                                          keys="\n".join(f"- {k}: {descr[k]}" for k in keys))},
                                          {"role": "user", "content": f"TITLE: {title}\nTEXT:\n{body}"}])
        except Exception as e:                     # one bad call must not stop the run; the doc is retried next time
            print(f"  doc {sid}: model call failed ({type(e).__name__}); retried next run")
            continue
        u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
        log(conn, run_id, 1, LABEL.format(sid), u)
        tot["docs"] += 1
        tot["extract_usd"] += float(u.cost)
        try:
            found = json.loads(resp.choices[0].message.content or "{}").get("signals") or []
        except (json.JSONDecodeError, AttributeError):
            found = []
        cands, sents, quotes = [], [], set()
        for sig in found[:4]:
            if not isinstance(sig, dict):
                tot["bad"] += 1
                continue
            if sig.get("tech") not in keys:                    # the document's own technology, if it has one
                sig = {**sig, "tech": (doc_techs.get(sid) or [None])[0]}
            row, verdict, reason = check(sig, keys=keys, pats=pats, title=title, text=text,
                                         doc_techs=doc_techs.get(sid, []))
            tot["proposed"] += 1
            base = {**row, "source_id": sid, "chunk_id": None, "extractor_model": llm.MODEL, "verifier_model": None,
                    "run_id": run_id, "agent_version": VERSION_NO, "verdict_reason": reason,
                    "dedup_key": f"tech{VERSION}:{sid}:{row['kind']}:{row['tech_key']}:{citations._norm(row['quote'])[:60]}"}
            if verdict == "bad":
                tot["bad"] += 1
                continue
            if not verdict and citations._norm(row["quote"]) in quotes:
                tot["duplicate"] += 1                  # the same quote twice (milestone and innovation): keep one
                continue
            quotes.add(citations._norm(row["quote"]))
            if verdict:
                tot[verdict] += 1
                _store(conn, {**base, "verdict": verdict})
                continue
            base["chunk_id"] = topics._chunk_of(conn, sid, row["quote"])
            cands.append(base)
            sents.append(_sentence(pub, title, base, names.get(base["tech_key"], base["tech_key"])))
        if cands:
            v = verify.judge(conn, sents, None, kind="technology", ref=LABEL.format(sid),
                             shared_evidence=f"PUBLISHER: {pub}\nPUBLISHED: {when}\nTITLE: {title}\nTEXT:\n{body}")
            tot["verify_usd"] += v["cost_usd"]
            for row, vd in zip(cands, v["verdicts"]):
                new = _store(conn, {**row, "verdict": vd["verdict"], "verdict_reason": vd["reason"][:300],
                                    "verifier_model": v["model"]})
                tot["supported" if vd["verdict"] == "supported" else "rejected"] += new
    per_doc = (tot["extract_usd"] + tot["verify_usd"]) / tot["docs"] if tot["docs"] else 0
    print("TOTAL:", json.dumps({k: round(v, 6) if isinstance(v, float) else v for k, v in tot.items()}),
          f"\ncost per document: ${per_doc:.5f}")
    return 0


# ---------------------------------------------------------------- reading

COLS = ("id", "tech_key", "technology", "kind", "stage", "project", "title", "value", "unit", "event_date",
        "date_precision", "regions", "quote", "source_id", "chunk_id", "publisher", "document", "url",
        "published_at", "learned_at")


# Everyday words for the technologies (questions and URLs say "batteries", not "battery storage").
ALIASES = {"battery": "storage", "batteries": "storage", "bess": "storage", "storage": "storage",
           "energy storage": "storage", "h2": "hydrogen", "electrolysers": "hydrogen", "electrolyzers": "hydrogen",
           "offshore": "offshore_hvdc", "offshore wind": "offshore_hvdc", "hvdc": "offshore_hvdc", "wind": "offshore_hvdc",
           "energy island": "offshore_hvdc", "pv": "solar", "solar": "solar", "photovoltaics": "solar",
           "ev": "electrification", "evs": "electrification", "electric vehicles": "electrification",
           "e-mobility": "electrification", "heat pumps": "electrification", "charging": "electrification",
           "smr": "nuclear", "smrs": "nuclear", "nuclear": "nuclear", "grid": "grid_tech", "grid technology": "grid_tech",
           "dlr": "grid_tech", "smart grid": "grid_tech"}


def alias(tech: str | None) -> str | None:
    return ALIASES.get((tech or "").strip().lower(), tech)


def resolve_key(conn, tech: str | None) -> str | None:
    """A technology key from a key, a name or one of its keywords ('batteries' -> storage). None = all."""
    if not tech or tech.lower() in ("all", "technology", "technologies"):
        return None
    tech = alias(tech)
    r = conn.execute("""SELECT key FROM topics WHERE parent = %(p)s AND (lower(key) = lower(%(t)s)
                            OR lower(name) = lower(%(t)s) OR %(t)s ILIKE ANY (keywords))
                        ORDER BY key LIMIT 1""", {"p": PARENT, "t": tech}).fetchone()
    if r:
        return r[0]
    pats = {k: v for k, v in topics._patterns(conn).items() if k in tech_keys(conn)}
    hits = [k for k in pats if named(pats, k, tech)]
    if hits:
        return hits[0]
    raise ValueError(f"unknown technology '{tech}'")


def listing(conn, tech: str | None = None, region: str | None = None, kind: str | None = None,
            since: str | None = None, limit: int = 50) -> list[dict]:
    """Verified signals, newest document first (Belgium first within a day)."""
    key = resolve_key(conn, tech)
    return [dict(zip(COLS, r)) for r in conn.execute(f"""
        SELECT {', '.join(COLS)} FROM approved_tech_signals
        WHERE (%(k)s::text IS NULL OR tech_key = %(k)s) AND (%(r)s::text IS NULL OR %(r)s = ANY(regions))
          AND (%(kd)s::text IS NULL OR kind = %(kd)s)
          AND (%(s)s::date IS NULL OR coalesce(published_at, learned_at) >= %(s)s::date)
        ORDER BY coalesce(published_at, learned_at) DESC, ('BE' = ANY(regions)) DESC, id
        LIMIT %(n)s""", {"k": key, "r": region, "kd": kind, "s": since, "n": limit})]


def overview(conn) -> list[dict]:
    rows = conn.execute("""
        SELECT t.key, t.name, t.description,
               (SELECT count(*) FROM approved_document_topics d WHERE d.topic_key = t.key) AS documents,
               (SELECT count(*) FROM approved_tech_signals g WHERE g.tech_key = t.key) AS signals,
               (SELECT count(*) FROM approved_tech_signals g WHERE g.tech_key = t.key AND 'BE' = ANY(g.regions))
                   AS signals_be,
               (SELECT max(coalesce(g.published_at, g.learned_at)) FROM approved_tech_signals g
                WHERE g.tech_key = t.key) AS latest
        FROM topics t WHERE t.parent = %s ORDER BY 5 DESC, 4 DESC, t.key""", (PARENT,)).fetchall()
    return [dict(zip(("key", "name", "description", "documents", "signals", "signals_be", "latest"), r)) for r in rows]


def _fmt_date(r) -> str:
    if not r["event_date"]:
        return ""
    return f"{r['event_date']:{ {'day': '%d %b %Y', 'month': '%b %Y', 'year': '%Y'}[r['date_precision']] }}"


def _print(rows):
    for r in rows:
        val = f" {r['value']:g} {r['unit'] or ''}".rstrip() if r["value"] is not None else ""
        print(f"[{r['tech_key']}] {r['kind']:10} {','.join(r['regions']) or '-':8} {r['title']}{val}"
              f"{'  (' + _fmt_date(r) + ')' if r['event_date'] else ''}\n"
              f"      \"{r['quote'][:170]}\"  ({r['publisher']}"
              f"{', ' + format(r['published_at'], '%d %b %Y') if r['published_at'] else ''}) {r['url']}")
    print(f"{len(rows)} signal(s)")


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="agent technology")
    ap.add_argument("cmd", choices=["classify", "signals", "run", "list", "overview"])
    ap.add_argument("tech", nargs="?")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--region")
    ap.add_argument("--kind", choices=KINDS)
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd == "classify":
            return classify(conn)
        if a.cmd == "signals":
            return signals(conn, a.limit)
        if a.cmd == "run":
            c = classify(conn)
            return c if a.no_llm else signals(conn, a.limit)
        if a.cmd == "list":
            _print(listing(conn, a.tech, a.region, a.kind, limit=a.limit or 50))
            return 0
        for r in overview(conn):
            print(f"{r['key']:16} {r['name']:36} {r['documents']:3} documents  {r['signals']:3} signals "
                  f"({r['signals_be']} BE)  latest {r['latest']:%d %b %Y}" if r["latest"] else
                  f"{r['key']:16} {r['name']:36} {r['documents']:3} documents  {r['signals']:3} signals")
        return 0
