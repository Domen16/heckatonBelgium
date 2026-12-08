"""Self-check for what may be a bubble in the knowledge graph (quality.py). Rules only, no database, $0.
Run: docker compose --profile jobs run --rm --entrypoint python agent -m agent.selftest_quality
"""
import sys

from .quality import names_a_rule, problem, publisher_kind
from .resolver import key

results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def flag(name, kind, pubs=frozenset()):
    hit = problem(name, kind, pubs)
    return hit[0] if hit else None


# people and job titles: never bubbles
for n in ("Valérie Vandegaart", "Benoît Gerkens", "Dan Jørgensen", "Commissioner Jørgensen",
          "managing director of balancing service provider", "Minister for Energy"):
    check(f"person: {n}", flag(n, "organisation") == "person_or_role", flag(n, "organisation"))
# companies that look like two names stay
for n in ("Engie Electrabel", "Fluxys Belgium", "Clean Energy Wire", "Eustream", "50Hertz", "TenneT"):
    check(f"company kept: {n}", flag(n, "organisation") is None, problem(n, "organisation"))

# places, descriptions, roles, e-mail addresses, web pages
# (places are kept since ontology v1: see selftest_ontology)
for n, k in (("market participants", "organisation"),
             ("consultation publique", "regulation"), ("Consultation", "regulation"), ("NRAs", "regulator"),
             ("Politique en matière de vie privée", "regulation"), ("Cookie policy", "regulation"),
             ("consult.3276@creg.be", "organisation"), ("data centres", "organisation"), ("Directive", "regulation"),
             ("€150,000", "organisation")):
    check(f"not a thing: {n} ({k})", flag(n, k) == "not_an_entity", problem(n, k))

# specific rules stay, even in lower case
for n in ("Directive (EU) 2024/1711", "Decision (B)658E/99", "CACM", "RfG", "REMIT", "Public Procurement Act",
          "arrêté royal du 28 avril 2021", "prd2773", "network code on demand response",
          "article 16, eighth paragraph of Regulation (EU) 2019/943", "Clean Energy Package"):
    check(f"rule kept: {n}", flag(n, "regulation") is None, problem(n, "regulation"))
check("'network codes' (plural) is not one rule", not names_a_rule("network codes"))

# products are never judged by their spelling; a lower-case publisher is still a publisher
check("product kept: aFRR", flag("aFRR", "product") is None)
check("publisher kept: electrive", flag("electrive", "organisation", frozenset({"electrive"})) is None)

# publishers: regulators are regulators, the press and TED are organisations
for n, want in (("CREG", "regulator"), ("ACER", "regulator"), ("European Commission", "regulator"),
                ("Elia", "tso"), ("TED", "organisation"), ("pv magazine", "organisation"),
                ("WindEurope", "organisation"), ("electrive", "organisation")):
    check(f"publisher kind: {n} -> {want}", publisher_kind(n) == want, publisher_kind(n))

# a kind written into a name is not part of it, so the resolver merges REGULATOR_CREG into CREG
check("REGULATOR_CREG has the key of CREG", key("REGULATOR_CREG") == key("CREG"), key("REGULATOR_CREG"))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
