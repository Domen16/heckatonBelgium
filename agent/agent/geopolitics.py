"""The Geopolitical agent: which documents are about which geopolitical theme, and the verified "signals" in them.

  python -m agent geopolitics classify                 geopolitical themes for every current document (rules, $0)
  python -m agent geopolitics signals [--limit N]      read each theme document once for signals (LLM)
  python -m agent geopolitics run [--no-llm]           classify + signals + recheck (the daily step)
  python -m agent geopolitics recheck                  today's code checks on the visible signals ($0)
  python -m agent geopolitics list [gas_supply] [--region RU] [--kind measure]
  python -m agent geopolitics overview                 per theme: documents, signals, latest signal, why it matters

Themes are topics under the parent 'geopolitics' (migration 45): gas_supply, sanctions_trade, supply_chain,
infrastructure_security, conflict, energy_security. The Topics agent's rules place documents ($0): the title names
the theme, or the text names it at least 3 times. Like the Technology agent, it reads every approved document source
(news feeds included) except TED notices.

A signal is one of:
  event      something that happened: an attack, sabotage, a supply cut, a disruption, an escalation
  measure    a sanction, tariff, ban, export control or emergency rule, adopted or proposed
  agreement  a deal, treaty, memorandum or supply contract between countries, the EU or state companies
  supply     a stated supply figure: import share, volume, storage level, dependence, price
  risk       an official warning or assessment of a threat to energy supply or infrastructure
Code checks, before any model judges the meaning (the Technology agent's checks, reused):
  1. the quote is in the document text
  2. the value and every number in the title are written in the quote (format-agnostic)
  3. the date is written in the quote; dates are never computed
  4. the theme is named in the quote or the document title
  5. the quote or title touches energy (ENERGY_TERMS): an election, a summit or a war with no energy link is not a
     TSO's signal
A value or date not written as such is dropped (the signal stays without it). Then the verifier (gpt-5-mini) checks
the meaning. Countries come from code (country words in quote and title): Belgium, its neighbours and the EU, and the
outside actors RU, UA, CN, US, NO, QA and MIDEAST. "Why it matters to a TSO" is a fixed sentence per theme (WHY),
never a model's interpretation. The model is told never to name people; titles name countries and organisations.
A document already read is never paid for twice.
"""
from __future__ import annotations

import json
import re
import sys
import uuid
from decimal import Decimal

import litellm

from . import citations, llm, technology as tech, topics, verify

PARENT = "geopolitics"
EXCLUDE_PUBLISHERS = tech.EXCLUDE_PUBLISHERS
KINDS = ("event", "measure", "agreement", "supply", "risk")
SAFETY_USD = Decimal("0.02")
DOC_CHARS = 6000
VERSION = "v2"           # a new version reads every theme document again (v2: LNG as ship fuel is not supply)
LABEL = "geopolitics signals " + VERSION + " doc {}"
VERSION_NO = int(VERSION[1:])

# Why each theme matters to a TSO: fixed text, shown next to the verified signals (never written by a model).
WHY = {
    "gas_supply": "Gas plants set the Belgian power price in many hours and help balance the grid: gas supply moves "
                  "power prices and adequacy.",
    "sanctions_trade": "Sanctions and tariffs change fuel prices and the cost and delivery time of grid equipment.",
    "supply_chain": "Transformers, cables, converters and panels depend on scarce materials and few suppliers: the "
                    "lead time and cost of grid projects.",
    "infrastructure_security": "Subsea cables, interconnectors, offshore grids and control systems are targets: the "
                               "physical and cyber security of the grid.",
    "conflict": "Wars move fuel prices and flows, and attacks on grids show what a TSO must be ready for.",
    "energy_security": "EU security-of-supply rules and cross-border deals set what Elia must plan for, and with whom.",
}

# Country words -> code, matched as whole words in the quote and the document title. Belgium, its neighbours and the
# EU come from the Technology agent; the outside actors are added here.
ACTORS = {
    "NO": r"norw\w*|equinor|statnett|norvège|norvégien\w*|norwegen|norwegisch\w*|noorwegen|noors\w*",
    "RU": r"russia\w*|kremlin|moscow|gazprom|rosatom|novatek|russland|russisch\w*|russie|russe\w*|rusland",
    "UA": r"ukrain\w*|kyiv|kiev|ukrenergo|naftogaz|zaporizhzhia|oekraïn\w*",
    "CN": r"china|chinese|beijing|chine|chinois\w*|chinesisch\w*|chinees|chinese",
    "US": r"(?-i:US|USA|U\.S\.|U\.S)|united states|american|washington|états-unis|vereinigte staaten|"
          r"verenigde staten|amerikan\w*|américain\w*",
    "QA": r"qatar\w*|katar\w*",
    "MIDEAST": r"middle east|red sea|hormuz|iran\w*|israel\w*|gaza|houthi\w*|saudi\w*|gulf states|moyen-orient|"
               r"nahost|midden-oosten|mer rouge|rotes meer|rode zee",
}
_ACTOR_PATS = {k: re.compile(rf"(?<![\w-])(?:{v})(?![\w-])", re.I) for k, v in ACTORS.items()}
NEAR = {"NL", "FR", "DE", "LU", "GB", "NO", "EU"}
REGION_NAMES = {"BE": "Belgium", "NL": "Netherlands", "FR": "France", "DE": "Germany", "LU": "Luxembourg",
                "GB": "United Kingdom", "EU": "EU", "NO": "Norway", "RU": "Russia", "UA": "Ukraine", "CN": "China",
                "US": "United States", "QA": "Qatar", "MIDEAST": "Middle East"}

# A geopolitical signal matters to a TSO only if it touches energy. Checked by code on the quote and the signal's title.
ENERGY_TERMS = re.compile(
    r"(?<![\w-])(?:energ\w*|electricit\w*|electric|power (?:grids?|plants?|prices?|supply|sector|system|lines?|"
    r"stations?|cables?|market)|grids?|gas|LNG|oil|crude|pipelines?|cables?|interconnect\w*|[MGT]Wh?|bcm|nuclear|"
    r"uranium|coal|fuels?|renewables?|wind|solar|hydrogen|batter(?:y|ies)|transformers?|copper|lithium|"
    r"rare earths?|raw materials|TSOs?|Elia|50Hertz|TenneT|RTE|Amprion|Fluxys|Equinor|Gazprom|ENTSO-E|ENTSOG|"
    r"Strom\w*|Energie\w*|Gas\w*|Netz\w*|Öl|électri\w*|énergi\w*|gaz|réseaux?|pétrole|elektricit\w*|stroom\w*|"
    r"energie\w*|aardgas|olie)(?![\w-])", re.I)

# Units the model may give, and the words in the text that hold them (a unit outside this map and the Technology
# agent's must itself be written in the quote).
GEO_UNITS = {"bcm": ("bcm", "billion cubic met", "milliards de mètres cubes", "mrd. kubikmeter", "miljard kubieke"),
             "mcm": ("mcm", "million cubic met"), "mtpa": ("mtpa", "million tonnes per annum", "million tons per year"),
             "t": ("tonne", "ton", "t "), "usd billion": ("$", "usd", "dollar"), "usd million": ("$", "usd", "dollar"),
             "usd/bbl": ("$", "usd", "dollar"), "eur/mwh": ("€", "eur", "euro")}


def unit_in(unit: str | None, text: str) -> bool:
    words = GEO_UNITS.get((unit or "").lower().strip())
    if words is None:
        return tech.unit_in(unit, text)
    low = (text or "").lower()
    return any(w in low for w in words)


def regions_of(*texts: str) -> list[str]:
    hay = " ".join(t or "" for t in texts)
    return tech.regions_of(*texts) + [k for k, p in _ACTOR_PATS.items() if p.search(hay)]


# LNG as a SHIP FUEL (dual-fuel vessels, bunkering, fuel tanks) is shipping news, not gas supply: refused by code.
SHIP_FUEL = re.compile(r"(?<![\w-])(?:dual[- ]fuel|LNG[- ](?:powered|fuell?ed|propelled)|bunker\w*|LNG fuel tanks?|"
                       r"\d[\d,.]* ?teu|containerships?|container ships?)(?![\w-])", re.I)


def energy_relevant(*texts: str) -> bool:
    return any(ENERGY_TERMS.search(t or "") for t in texts)


# Infrastructure security is about ENERGY infrastructure: a cyber attack on a battery maker's offices or "systems taken
# offline" (German "vom Netz genommen") is not grid security. The quote or title must name the infrastructure.
GRID_INFRA = re.compile(
    r"(?<![\w-])(?:grids?|power (?:grids?|plants?|stations?|lines?|system|supply)|electricity (?:sector|grids?|"
    r"networks?|system|supply|infrastructure)|energy (?:sector|infrastructure|systems?|networks?)|"
    r"critical (?:energy )?infrastructure|substations?|transmission|interconnect\w*|subsea|undersea|submarine|"
    r"cables?|pipelines?|LNG terminals?|offshore|wind farms?|nuclear|TSOs?|DSOs?|utilit(?:y|ies)|SCADA|(?-i:ICS|OT)|"
    r"control systems?|industrial control|operational technology|Elia|50Hertz|TenneT|RTE|Amprion|Fluxys|"
    r"Stromnetz\w*|Netzbetreiber\w*|Unterseekabel|Pipeline\w*|kritische Infrastruktur\w*|réseaux? électrique\w*|"
    r"câbles?|infrastructures? critiques?|stroomnet\w*|kabels?|kritieke infrastructuur)(?![\w-])", re.I)

# A supply figure needs a number (digits or a number word); a year alone is a date, not a figure.
_NUM_WORDS = r"one|two|three|four|five|six|seven|eight|nine|ten|twelve|dozen|half|third|quarter|double|doubled|tripled"
SUPPLY_NUMBER = re.compile(rf"(?<![\w-])(?:(?!(?:19|20)\d\d(?![\d,.]))\d[\d,.]*|{_NUM_WORDS})(?![\w-])", re.I)
# An analyst's forecast or opinion is not a stated supply figure.
FORECAST = re.compile(r"(?<![\w-])(?:expect\w*|forecast\w*|project(?:ed|ion|ions)|could|might|(?-i:may)|likely|"
                      r"estimat\w*|outlook|predict\w*|anticipat\w*|not a (?:significant )?concern|we think|"
                      r"in our view|analysts?)(?![\w-])", re.I)
# A page breadcrumb ("Home > Energy > Security of supply") or a reporting indicator's definition is not a signal.
BREADCRUMB = re.compile(r"(?:\s[>›»|]\s.*){2,}|^\s*(?:home|accueil|startseite)\s*[>›»|/]", re.I)
INDICATOR = re.compile(r"(?<![\w-])(?:annual|monthly|yearly) number of|performance indicators?|"
                       r"indicators? (?:will|shall) measure", re.I)


def late_check(theme: str, kind: str, quote: str, stitle: str) -> tuple[str | None, str | None]:
    """The v3 code checks (8 Dec, after review of the v2 signals). Run on new readings and, at $0, on the signals
    already visible (`recheck`). Returns (verdict, reason) or (None, None)."""
    both = f"{quote} {stitle}"
    if BREADCRUMB.search(quote):
        return "not_supported", "the quote is a page breadcrumb, not a statement (code check)"
    if INDICATOR.search(quote):
        return "not_supported", "the quote defines a reporting indicator; it reports no event (code check)"
    if theme == "infrastructure_security" and not GRID_INFRA.search(both):
        return "off_topic", "infrastructure security, but no energy infrastructure is named (code check)"
    if kind == "supply" and not SUPPLY_NUMBER.search(quote):
        return "not_supported", "a supply figure needs a number written in the quote (code check)"
    if kind == "supply" and FORECAST.search(quote):
        return "not_supported", "a forecast or opinion is not a stated supply figure (code check)"
    return None, None


# Posts that are not news: skipped before any model call ($0).
SKIP_TITLES = tech.SKIP_TITLES


PROMPT = """You read ONE article or document published by {publisher} on {published}.
List the concrete GEOPOLITICAL SIGNALS it states that matter to Elia, Belgium's electricity transmission system
operator: world events and decisions of states or the EU that change energy supply or energy prices, the cost or
delivery of grid equipment, the security of energy infrastructure, or cross-border energy cooperation.
- event: something that happened (an attack, sabotage, a supply cut, a disruption, an escalation)
- measure: a sanction, tariff, ban, export control or emergency rule adopted or proposed by a government or the EU
- agreement: a deal, treaty, memorandum or supply contract between countries, the EU or state companies
- supply: a stated supply figure (an import share, a volume, a storage level, a dependence, a price)
- risk: an official warning or assessment of a threat to energy supply or energy infrastructure
Return JSON only: {{"signals":[{{"kind":"event|measure|agreement|supply|risk","theme":"one key from the list below",
"title":"one plain line, max 15 words, name the country or organisation",
"value":number or null,"unit":"%|bcm|mcm|mtpa|TWh|GWh|MW|GW|EUR|EUR million|EUR billion|EUR/MWh|USD|USD million|USD billion|USD/bbl|t|units|null",
"date":"YYYY-MM-DD or YYYY-MM or YYYY if a date is written in the quote, else null",
"quote":"10-45 words copied EXACTLY from the text (same language), holding the value and the date"}}]}}
Rules: at most 4 signals, the most important for a TSO in Belgium first; only what the text states (never compute,
convert or guess a value or a date); the value is one number exactly as in the quote; NEVER name people: write
"the US government", "the Russian president", "the European Commission".
NOT signals: opinions, commentary and forecasts by analysts or journalists, company sales or results, events and
webinars, job offers, LNG used as a SHIP FUEL (dual-fuel vessels, bunkering, ship orders), and anything without a
link to energy. An article with none: {{"signals":[]}}.
The title says what THIS signal is in plain words (not the article headline).
THEME KEYS:
{keys}"""


# ---------------------------------------------------------------- classify ($0)

def theme_keys(conn) -> list[str]:
    return [k for (k,) in conn.execute("SELECT key FROM topics WHERE parent = %s ORDER BY key", (PARENT,))]


def _pats(conn, keys=None) -> dict:
    keys = set(keys or theme_keys(conn))
    return {k: v for k, v in topics._patterns(conn).items() if k in keys}


def current_themes(pats, docs, clean) -> dict[int, list[str]]:
    """{source_id: [theme keys]} by TODAY's rules. document_topics is append-only, so a row placed by an older,
    looser keyword list stays there; the agent reads (and pays for) only documents today's rules still place."""
    out: dict[int, list[str]] = {}
    for sid, pub, title, url, published, text in docs:
        found = [k for k, _, _ in topics.rule_topics(pats, title, clean[sid])]
        if found:
            out[sid] = found
    return out


def classify(conn) -> int:
    """Theme topics by rules for every current document. Insert-only and idempotent ($0). Rules see the text without
    the site template (a menu that lists 'Ukraine' on every page is not about Ukraine)."""
    pats = _pats(conn)
    n_docs = n_rows = 0
    docs = tech._docs(conn)
    clean = tech.strip_templates(docs)
    for sid, pub, title, url, published, text in docs:
        found = topics.rule_topics(pats, title, clean[sid])
        for key, conf, ev in found:
            r = conn.execute("""INSERT INTO document_topics (source_id, topic_key, confidence, method, evidence)
                                VALUES (%s,%s,%s,'rule',%s) ON CONFLICT DO NOTHING RETURNING id""",
                             (sid, key, conf, ev)).fetchone()
            n_rows += bool(r)
        n_docs += bool(found)
    print(f"geopolitical themes: {n_docs} documents about a theme, {n_rows} new topic rows ($0)")
    for key, n in conn.execute("""SELECT topic_key, count(*) FROM approved_document_topics
                                  WHERE topic_key IN (SELECT key FROM topics WHERE parent = %s)
                                  GROUP BY 1 ORDER BY 2 DESC""", (PARENT,)):
        print(f"  {key:24} {n} documents")
    return 0


# ---------------------------------------------------------------- code checks

def check(sig: dict, *, keys, pats, title: str, text: str,
          doc_themes: list[str] = ()) -> tuple[dict | None, str | None, str | None]:
    """(row fields, None, None) if the code checks pass, else (partial row, verdict, reason).
    A value (with its unit) or a date that is not written in the quote is dropped; never converted or computed.
    The theme must be named in the quote or the document title; one named in the quote wins over the model's pick."""
    quote = re.sub(r"\s+", " ", str(sig.get("quote") or "")).strip()[:700]
    kind = sig.get("kind") if sig.get("kind") in KINDS else None
    theme = sig.get("theme") if sig.get("theme") in keys else None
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
    if value is not None and not (tech.number_in(value, quote) and unit_in(unit, quote)):
        value = None
    if value is None:
        unit = None
    day, prec = tech.parse_date(sig.get("date"))
    if day and not tech.date_in_quote(day, prec, quote):
        day, prec = None, None
    if theme and not tech.named(pats, theme, quote):
        theme = next((k for k in [*doc_themes, *keys] if tech.named(pats, k, quote)), theme)
    row = {"theme_key": theme, "kind": kind, "title": stitle or title[:200], "value": value, "unit": unit,
           "event_date": day, "date_precision": prec, "quote": quote, "regions": regions_of(quote, title)}
    if not kind or not theme:
        return row, "bad", "kind or theme not in the fixed list"
    if len(quote.split()) < 6 or citations._norm(quote) not in citations._norm(f"{title} {text}"):
        return row, "quote_not_found", "the quote is not in the text"
    stray = [n for n in tech._numbers(stitle) if not tech.tok_in(n, quote)]
    if stray:
        return row, "number_not_in_quote", f"the title's number(s) {', '.join(stray)} are not in the quote"
    if not energy_relevant(quote, stitle):
        return row, "off_topic", "neither the quote nor the title touches energy (code check)"
    if SHIP_FUEL.search(f"{quote} {stitle}"):
        return row, "off_topic", "LNG as a ship fuel (vessels, bunkering) is shipping, not gas supply (code check)"
    if not tech.named(pats, theme, quote, title):
        return row, "not_named", f"the theme ({theme}) is named neither in the quote nor in the document title"
    verdict, reason = late_check(theme, kind, quote, stitle)
    if verdict:
        return row, verdict, reason
    return row, None, None


def recheck(conn) -> int:
    """Re-apply today's code checks to the VISIBLE signals ($0, no model). A signal that fails is not deleted
    (geo_signals is append-only): a correction row with the new verdict supersedes it, in the same reading (same
    run_id and version), so the document's other signals stay visible. Idempotent."""
    rows = conn.execute("""SELECT g.id, g.theme_key, g.source_id, g.chunk_id, g.kind, g.title, g.value, g.unit,
                                  g.event_date, g.date_precision, g.regions, g.quote, g.extractor_model,
                                  g.verifier_model, g.run_id, g.agent_version
                           FROM geo_signals g WHERE g.id IN (SELECT id FROM approved_geo_signals)
                           ORDER BY g.id""").fetchall()
    n = 0
    for (gid, theme, sid, chunk, kind, title, value, unit, day, prec, regions, quote, xm, vm, run_id,
         ver) in rows:
        verdict, reason = late_check(theme, kind, quote, title)
        if not verdict:
            continue
        conn.execute("""INSERT INTO geo_signals (theme_key, source_id, chunk_id, kind, title, value, unit, event_date,
                            date_precision, regions, quote, verdict, verdict_reason, extractor_model, verifier_model,
                            run_id, dedup_key, agent_version, supersedes, correction_reason)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT DO NOTHING""",
                     (theme, sid, chunk, kind, title, value, unit, day, prec, regions, quote, verdict, reason, xm, vm,
                      run_id, f"geo-recheck:{gid}", ver, gid, f"code recheck (v3 rules): {reason}"))
        n += 1
        print(f"  #{gid} [{theme}/{kind}] {title[:70]}  ->  {verdict}: {reason}")
    print(f"recheck: {len(rows)} visible signals, {n} superseded by today's code checks ($0)")
    return 0


def severity(theme: str, kind: str, regions) -> str:
    """Notable when it names Belgium, or is an event / measure about the EU or a neighbour, or an infrastructure
    security event or risk in Europe; major when an infrastructure-security event names Belgium."""
    regions = set(regions or [])
    if theme == "infrastructure_security" and kind == "event" and "BE" in regions:
        return "major"
    if ("BE" in regions or (kind in ("event", "measure") and regions & NEAR)
            or (theme == "infrastructure_security" and kind in ("event", "risk") and regions & (NEAR | {"BE"}))):
        return "notable"
    return "info"


# ---------------------------------------------------------------- signals (LLM)

def _store(conn, row: dict) -> bool:
    r = conn.execute("""INSERT INTO geo_signals (theme_key, source_id, chunk_id, kind, title, value, unit, event_date,
                            date_precision, regions, quote, verdict, verdict_reason, extractor_model, verifier_model,
                            run_id, dedup_key, agent_version)
                        VALUES (%(theme_key)s, %(source_id)s, %(chunk_id)s, %(kind)s, %(title)s, %(value)s,
                                %(unit)s, %(event_date)s, %(date_precision)s, %(regions)s, %(quote)s, %(verdict)s,
                                %(verdict_reason)s, %(extractor_model)s, %(verifier_model)s, %(run_id)s,
                                %(dedup_key)s, %(agent_version)s)
                        ON CONFLICT (dedup_key) DO NOTHING RETURNING id""", row).fetchone()
    return bool(r)


def _sentence(pub: str, doc_title: str, row: dict) -> str:
    parts = [f'{pub} document "{doc_title}" reports: {row["title"]}.']       # the fact only, not our labels
    if row["value"] is not None:
        parts.append(f"Value: {row['value']:g} {row['unit'] or ''}.".replace(" .", "."))
    if row["event_date"]:
        fmt = {"day": "%d %B %Y", "month": "%B %Y", "year": "%Y"}[row["date_precision"]]
        parts.append(f"Date: {row['event_date']:{fmt}}.")
    parts.append(f'Quote: "{row["quote"]}"')
    return " ".join(parts)


def signals(conn, limit: int | None = None) -> int:
    from .__main__ import log, spent_today
    keys = theme_keys(conn)
    descr = dict(conn.execute("SELECT key, description FROM topics WHERE parent = %s", (PARENT,)).fetchall())
    pats = _pats(conn, keys)
    read = {r[0] for r in conn.execute("SELECT question FROM llm_usage WHERE question LIKE %s",
                                       (LABEL.format("") + "%",))}
    docs = tech._docs(conn)
    clean = tech.strip_templates(docs)
    doc_themes = current_themes(pats, docs, clean)
    todo = [d for d in docs if d[0] in doc_themes and LABEL.format(d[0]) not in read
            and not SKIP_TITLES.search(d[2] or "")][: limit or None]
    print(f"geopolitical documents to read: {len(todo)}")
    run_id = uuid.uuid4()
    tot = {"docs": 0, "proposed": 0, "quote_not_found": 0, "number_not_in_quote": 0, "not_named": 0, "off_topic": 0,
           "not_supported": 0, "duplicate": 0, "bad": 0, "supported": 0, "rejected": 0, "extract_usd": 0.0, "verify_usd": 0.0}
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
            if sig.get("theme") not in keys:                   # the document's own theme, if it has one
                sig = {**sig, "theme": (doc_themes.get(sid) or [None])[0]}
            row, verdict, reason = check(sig, keys=keys, pats=pats, title=title, text=text,
                                         doc_themes=doc_themes.get(sid, []))
            tot["proposed"] += 1
            base = {**row, "source_id": sid, "chunk_id": None, "extractor_model": llm.MODEL, "verifier_model": None,
                    "run_id": run_id, "agent_version": VERSION_NO, "verdict_reason": reason,
                    "dedup_key": f"geo{VERSION}:{sid}:{row['kind']}:{row['theme_key']}:"
                                 f"{citations._norm(row['quote'])[:60]}"}
            if verdict == "bad":
                tot["bad"] += 1
                continue
            if not verdict and citations._norm(row["quote"]) in quotes:
                tot["duplicate"] += 1
                continue
            quotes.add(citations._norm(row["quote"]))
            if verdict:
                tot[verdict] = tot.get(verdict, 0) + 1         # a new code-check verdict must never crash the run
                _store(conn, {**base, "verdict": verdict})
                continue
            base["chunk_id"] = topics._chunk_of(conn, sid, row["quote"])
            cands.append(base)
            sents.append(_sentence(pub, title, base))
        if cands:
            v = verify.judge(conn, sents, None, kind="geopolitics", ref=LABEL.format(sid),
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

COLS = ("id", "theme_key", "theme", "kind", "title", "value", "unit", "event_date", "date_precision", "regions",
        "quote", "source_id", "chunk_id", "publisher", "document", "url", "published_at", "learned_at")

# Everyday words for the themes (questions and URLs say "Russia" or "LNG", not "gas_supply").
ALIASES = {"gas": "gas_supply", "lng": "gas_supply", "russian gas": "gas_supply", "gas supply": "gas_supply",
           "sanctions": "sanctions_trade", "tariffs": "sanctions_trade", "trade": "sanctions_trade",
           "cbam": "sanctions_trade", "export controls": "sanctions_trade",
           "rare earths": "supply_chain", "critical raw materials": "supply_chain", "raw materials": "supply_chain",
           "supply chain": "supply_chain", "supply chains": "supply_chain", "china": "supply_chain",
           "sabotage": "infrastructure_security", "cyber": "infrastructure_security",
           "cybersecurity": "infrastructure_security", "subsea cables": "infrastructure_security",
           "security": "infrastructure_security",
           "war": "conflict", "wars": "conflict", "ukraine": "conflict", "middle east": "conflict",
           "red sea": "conflict", "conflicts": "conflict",
           "security of supply": "energy_security", "repowereu": "energy_security", "eu policy": "energy_security"}


def alias(theme: str | None) -> str | None:
    return ALIASES.get((theme or "").strip().lower(), theme)


def resolve_key(conn, theme: str | None) -> str | None:
    """A theme key from a key, a name or one of its keywords ('LNG' -> gas_supply). None = all."""
    if not theme or theme.lower() in ("all", "geopolitics", "geopolitical"):
        return None
    theme = alias(theme)
    r = conn.execute("""SELECT key FROM topics WHERE parent = %(p)s AND (lower(key) = lower(%(t)s)
                            OR lower(name) = lower(%(t)s) OR %(t)s ILIKE ANY (keywords))
                        ORDER BY key LIMIT 1""", {"p": PARENT, "t": theme}).fetchone()
    if r:
        return r[0]
    pats = _pats(conn)
    hits = [k for k in pats if tech.named(pats, k, theme)]
    if hits:
        return hits[0]
    raise ValueError(f"unknown geopolitical theme '{theme}'")


def listing(conn, theme: str | None = None, region: str | None = None, kind: str | None = None,
            since: str | None = None, limit: int = 50) -> list[dict]:
    """Verified signals, newest document first (Belgium first within a day)."""
    key = resolve_key(conn, theme)
    return [dict(zip(COLS, r)) for r in conn.execute(f"""
        SELECT {', '.join(COLS)} FROM approved_geo_signals
        WHERE (%(k)s::text IS NULL OR theme_key = %(k)s) AND (%(r)s::text IS NULL OR upper(%(r)s) = ANY(regions))
          AND (%(kd)s::text IS NULL OR kind = %(kd)s)
          AND (%(s)s::date IS NULL OR coalesce(published_at, learned_at) >= %(s)s::date)
        ORDER BY coalesce(published_at, learned_at) DESC, ('BE' = ANY(regions)) DESC, id
        LIMIT %(n)s""", {"k": key, "r": region, "kd": kind, "s": since, "n": limit})]


def overview(conn) -> list[dict]:
    rows = conn.execute("""
        SELECT t.key, t.name, t.description,
               (SELECT count(*) FROM approved_document_topics d WHERE d.topic_key = t.key) AS documents,
               (SELECT count(*) FROM approved_geo_signals g WHERE g.theme_key = t.key) AS signals,
               (SELECT count(*) FROM approved_geo_signals g WHERE g.theme_key = t.key AND 'BE' = ANY(g.regions))
                   AS signals_be,
               (SELECT max(coalesce(g.published_at, g.learned_at)) FROM approved_geo_signals g
                WHERE g.theme_key = t.key) AS latest
        FROM topics t WHERE t.parent = %s ORDER BY 5 DESC, 4 DESC, t.key""", (PARENT,)).fetchall()
    return [dict(zip(("key", "name", "description", "documents", "signals", "signals_be", "latest"), r),
                 why=WHY.get(r[0])) for r in rows]


def _print(rows):
    for r in rows:
        val = f" {r['value']:g} {r['unit'] or ''}".rstrip() if r["value"] is not None else ""
        when = tech._fmt_date(r)
        print(f"[{r['theme_key']}] {r['kind']:9} {','.join(r['regions']) or '-':14} {r['title']}{val}"
              f"{'  (' + when + ')' if when else ''}\n"
              f"      \"{r['quote'][:170]}\"  ({r['publisher']}"
              f"{', ' + format(r['published_at'], '%d %b %Y') if r['published_at'] else ''}) {r['url']}")
    print(f"{len(rows)} signal(s)")


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="agent geopolitics")
    ap.add_argument("cmd", choices=["classify", "signals", "run", "recheck", "list", "overview"])
    ap.add_argument("theme", nargs="?")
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
        if a.cmd == "recheck":
            return recheck(conn)
        if a.cmd == "run":
            c = classify(conn)
            if not a.no_llm:
                c = signals(conn, a.limit)
            recheck(conn)
            return c
        if a.cmd == "list":
            _print(listing(conn, a.theme, a.region, a.kind, limit=a.limit or 50))
            return 0
        for r in overview(conn):
            print(f"{r['key']:24} {r['name']:38} {r['documents']:3} documents  {r['signals']:3} signals "
                  f"({r['signals_be']} BE)" + (f"  latest {r['latest']:%d %b %Y}" if r["latest"] else ""))
            print(f"{'':24} why: {r['why']}")
        return 0
