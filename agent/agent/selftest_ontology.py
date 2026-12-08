"""Self-check for the ontology (common/ontology.py) and the entity rules that use it. Rules only, no database, $0.
Run: docker compose --profile jobs run --rm --entrypoint python agent -m agent.selftest_ontology
 or, from market-radar/: PYTHONPATH=agent;. python -m agent.selftest_ontology   (also checks migration 46's lists)
"""
import pathlib
import re
import sys

from common import ontology as o

from .quality import problem
from .resolver import compare

results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def t(name, kind, org_type=None):
    return o.classify(name, kind, org_type).type


# countries and regions are kept and typed, in four languages
for n, kind, code in (("Belgium", "organisation", "BE"), ("Belgique", "organisation", "BE"), ("België", "regulation", "BE"),
                      ("Deutschland", "organisation", "DE"), ("Poland", "regulator", "PL"), ("UK", "organisation", "GB")):
    c = o.classify(n, kind)
    check(f"country: {n} -> {code}", c.type == "country" and c.country == code, c)
    check(f"country key: {n}", o.canonical_key(n, c.type, c.country) == f"country:{code}", o.canonical_key(n, c.type, c.country))
for n, want in (("Flanders", "BE"), ("Vlaanderen", "BE"), ("North Sea", None), ("EU", None), ("European Union", None)):
    c = o.classify(n, "organisation")
    check(f"region: {n}", c.type == "region" and c.country == want, c)
check("EU and European Union share one id", o.canonical_key("EU", "region") == o.canonical_key("European Union", "region"))
for n in ("France", "Flanders", "North Sea", "Poland"):
    check(f"place is not flagged: {n}", problem(n, "organisation") is None, problem(n, "organisation"))

# actors
for n, kind, want in (("Elia", "tso", "tso"), ("50Hertz", "tso", "tso"), ("CREG", "regulator", "regulator"),
                      ("European Commission", "regulator", "eu_institution"), ("Fluvius", "organisation", "dso"),
                      ("pv magazine", "regulator", "media"), ("pv magazine France", "regulator", "media"),
                      ("TED", "regulator", "media"), ("Clean Energy Wire", "regulator", "media"),
                      ("electrive", "regulator", "media"), ("Energy Monitor", "regulator", "media"),
                      ("WindEurope", "regulator", "association"), ("smartEn", "regulator", "association"),
                      ("Energy Storage Europe", "regulator", "association"), ("EU DSO Entity", "regulator", "association"),
                      ("JRC", "regulator", "research_body"), ("Coreso", "regulator", "market_operator"),
                      ("GIGA Storage", "regulator", "company"), ("Spanish Government", "regulator", "government_body"),
                      ("EPEX SPOT", "organisation", "market_operator"), ("Federal Ministry of Economy", "organisation", "government_body"),
                      ("Fluxys Belgium SA", "organisation", "tso"), ("Acme Wind NV", "organisation", "company"),
                      ("Ghent University", "organisation", "research_body"), ("Unknown Thing", "regulator", "organisation")):
    check(f"type: {n} ({kind}) -> {want}", t(n, kind) == want, o.classify(n, kind))
check("companies agent typing is used", t("Some Ventures", "organisation", "company") == "company")

# the 15 publisher corrections: none of them is a regulator
for n in ("TED", "smartEn", "pv magazine", "pv magazine Deutschland", "pv magazine France", "Clean Energy Wire",
          "electrive", "Energy Monitor", "WindEurope", "Energy Storage Europe", "EU DSO Entity", "JRC", "Coreso",
          "GIGA Storage", "Spanish Government"):
    verdict, why = o.review_advice(n, "regulator", n, "organisation", "kind")
    check(f"kind fix advice: {n} -> accept", verdict == "accept", why)
check("kind fix advice: CREG -> reject", o.review_advice("CREG", "regulator", "CREG", "organisation", "kind")[0] == "reject")

# a kind mismatch is the question of a 'kind' pair, not a reason to reject it
for a, ak, b, bk in (("Regional Coordination Centre", "regulation", "RCCs", "organisation"),
                     ("REMIT Quarterly", "regulation", "REMIT Quarterlies", "organisation")):
    check(f"kind pair is unsure, not rejected: {a} / {b}", o.review_advice(a, ak, b, bk, "kind")[0] == "unsure",
          o.review_advice(a, ak, b, bk, "kind"))
# which duplicate stays: the one whose stored kind fits its type
check("CWaPE stored as regulator fits better than as organisation",
      o.kind_fit("regulator", "regulator") > o.kind_fit("organisation", "regulator"))
check("a publisher stored as regulator fits worst", o.kind_fit("regulator", "media") < o.kind_fit("organisation", "media"))

# long titles: two editions of one report keep two ids (the slug is cut at 80 characters)
_t = "Study on the compliance of ELIA TRANSMISSION BELGIUM with the requirements related to the transmission capacity made available for cross-zonal trade in {}"
check("2022 and 2023 editions have different document ids",
      o.canonical_key(_t.format(2022), "document") != o.canonical_key(_t.format(2023), "document"))
check("a short title keeps its plain slug", o.canonical_key("Annual report", "document") == "document:annual-report")
check("SA ELIA TRANSMISSION BELGIUM is Elia", o.canonical_key("SA ELIA TRANSMISSION BELGIUM", "tso") == "org:elia")

# EU DSO Entity / DSO Entity: one canonical id; the e-mail address is not an entity
check("DSO Entity = EU DSO Entity", o.canonical_key("DSO Entity", "association") == o.canonical_key("EU DSO Entity", "association"),
      (o.canonical_key("DSO Entity", "association"), o.canonical_key("EU DSO Entity", "association")))
check("advice: DSO Entity -> EU DSO Entity accept",
      o.review_advice("DSO Entity", "organisation", "EU DSO Entity", "regulator", "spelling")[0] == "accept",
      o.review_advice("DSO Entity", "organisation", "EU DSO Entity", "regulator", "spelling"))
check("Elia Transmission Belgium SA = SA ELIA TRANSMISSION BELGIUM",
      o.canonical_key("Elia Transmission Belgium SA", "tso") == o.canonical_key("SA ELIA TRANSMISSION BELGIUM", "tso"))

# not business entities
for n in ("info@eudsoentity.eu", "consult.3276@creg.be", "https://www.creg.be/fr", "Cookie policy", "Privacy notice",
          "Politique en matière de vie privée", "Datenschutzerklärung", "DSOs", "Gas DSOs", "Gas/H2 DSOs",
          "gas and hydrogen DSOs", "electricity DSOs", "market participants", "Member States", "TSOs"):
    check(f"not an entity: {n}", o.not_an_entity(n) is not None, o.not_an_entity(n))
    check(f"flagged by the rules: {n}", problem(n, "organisation") is not None, problem(n, "organisation"))
for n in ("E.DSO", "EU DSO Entity", "Engie Electrabel", "Gas Infrastructure Europe", "Cookie Monster Energy Ltd Holdings Group"):
    check(f"kept: {n}", o.not_an_entity(n) is None, o.not_an_entity(n))

# named regulatory documents and rules without reference numbers
for n, want in (("Cyber Resilience Act", "regulation"), ("cyber resilience act", "regulation"),
                ("Electricity Market Design reform", "regulation"), ("Clean Energy Package", "regulation"),
                ("Position Paper – North Seas Offshore regional planning and cost-sharing", "regulatory_document"),
                ("Public consultation prd3104", "regulatory_document"), ("Projet de décision (B)3322", "regulatory_document"),
                ("ACER REMIT Quarterly reports", "regulatory_document"), ("Regulation (EU) 2019/943", "regulation"),
                ("Directive (EU) 2024/1711", "regulation"), ("Grid Action Plan", "regulatory_document")):
    check(f"rule type: {n} -> {want}", t(n, "regulation") == want, o.classify(n, "regulation"))
for n in ("cyber resilience act", "electricity market design reform", "the grid action plan for europe"):
    check(f"named rule kept without number: {n}", problem(n, "regulation") is None, problem(n, "regulation"))
for n in ("governance framework", "consultation publique", "Consultation"):
    check(f"unnamed rule still refused: {n}", problem(n, "regulation") is not None, problem(n, "regulation"))
check("Europe's circular Economy Act = EU Circular Economy Act",
      o.canonical_key("Europe’s circular Economy Act", "regulation") == o.canonical_key("EU Circular Economy Act", "regulation"),
      (o.canonical_key("Europe’s circular Economy Act", "regulation"), o.canonical_key("EU Circular Economy Act", "regulation")))
check("numbered regulation id", o.canonical_key("Règlement (UE) 2019/943", "regulation") == "regulation:2019/943",
      o.canonical_key("Règlement (UE) 2019/943", "regulation"))

# reference numbers: different numbers are never duplicates
for a, b in (("Projet de décision 3129", "Projet de décision 2687"), ("Public consultation prd3104", "Public consultation c3199"),
             ("Directive 2024/1788", "Directive (EU) 2024/1711"), ("PRD658E/86", "PRD658E/96"), ("PRD3129", "PRD3029"),
             ("Decision 09-2026", "Decision 10-2025")):
    check(f"refs conflict: {a} / {b}", o.refs_conflict(a, b), (o.references(a), o.references(b)))
    check(f"resolver does not propose: {a} / {b}", compare(a, b) is None, compare(a, b))
    check(f"advice reject: {a} / {b}", o.review_advice(a, "regulation", b, "regulation", "spelling")[0] == "reject")
check("same ref is not a conflict", not o.refs_conflict("Regulation (Regulation (EU) 2019/1020)",
                                                        "Market Surveillance Regulation (Regulation (EU) 2019/1020)"))
check("a year alone is not a reference", o.references("Poland’s 2030 National Energy and Climate Plan") == set(),
      o.references("Poland’s 2030 National Energy and Climate Plan"))
check("Public consultation (no number) vs numbered: no conflict", not o.refs_conflict("Public consultation", "Public consultation prd2899"))

# commodities, technologies, projects, markets
for n, kind, want in (("LNG", "organisation", "commodity"), ("natural gas", "commodity", "commodity"),
                      ("copper", "organisation", "commodity"), ("HVDC", "technology", "technology"),
                      ("battery storage", "organisation", "technology"), ("Princess Elisabeth Island", "organisation", "infrastructure_project"),
                      ("Nautilus Interconnector", "organisation", "infrastructure_project"), ("Ventilus", "project", "infrastructure_project"),
                      ("aFRR", "product", "market_product"), ("day-ahead", "product", "market"),
                      ("Doel 3", "organisation", None)):
    got = t(n, kind, "asset" if n == "Doel 3" else None)
    check(f"type: {n} -> {want or 'infrastructure_project (asset)'}", got == (want or "infrastructure_project"), got)

# relations: every predicate maps to an ontology type; status words
for p in ("publishes", "decides_on", "approves", "consults_on", "fines", "applies_to", "concerns", "about_product",
          "mentions", *o.NEW_PREDICATES):
    check(f"predicate mapped: {p}", p in o.RELATION_OF and o.RELATION_OF[p][0] in o.RELATION_TYPES)
check("publishes reads as PUBLISHED_BY (inverted)", o.RELATION_OF["publishes"] == ("PUBLISHED_BY", True))
check("by_code is confirmed", o.relation_status("by_code") == "confirmed")
check("supported is verified (model + quote + verifier)", o.relation_status("supported", "extracted") == "verified")
check("partly is unverified", o.relation_status("partly") == "unverified")
check("quote_not_found is rejected", o.relation_status("quote_not_found") == "rejected")
check("inferred stays below unverified", o.inferred_confidence(50) < o.STATUS_CONFIDENCE["unverified"])
check("14 ontology relation types asked for are present",
      {"SUPPLIES", "PRODUCES", "DEPENDS_ON", "LOCATED_IN", "OPERATES_IN", "CONNECTED_TO", "INVESTS_IN", "REGULATED_BY",
       "AFFECTS", "OWNS", "PARTICIPATES_IN", "USES_TECHNOLOGY", "PUBLISHED_BY", "SUPPORTED_BY"} <= set(o.RELATION_TYPES))

# code and migration 46 list the same types (only when the repository is there: not inside the agent image)
sql = pathlib.Path(__file__).resolve().parents[2] / "db" / "init" / "46_ontology.sql"
if sql.exists():
    text = sql.read_text(encoding="utf-8")
    block = text.split("INSERT INTO entity_types")[1].split("ON CONFLICT")[0]
    check("migration 46 entity types = code", set(re.findall(r"\('([a-z_]+)', '", block)) == set(o.TYPES),
          set(re.findall(r"\('([a-z_]+)', '", block)) ^ set(o.TYPES))
    block = text.split("INSERT INTO relation_types")[1].split("ON CONFLICT")[0]
    check("migration 46 relation types = code", set(re.findall(r"\('([A-Z_]+)', '", block)) == set(o.RELATION_TYPES))
    block = text.split("INSERT INTO predicate_relation_types")[1].split("ON CONFLICT")[0]
    pairs = {(p, r, inv == "true") for p, r, inv in re.findall(r"\('([a-z_]+)', '([A-Z_]+)', (true|false)\)", block)}
    check("migration 46 predicate mapping = code", pairs == {(p, r, i) for p, (r, i) in o.RELATION_OF.items()},
          pairs ^ {(p, r, i) for p, (r, i) in o.RELATION_OF.items()})
else:
    print("skip  migration 46 comparison (db/init not mounted here)")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
