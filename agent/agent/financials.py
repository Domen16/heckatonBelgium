"""The Financial agent: company financial facts, each with an exact quote. Companies only, never people.

  python -m agent financials extract [--limit N]      read each financial document once (LLM)
  python -m agent financials run                      the daily step (= extract)
  python -m agent financials list [Elia] [--metric net_profit]
  python -m agent financials dry-run FILE --publisher "Elia Group" --title "..."   a saved text: checks, no storing

Which documents: every approved document (TED excluded) from a company's own financial source (kind
'press_release', e.g. the Elia Group investor newsroom, source 72), plus any other approved document whose text, without
the site's template, names financial terms at least FIN_MIN_HITS times (revenue, EBITDA, net profit, capex, dividend,
capital increase, bond, rating ... in EN/FR/DE/NL). Rules, $0.

A fact: company, metric (fixed list), status (reported | guidance | plan | transaction), value with unit as written,
period as written, title, quote. Code checks, before any model judges the meaning:
  1. the quote is in the document text (and the part it is in, for the [doc:ID] citation)
  2. the value is written in the quote with its currency and scale (€1.625 billion = 1.625 'EUR billion'; never
     converted). A fact whose metric needs a number and has none is refused; a rating is kept as text ('A-')
  3. every year in the period is written in the quote or the document title, and Q1-Q4 / H1 / H2 / 9M too
  4. the company is named in the quote or the document title; it is linked to a tracked company when one of that
     company's names (resolver aliases) is in it ('Elia Group' -> Elia)
  5. a number in the fact's own title is in the quote
Then the verifier (gpt-5-mini) checks the meaning: the metric, the status and the period are claims here.
A document already read by this version is never paid for twice.
"""
from __future__ import annotations

import json
import re
import sys
import uuid
from decimal import Decimal

import litellm

from . import citations, llm, technology, topics, verify

VERSION = "v1"
VERSION_NO = int(VERSION[1:])
LABEL = "financials " + VERSION + " doc {}"
SAFETY_USD = Decimal("0.02")
DOC_CHARS = 9000
EXCLUDE_PUBLISHERS = ("TED",)
FIN_MIN_HITS = 3
METRICS = ("revenue", "ebitda", "ebit", "net_profit", "capex", "investment_programme", "rab", "net_debt", "dividend",
           "capital_increase", "bond_issue", "loan", "credit_rating", "acquisition", "regulated_return")
NEEDS_NUMBER = set(METRICS) - {"credit_rating", "acquisition"}
STATUSES = ("reported", "guidance", "plan", "transaction")
METRIC_WORDS = {"revenue": "revenue", "ebitda": "EBITDA", "ebit": "EBIT", "net_profit": "net profit",
                "capex": "capital expenditure (capex)", "investment_programme": "investment programme",
                "rab": "regulated asset base (RAB)", "net_debt": "net debt", "dividend": "dividend",
                "capital_increase": "capital increase", "bond_issue": "bond issue", "loan": "loan",
                "credit_rating": "credit rating", "acquisition": "acquisition", "regulated_return": "regulated return"}

FIN_TERMS = re.compile(
    r"(?<![\w-])(?:revenues?|turnover|EBITDA|EBIT|net (?:profit|income|result)|operating (?:profit|result)|capex|"
    r"capital expenditure|investment (?:programme|program|plan)|regulated asset base|RAB|net debt|dividends?|"
    r"capital increase|rights issue|bookbuilding|green bonds?|bond issue|hybrid bond|credit rating|Moody's|"
    r"S&P|Fitch|financial results|annual results|half-year results|"
    r"chiffre d'affaires|bénéfice net|résultat net|augmentation de capital|dividende|"
    r"Umsatz|Konzernergebnis|Jahresüberschuss|Kapitalerhöhung|Dividende|Anleihe|"
    r"omzet|nettowinst|kapitaalverhoging)(?![\w-])", re.I)

# Currency and scale words: a value counts only when its currency and scale are written next to it in the quote.
CURRENCY = {"eur": ("€", "eur", "euro"), "usd": ("$", "usd", "dollar"), "gbp": ("£", "gbp", "pound")}
SCALE = {"million": ("million", "mn", "mio", "m"), "billion": ("billion", "bn", "bln", "mrd", "milliard")}

PROMPT = """You read ONE document published by {publisher} on {published}. List the company FINANCIAL FACTS it states:
results (revenue, EBITDA, EBIT, net profit), capex, investment programmes, regulated asset base (RAB), net debt,
dividends, capital increases, bond issues, loans, credit ratings, acquisitions, regulated returns.
Return JSON only: {{"facts":[{{"company":"the company as written","metric":"one of: {metrics}",
"status":"reported|guidance|plan|transaction","value":number or null,"unit":"EUR|EUR million|EUR billion|EUR per share|%|USD million|USD billion|GBP million|null",
"value_text":"a rating such as A- or a range as written such as 490-540, else null",
"period":"as the text says it, e.g. FY2025, Q3 2026, H1 2026, 9M 2026, 2027-2031",
"title":"one plain line, max 14 words","quote":"10-45 words copied EXACTLY from the text, holding the value and the period"}}]}}
Rules: at most 6 facts, the most important first (headline results and guidance first); a value is ONE number exactly
as written (for "€1.625 billion" give value 1.625 and unit "EUR billion"; never convert or compute); a range such as
"€730 million to €760 million" is value 730, value_text "730-760", unit "EUR million"; "expects", "outlook" or an
upgraded / confirmed target is status guidance, never reported; a credit facility or loan is metric loan, never
bond_issue; the quote must be one whole sentence or clause copied without gaps (never "..."), never a bare figure; never name people; companies only. No financial fact: {{"facts":[]}}."""


# ---------------------------------------------------------------- documents and companies

def fin_hits(text: str) -> int:
    return len(FIN_TERMS.findall(text or ""))


def _docs(conn):
    rows = conn.execute("""
        SELECT s.id, s.publisher, s.title, s.url, s.published_at, s.kind,
               array_agg(c.text ORDER BY c.chunk_index) AS text   -- joined by citations.join_chunks (overlap removed)
        FROM approved_sources s JOIN approved_chunks c ON c.source_id = s.id
        WHERE NOT (s.publisher = ANY(%s))
        GROUP BY s.id, s.publisher, s.title, s.url, s.published_at, s.kind
        ORDER BY s.published_at DESC NULLS LAST""", (list(EXCLUDE_PUBLISHERS),)).fetchall()
    return [(*r[:-1], citations.join_chunks(r[-1])) for r in rows]


def candidates(conn) -> tuple[list, dict]:
    """(documents worth reading, {source_id: text without the site template})."""
    docs = _docs(conn)
    clean = technology.strip_templates([(d[0], d[1], d[2], d[3], d[4], d[6]) for d in docs])
    keep = [d for d in docs if d[5] == "press_release" or fin_hits(f"{d[2]} {clean[d[0]]}") >= FIN_MIN_HITS]
    return keep, clean


def company_names(conn) -> list[tuple[str, int]]:
    """(name or alias, company id) for tracked companies, longest first ('Elia Group' before 'Elia')."""
    try:
        rows = conn.execute("""
            SELECT name, id FROM companies WHERE org_type = 'company'
            UNION SELECT a.alias, c.id FROM entity_aliases a JOIN companies c ON c.id = canonical_entity(a.entity_id)
            WHERE c.org_type = 'company'""").fetchall()
    except Exception:
        conn.rollback()
        return []
    return sorted({(n, i) for n, i in rows if n and len(n) >= 3}, key=lambda x: -len(x[0]))


def link_company(names: list[tuple[str, int]], company: str) -> int | None:
    for n, cid in names:
        if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", company, 0 if n.isupper() else re.I):
            return cid
    return None


# ---------------------------------------------------------------- code checks

def value_in(value, unit: str | None, quote: str) -> bool:
    """The number, its currency and its scale are written in the quote (format-agnostic for the number)."""
    if not technology.number_in(value, quote):
        return False
    u, low = (unit or "").lower(), quote.lower()
    if u in ("", "null", "%"):
        return u != "%" or "%" in quote or "per cent" in low or "percent" in low
    cur = next((k for k in CURRENCY if k in u), None)
    if cur and not any(w in low for w in CURRENCY[cur]):
        return False
    for scale, words in SCALE.items():      # short forms ('m', 'bn') count only right after a number
        if scale in u and not any(re.search(rf"\d\s*{re.escape(w)}\b" if len(w) <= 3 else rf"\b{re.escape(w)}\b", low)
                                  for w in words):
            return False
    return True


FORECAST = re.compile(r"(?<![\w-])(?:expects?|expected|guidance|outlook|forecasts?|targets?|anticipates?)(?![\w-])",
                      re.I)
RANGE = re.compile(r"\s*([\d.,]+)\s*(?:-|–|to)\s*([\d.,]+)\s*")
_RANGE_IN = re.compile(r"(\d[\d.,]*)\s*(?:million|billion|mn|bn|m|%)?\s*(?:to|-|–|and)\s*[€$£]?\s*(\d[\d.,]*)", re.I)


def written_range(value, quote: str) -> str | None:
    """'730-760' when the quote writes '€730 million to €760 million' (or '730–760') and the value is one end."""
    for a, b in _RANGE_IN.findall(quote):
        try:
            ends = [float(x.replace(",", "")) for x in (a, b)]
        except ValueError:
            continue
        if float(value) in ends and ends[0] < ends[1]:
            return f"{a}-{b}"
    return None


PERIOD_TOKENS = {"q1": ("q1", "first quarter"), "q2": ("q2", "second quarter"), "q3": ("q3", "third quarter"),
                 "q4": ("q4", "fourth quarter"), "h1": ("h1", "first half", "half-year", "half year", "six months"),
                 "h2": ("h2", "second half"), "9m": ("9m", "nine months", "first nine months"),
                 "fy": ("fy", "full year", "full-year", "year", "annual")}


def period_written(period: str, *texts: str) -> bool:
    """Every year in the period, and its quarter / half marker, is written in the texts."""
    hay = " ".join(t or "" for t in texts).lower()
    years = re.findall(r"(?:19|20)\d\d", period or "")
    if not years:
        return False
    if not all(re.search(rf"(?<!\d){y}(?!\d)", hay) for y in years):
        return False
    p = (period or "").lower()
    for tok, words in PERIOD_TOKENS.items():
        if tok == "fy":
            continue
        if re.search(rf"(?<![a-z0-9]){tok}(?![a-z0-9])", p) and not any(w in hay for w in words):
            return False
    return True


def check(f: dict, *, names, title: str, text: str) -> tuple[dict, str | None, str | None]:
    quote = re.sub(r"\s+", " ", str(f.get("quote") or "")).strip()[:700]
    metric = f.get("metric") if f.get("metric") in METRICS else None
    status = f.get("status") if f.get("status") in STATUSES else None
    company = re.sub(r"\s+", " ", str(f.get("company") or "")).strip()[:120]
    value = f.get("value")
    if isinstance(value, str):
        try:
            value = float(value.replace(",", ""))
        except ValueError:
            value = None
    unit = str(f.get("unit") or "").strip() or None
    unit = None if unit and unit.lower() == "null" else unit
    vtext = str(f.get("value_text") or "").strip() or None
    vtext = None if vtext and vtext.lower() == "null" else vtext
    period = re.sub(r"\s+", " ", str(f.get("period") or "")).strip()[:40]
    ftitle = str(f.get("title") or "").strip()[:200]
    if status == "reported" and FORECAST.search(quote):     # "expects", "guidance": a forecast, whatever the model said
        status = "guidance"
    if value is not None and not vtext:        # the quote writes a range around the value: keep the whole range
        vtext = written_range(value, quote)
    row = {"company": company, "company_id": link_company(names, company) if company else None, "metric": metric,
           "status": status, "value": value, "unit": unit if (value is not None or vtext) else None, "value_text": vtext,
           "period": period, "title": ftitle or title[:200], "quote": quote}
    if not metric or not status or not company:
        return row, "bad", "metric, status or company missing / not in the fixed list"
    if len(quote.split()) < 6 or citations._norm(quote) not in citations._norm(f"{title} {text}"):
        return row, "quote_not_found", "the quote is not in the text"
    if value is not None and not value_in(value, unit, quote):
        return row, "number_not_in_quote", f"{value:g} {unit or ''} (with its currency and scale) is not written in the quote"
    rng = re.fullmatch(r"\s*([\d.,]+)\s*(?:-|–|to)\s*([\d.,]+)\s*", vtext or "")
    if rng:                       # a range ('730-760'): both ends written, with the unit's currency and scale
        if not all(technology.tok_in(x, quote) for x in rng.groups()) or (
                unit and not value_in(float(rng.group(1).replace(",", "")), unit, quote)):
            return row, "number_not_in_quote", f"the range {vtext!r} {unit or ''} is not written in the quote"
    elif vtext and citations._norm(vtext) not in citations._norm(quote):
        return row, "number_not_in_quote", f"{vtext!r} is not written in the quote"
    if metric in NEEDS_NUMBER and value is None and not vtext:
        return row, "number_not_in_quote", f"a {metric} fact needs its number"
    stray = [n for n in technology._numbers(ftitle) if not technology.tok_in(n, quote) and not technology.tok_in(n, title)]
    if stray:
        return row, "number_not_in_quote", f"the title's number(s) {', '.join(stray)} are not in the quote"
    if not period_written(period, quote, title):
        return row, "period_not_written", f"the period {period!r} is not written in the quote or the document title"
    if citations._norm(company) not in citations._norm(f"{quote} {title}") and not (
            row["company_id"] and any(citations._norm(n) in citations._norm(f"{quote} {title}")
                                      for n, cid in names if cid == row["company_id"])):
        return row, "company_not_named", f"{company!r} is named neither in the quote nor in the document title"
    return row, None, None


# ---------------------------------------------------------------- extract (LLM)

def _store(conn, row: dict) -> bool:
    r = conn.execute("""INSERT INTO fin_facts (source_id, chunk_id, company, company_id, metric, status, value, unit,
                            value_text, period, title, quote, verdict, verdict_reason, extractor_model,
                            verifier_model, run_id, agent_version, dedup_key)
                        VALUES (%(source_id)s, %(chunk_id)s, %(company)s, %(company_id)s, %(metric)s, %(status)s,
                                %(value)s, %(unit)s, %(value_text)s, %(period)s, %(title)s, %(quote)s, %(verdict)s,
                                %(verdict_reason)s, %(extractor_model)s, %(verifier_model)s, %(run_id)s,
                                %(agent_version)s, %(dedup_key)s)
                        ON CONFLICT (dedup_key) DO NOTHING RETURNING id""", row).fetchone()
    return bool(r)


def sentence(pub: str, doc_title: str, row: dict) -> str:
    val = (f"{row['value_text']} {row['unit'] or ''}".strip() if row["value_text"]
           else f"{row['value']:g} {row['unit'] or ''}".strip() if row["value"] is not None else "")
    if RANGE.fullmatch(row["value_text"] or ""):
        val = "a range of " + val
    st = {"reported": "reported", "guidance": "guidance (a forecast)", "plan": "plan", "transaction": "transaction"}
    return (f'{pub} document "{doc_title}": {row["company"]} {METRIC_WORDS[row["metric"]]}'
            + (f" {val}" if val else "") + f" for {row['period']}, {st[row['status']]}: {row['title']}. "
            f'Quote: "{row["quote"]}"')


def read_one(conn, sid, pub, title, published, body, text, names, run_id, *, store=True, log=None) -> dict:
    """Read one document: model -> code checks -> verifier. Returns counts (and rows when store=False)."""
    tot = {"proposed": 0, "quote_not_found": 0, "number_not_in_quote": 0, "period_not_written": 0,
           "company_not_named": 0, "bad": 0, "duplicate": 0, "supported": 0, "rejected": 0,
           "extract_usd": 0.0, "verify_usd": 0.0, "rows": []}
    when = f"{published:%Y-%m-%d}" if published else "unknown date"
    resp = litellm.completion(model=llm.MODEL, timeout=120, max_tokens=2500, reasoning_effort="minimal",
                              response_format={"type": "json_object"},
                              messages=[{"role": "system", "content": PROMPT.format(
                                  publisher=pub, published=when, metrics=", ".join(METRICS))},
                                  {"role": "user", "content": f"TITLE: {title}\nTEXT:\n{body}"}])
    u = llm.Usage(int(resp.usage.prompt_tokens or 0), int(resp.usage.completion_tokens or 0))
    if log:
        log(conn, run_id, 1, LABEL.format(sid) if store else f"financials dry-run {title[:60]}", u)
    tot["extract_usd"] += float(u.cost)
    try:
        found = json.loads(resp.choices[0].message.content or "{}").get("facts") or []
    except (json.JSONDecodeError, AttributeError):
        found = []
    cands, sents, quotes = [], [], set()
    for f in found[:6]:
        if not isinstance(f, dict):
            tot["bad"] += 1
            continue
        tot["proposed"] += 1
        row, verdict, reason = check(f, names=names, title=title, text=text)
        base = {**row, "source_id": sid, "chunk_id": None, "extractor_model": llm.MODEL, "verifier_model": None,
                "run_id": run_id, "agent_version": VERSION_NO, "verdict_reason": reason,
                "dedup_key": f"fin{VERSION}:{sid}:{row['metric']}:{row['period']}:{citations._norm(row['quote'])[:60]}"}
        if verdict == "bad":
            tot["bad"] += 1
            continue
        if verdict:
            tot[verdict] += 1
            if store:
                _store(conn, {**base, "verdict": verdict})
            else:
                tot["rows"].append({**base, "verdict": verdict})
            continue
        key = (row["metric"], row["period"], citations._norm(row["quote"]))
        if key in quotes:
            tot["duplicate"] += 1
            continue
        quotes.add(key)
        base["chunk_id"] = topics._chunk_of(conn, sid, row["quote"]) if store else None
        cands.append(base)
        sents.append(sentence(pub, title, base))
    if cands:
        v = verify.judge(conn, sents, None, kind="financial", ref=LABEL.format(sid),
                         shared_evidence=f"PUBLISHER: {pub}\nPUBLISHED: {when}\nTITLE: {title}\nTEXT:\n{body}")
        tot["verify_usd"] += v["cost_usd"]
        for row, vd in zip(cands, v["verdicts"]):
            full = {**row, "verdict": vd["verdict"], "verdict_reason": vd["reason"][:300], "verifier_model": v["model"]}
            if store:
                new = _store(conn, full)
            else:
                new = True
                tot["rows"].append(full)
            tot["supported" if vd["verdict"] == "supported" else "rejected"] += new
    return tot


def extract(conn, limit: int | None = None) -> int:
    from .__main__ import log, spent_today
    names = company_names(conn)
    read = {r[0] for r in conn.execute("SELECT question FROM llm_usage WHERE question LIKE %s",
                                       (LABEL.format("") + "%",))}
    docs, clean = candidates(conn)
    todo = [d for d in docs if LABEL.format(d[0]) not in read][: limit or None]
    print(f"financial documents: {len(docs)} ({sum(d[5] == 'press_release' for d in docs)} company press releases); "
          f"to read: {len(todo)}")
    run_id = uuid.uuid4()
    tot: dict = {}
    n = 0
    for sid, pub, title, url, published, kind, text in todo:
        if spent_today(conn) >= llm.DAILY_BUDGET - SAFETY_USD:
            print(f"STOPPED: daily budget nearly used (${spent_today(conn):.4f} of ${llm.DAILY_BUDGET}); "
                  "the rest waits for the next run")
            return 3
        try:
            t = read_one(conn, sid, pub, title, published, clean[sid][:DOC_CHARS], text, names, run_id, log=log)
        except Exception as e:                  # one bad call must not stop the run; retried next run
            print(f"  doc {sid}: {type(e).__name__}: {str(e)[:120]}; retried next run")
            continue
        n += 1
        for k, v in t.items():
            if k != "rows":
                tot[k] = tot.get(k, 0) + v
    cost = tot.get("extract_usd", 0) + tot.get("verify_usd", 0)
    print("TOTAL:", json.dumps({k: round(v, 6) if isinstance(v, float) else v for k, v in tot.items()}),
          f"\ndocuments read: {n}; cost per document: ${cost / n if n else 0:.5f}")
    return 0


def dry_run(conn, path: str, publisher: str, title: str) -> int:
    """Read a saved text (e.g. from a proposed source's dry run): code checks + verifier, nothing stored."""
    import datetime as dt
    from .__main__ import log
    text = open(path, encoding="utf-8").read()
    t = read_one(conn, -1, publisher, title, dt.datetime.now(dt.timezone.utc), text[:DOC_CHARS], text,
                 company_names(conn), uuid.uuid4(), store=False, log=log)
    for r in t.pop("rows"):
        val = f"{r['value']:g} {r['unit'] or ''}" if r["value"] is not None else (r["value_text"] or "")
        print(f"{r['verdict']:20} {r['company']} | {r['metric']} | {r['status']} | {val} | {r['period']} | "
              f"{r['title']}\n{'':21}\"{r['quote'][:160]}\"" + (f"\n{'':21}-> {r['verdict_reason']}"
                                                              if r["verdict"] != "supported" else ""))
    print("TOTAL:", json.dumps({k: round(v, 6) if isinstance(v, float) else v for k, v in t.items()}))
    return 0


# ---------------------------------------------------------------- reading

COLS = ("id", "company", "company_id", "metric", "status", "value", "unit", "value_text", "period", "title", "quote",
        "source_id", "chunk_id", "publisher", "document", "url", "published_at", "learned_at")


def listing(conn, company: str | None = None, metric: str | None = None, limit: int = 50) -> list[dict]:
    cid = link_company(company_names(conn), company) if company else None
    return [dict(zip(COLS, r)) for r in conn.execute(f"""
        SELECT {', '.join(COLS)} FROM approved_fin_facts
        WHERE (%(c)s::text IS NULL OR company_id = %(cid)s OR company ILIKE '%%' || %(c)s || '%%')
          AND (%(m)s::text IS NULL OR metric = %(m)s)
        ORDER BY coalesce(published_at, learned_at) DESC, id LIMIT %(n)s""",
                                                             {"c": company, "cid": cid, "m": metric, "n": limit})]


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="agent financials")
    ap.add_argument("cmd", choices=["extract", "run", "list", "dry-run"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--metric", choices=METRICS)
    ap.add_argument("--publisher", default="test")
    ap.add_argument("--title", default="")
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd in ("extract", "run"):
            return extract(conn, a.limit)
        if a.cmd == "dry-run":
            return dry_run(conn, a.arg, a.publisher, a.title)
        rows = listing(conn, a.arg, a.metric, a.limit or 50)
        for r in rows:
            val = f"{r['value']:g} {r['unit'] or ''}" if r["value"] is not None else (r["value_text"] or "")
            print(f"{r['company']:18} {r['metric']:20} {r['status']:11} {val:22} {r['period']:12} {r['title']}\n"
                  f"      \"{r['quote'][:170]}\"  ({r['publisher']}) {r['url']}")
        print(f"{len(rows)} fact(s)")
        return 0
