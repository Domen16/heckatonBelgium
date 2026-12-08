"""What may be a bubble in the knowledge graph. Code only ($0), shared by the extractor (checked before a
line is stored) and by `python -m agent graph clean` (for bubbles already in the graph).

A bubble is a NAMED organisation, regulator, grid operator, product, rule, place, commodity, technology or project.
Places ("France", "Flanders", "North Sea") are KEPT since ontology v1 (2026-12-08): they matter for geopolitics and
grid planning, and common/ontology.py types them as country or region. Not a bubble:
  - a person or a job title ("Valérie Vandegaart", "Commissioner Jørgensen", "managing director of ...")
  - a description or a role ("market participants", "consultation publique", "data centres", "Gas/H2 DSOs")
  - a rule without a name ("Consultation", "Politique en matière de vie privée": a privacy page)
  - an e-mail address, a link or a page of a website (cookies, privacy, legal notice)
  - a value ("€150,000", "8 countries": see resolver.is_value)
And a publisher is a regulator only if it is one: the trade press and TED publish, they do not regulate.
"""
from __future__ import annotations

import re

from common import ontology
from common.names import norm

# energy regulators and the public authorities that make energy law (normalised names)
REGULATORS = {norm(n) for n in (
    "CREG", "ACER", "CWaPE", "VREG", "BRUGEL", "E-Control", "ÚRSO", "Slovak energy regulator", "Ofgem",
    "Bundesnetzagentur", "BNetzA", "CRE", "ACM", "ARERA", "CNMC", "Energimarknadsinspektionen", "Utilitatsregulator",
    "European Commission", "European Parliament", "European Council", "Council of the EU", "Council of the European Union",
    "DG ENER", "Commission de Régulation de l'Électricité et du Gaz")}
TSOS = {norm(n) for n in ("Elia", "Elia Transmission Belgium", "50Hertz", "TenneT", "RTE", "Amprion", "TransnetBW",
                          "Statnett", "Energinet", "Swissgrid", "APG", "Fingrid", "Svenska kraftnät", "Red Eléctrica",
                          "Terna", "PSE", "ČEPS", "SEPS", "MAVIR", "Eirgrid", "National Grid ESO")}

PLACES = {norm(n) for n in (
    "Belgium", "France", "Germany", "Netherlands", "the Netherlands", "Luxembourg", "Poland", "Spain", "Portugal",
    "Italy", "Austria", "Switzerland", "Denmark", "Sweden", "Norway", "Finland", "Ireland", "United Kingdom", "UK",
    "Czech Republic", "Czechia", "Slovakia", "Hungary", "Romania", "Bulgaria", "Greece", "Croatia", "Slovenia",
    "Estonia", "Latvia", "Lithuania", "Europe", "EU", "European Union", "Flanders", "Wallonia", "Brussels",
    "North Sea", "Baltic Sea")}

# descriptions that keep coming back with a capital letter
GENERIC = {norm(n) for n in (
    "Consultation", "Public consultation", "Consultation publique", "Période de consultation", "Openbare raadpleging",
    "Privacy policy", "Politique en matière de vie privée", "Cookie policy", "Terms of use", "Disclaimer",
    "NRAs", "TSOs", "DSOs", "Member States", "Market participants", "Market parties", "Stakeholders", "Council",
    "Government", "The Agency", "Regulator", "Regulators", "Consumers", "Generators", "Suppliers")}

TITLE = re.compile(
    r"^(?:commissioner|minister|mr|mrs|ms|dr|prof|president|vice[- ]president|ceo|cfo|cto|chair(?:man|woman)?|"
    r"director|secretary|head of|spokes(?:person|man|woman)|managing director|state secretary)\b"
    r"|\b(?:managing director|chief executive|minister for|commissioner for)\b", re.I)

# first names seen in energy documents; with the name's shape this keeps "Engie Electrabel" a company
FIRST_NAMES = {norm(n) for n in (
    "Valérie", "Benoît", "Koen", "Laurent", "Andreas", "Kadri", "Dan", "Tinne", "Mathieu", "Marie", "Pierre", "Jean",
    "Jan", "Peter", "Pieter", "Frank", "Christian", "Thomas", "Michael", "Maria", "Anna", "Sophie", "Julie", "Sarah",
    "Hans", "Klaus", "Stefan", "Markus", "Lukas", "Jonas", "Lars", "Henrik", "Anders", "Ursula", "Teresa", "Kristian",
    "Ditte", "Dirk", "Geert", "Bart", "Wim", "Luc", "Marc", "Philippe", "François", "Nicolas", "Olivier", "Catherine",
    "Isabelle", "Nathalie", "Christine", "Elke", "Inge", "Annelies", "Chris", "David", "James", "John", "Paul", "Mark",
    "Martin", "Simon", "Alexander", "Christophe", "Frédéric", "Thierry", "Bernard", "Patrick", "Didier", "Michel")}
_TITLE_CASE = re.compile(r"^[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’-]+$")


def publisher_kind(name: str) -> str:
    """The kind of bubble a document publisher is: regulator, tso, or (press, TED, associations) organisation."""
    n = norm(name)
    return "regulator" if n in REGULATORS else "tso" if n in TSOS else "organisation"


def looks_like_person(name: str) -> bool:
    """'Valérie Vandegaart': two or three title-case words starting with a known first name."""
    toks = name.split()
    return 2 <= len(toks) <= 3 and all(_TITLE_CASE.match(t) for t in toks) and norm(toks[0]) in FIRST_NAMES


def names_a_rule(name: str) -> bool:
    """A rule has a title or a number: a digit, an acronym, or a capitalised word after the first."""
    toks = re.findall(r"[\w'’-]+", name)
    return (any(ch.isdigit() for ch in name)
            or any(sum(c.isupper() for c in t) >= 2 for t in toks)          # CACM, REMIT, RfG
            or any(t[:1].isupper() for t in toks[1:])
            or bool(EU_INSTRUMENT.search(name)) or bool(NAMED_INSTRUMENT.match(name.strip())))


# EU instruments usually written in lower case: "network code on demand response", "framework guideline on ..."
EU_INSTRUMENT = re.compile(r"\b(?:network code|framework guideline)\b(?!s)", re.I)
# A named instrument without a number, in any case: two or more words, then what it is ("cyber resilience act",
# "electricity market design reform", "Grid Action Plan"). One word before is too vague ("governance framework").
NAMED_INSTRUMENT = re.compile(
    r"^(?:[\w'’-]+\s+){2,9}(?:act|directive|regulation|code|guideline|methodology|package|strategy|action plan|plan|"
    r"reform|mechanism|roadmap|pact|deal|initiative|programme|program)(?:\s+(?:for|on|of|in)(?:\s+[\w'’-]+){1,4})?$",
    re.I)


def problem(name: str, kind: str, publishers: frozenset[str] = frozenset()) -> tuple[str, str] | None:
    """(flag, reason) when NAME may not be a bubble of KIND; None when it may. Flags: person_or_role, not_an_entity."""
    from .resolver import is_value
    n = (name or "").strip().strip("\"'“”‘’")
    if not n:
        return "not_an_entity", "empty name"
    if kind in ("document", "event"):
        return None
    if is_value(n):
        return "not_an_entity", f"'{n}' is a value (amount, date or count), not a thing"
    if TITLE.search(n) or (kind in ("organisation", "regulator", "tso") and looks_like_person(n)):
        return "person_or_role", f"'{n}' is a person or a job title, not an organisation; companies and public bodies only"
    junk = ontology.not_an_entity(n)
    if junk:
        return "not_an_entity", junk
    if ontology.place_of(n):
        return None                     # a country or a region: kept, typed by the ontology
    if kind in ("product", "place", "commodity", "technology"):
        return None
    if norm(n) in GENERIC:
        return "not_an_entity", f"'{n}' is a general word, not a named thing"
    # lower case: a description or a role; but "arrêté royal du 28 avril 2021", "prd2773" and
    # "network code on demand response" are specific rules (a number, or an EU instrument)
    specific_rule = kind == "regulation" and (any(ch.isdigit() for ch in n) or bool(EU_INSTRUMENT.search(n))
                                              or bool(NAMED_INSTRUMENT.match(n)))
    if n[:1].islower() and norm(n) not in publishers and not specific_rule:
        return "not_an_entity", f"'{n}' is a description or a role, not a named thing"
    if kind == "regulation" and not names_a_rule(n):
        return "not_an_entity", f"'{n}' does not name a specific rule (no title, number or acronym)"
    return None


def publishers(conn) -> frozenset[str]:
    """Normalised names of the approved sources' publishers ('electrive', 'pv magazine' are written in lower case)."""
    return frozenset(norm(r[0]) for r in conn.execute("SELECT DISTINCT publisher FROM approved_sources WHERE publisher IS NOT NULL"))
