"""Self-check for the Infrastructure & procurement agent (TED). No network, no writes, $0.
The notices below are trimmed copies of real TED API answers (6 Dec 2026).
Run: docker compose run --rm --entrypoint python collector -m collector.selftest_ted
"""
import datetime as dt
import os

import psycopg

from . import detect, ted

results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


CALL = {"publication-number": "779151-2026", "notice-type": "cn-standard", "publication-date": "2026-11-09+01:00",
        "buyer-name": {"fra": ["Elia Asset"], "eng": ["Elia Asset"]}, "buyer-country": ["BEL", "BEL"],
        "notice-title": {"eng": "Belgium – Busbars – Framework agreement - Busbar Protection (BBP) cubicles - 2029-2037"},
        "classification-cpv": ["31211110", "31211110"], "total-value": 9000000, "total-value-cur": ["EUR"],
        "deadline-receipt-tender-date-lot": ["2027-01-07Z", "2026-12-20+01:00"]}
AWARD = {"publication-number": "656901-2026", "notice-type": "can-standard", "publication-date": "2026-09-23+02:00",
         "buyer-name": {"eng": ["Elia Asset"]}, "buyer-country": ["BEL"],
         "notice-title": {"eng": "Belgium – Printed matter and related products – Indicators plates 2025"},
         "winner-name": {"fra": ["Hofman Signalisation SA"], "eng": ["Hofman Signalisation SA/NV"]},
         "total-value": 0, "contract-conclusion-date": ["2026-07-01+02:00"]}
OTHER = {"publication-number": "806249-2026", "notice-type": "cn-standard", "publication-date": "2026-11-19+01:00",
         "buyer-name": {"ita": ["Comune di Sant&#039;Elia Fiumerapido"]}, "buyer-country": ["ITA"],
         "notice-title": {"ita": "Italy – Collection agency services – GARA"}}
LOTS = {"publication-number": "636123-2026", "notice-type": "cn-standard", "publication-date": "2026-09-16+02:00",
        "buyer-name": {"deu": ["50Hertz Transmission GmbH: Contracting Entity for Lots 1-5",
                               "Elia Asset S.A.: Contracting Entity for Lot 6"]}, "buyer-country": ["DEU", "BEL"],
        "notice-title": {"eng": "Germany, Belgium – Water transport services – Cable Jointing"},
        "estimated-value-glo": ["752000000"], "estimated-value-cur-glo": ["EUR"]}

p = ted.parse(CALL, "elia_group")
check("call: buyer, country, title (English), CPV de-duplicated",
      p["buyer"] == "Elia Asset" and p["country"] == "BEL" and p["title"].startswith("Belgium – Busbars")
      and p["cpv_codes"] == ["31211110"], p)
check("call: the earliest lot deadline, value as stated, link to the English notice",
      p["deadline"] == dt.date(2026, 12, 20) and p["value"] == 9e6 and p["currency"] == "EUR"
      and p["url"] == "https://ted.europa.eu/en/notice/779151-2026/html", (p["deadline"], p["value"], p["url"]))
a = ted.parse(AWARD, "elia_group")
check("award: winner (English) and contract date; value 0 means 'not stated'",
      a["winner"] == "Hofman Signalisation SA/NV" and a["award_date"] == dt.date(2026, 7, 1) and a["value"] is None,
      (a["winner"], a["award_date"], a["value"]))
check("the document text says 'No value stated' instead of 0", "No value stated" in ted.document_text(a),
      ted.document_text(a))
lots = ted.parse(LOTS, "elia_group")
check("buyer names lose their 'contracting entity for lot' tails; global estimate used",
      lots["buyers"] == ["50Hertz Transmission GmbH", "Elia Asset S.A."] and lots["value"] == 752e6, lots)
lst = {"key": "elia_group", "buyer_pattern": r"^(Elia|50Hertz)\b"}
kept = ted.keep([CALL, AWARD, OTHER, LOTS], lst)
check("fuzzy TED match 'Sant'Elia' is dropped by the code filter; Elia / 50Hertz kept",
      sorted(kept) == ["636123-2026", "656901-2026", "779151-2026"], sorted(kept))
both = ted.keep([CALL], {"key": "grid_equipment"}, dict(kept))
check("a notice found by two lists is stored once, with both reasons",
      not both and kept["779151-2026"]["matched"] == ["elia_group", "grid_equipment"], (both, kept["779151-2026"]))
check("regions for alerts: BEL, DEU -> BE, DE", detect._regions("BEL, DEU") == ["BE", "DE"])

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
src = conn.execute("""SELECT id, status, allowed_domains, config->>'adapter' FROM source_registry
                      WHERE publisher = 'TED'""").fetchone()
check("the TED source is in the registry, fenced to api.ted.europa.eu", src and src[2] == ["api.ted.europa.eu"]
      and src[3] == "ted_search", src)
n_all = conn.execute("SELECT count(*) FROM procurement_notices").fetchone()[0]
n_ok = conn.execute("SELECT count(*) FROM approved_procurement_notices").fetchone()[0]
check(f"nothing collected before approval (status {src[1]}): {n_all} stored, {n_ok} approved",
      src[1] == "approved" or n_all == 0, (src[1], n_all))
ch = detect.procurement_deadline(conn, {"days_ahead": 14}) + detect.procurement_award(conn, {"max_age_days": 60})
check("the detector reads only approved notices", src[1] == "approved" or ch == [], ch)

# scope (grid only) and merged versions
def sc(buyer, cpv):
    return ted.scope({"buyer": buyer, "raw": {"classification-cpv": cpv}})
check("scope: a grid operator's notice is kept whatever the CPV (Elia, printed matter)", sc("Elia Asset", ["22000000"])[0])
check("scope: a DSO (Netze BW) is kept", sc("Netze BW GmbH", ["45232221"])[0])
check("scope: grid equipment as the main CPV from another buyer is kept (transformers)", sc("GEKA mbH", ["31170000"])[0])
check("scope: a hospital's electrical fitting work is out, with a reason",
      not sc("Universitätsklinikum Düsseldorf", ["45311200", "31214000"])[0]
      and "not grid equipment" in sc("Universitätsklinikum Düsseldorf", ["45311200", "31214000"])[1])
check("scope: a grid CPV from a school / municipality buyer is out (in-house electrics)",
      not sc("Wissenschaftsstadt Darmstadt", ["45232221"])[0])
check("scope: the main CPV is the FIRST code (a school with a power-line code further down is out)",
      not sc("Eigenbetrieb Da-Di-Werk, Gebäudemanagement", ["45214200", "45231400"])[0])
check("scope: rail track (DB Netz, signalling cable) is not a grid operator",
      not sc("DB Netz AG (Bukr 16)", ["45234100", "45231400"])[0] and not sc("DB InfraGO AG", ["31321700"])[0])
if src[1] == "approved" and n_all:
    unscored = conn.execute("""SELECT count(*) FROM procurement_notices p WHERE NOT EXISTS
                               (SELECT 1 FROM procurement_scope s WHERE s.notice_id = p.notice_id)""").fetchone()[0]
    check("every stored notice has a scope decision (nothing deleted)", unscored == 0, unscored)
    dup = conn.execute("""SELECT count(*) FROM (SELECT tender_key FROM current_procurement_notices
                          GROUP BY tender_key HAVING count(*) > 1) x""").fetchone()[0]
    check("one row per tender in current_procurement_notices (corrections merged, newest wins)", dup == 0, dup)
    bad = conn.execute("""SELECT count(*) FROM current_procurement_notices c JOIN procurement_notices o
                          ON o.notice_id = ANY(c.version_ids) WHERE o.published_at > c.published_at""").fetchone()[0]
    check("the shown version is the newest one", bad == 0, bad)
    dd = conn.execute("""SELECT count(*) FROM (SELECT baseline->>'first_notice_id' FROM approved_changes
                         WHERE rule = 'procurement_deadline' AND NOT coalesce((baseline->>'withdrawn')::boolean, false)
                         GROUP BY 1, baseline->>'deadline' HAVING count(*) > 1) x""").fetchone()[0]
    check("one deadline alert per tender", dd == 0, dd)
for rule in ("procurement_deadline", "procurement_award"):
    check(f"rule {rule} is registered", conn.execute("SELECT 1 FROM change_rules WHERE name = %s",
                                                     (rule,)).fetchone() is not None)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
