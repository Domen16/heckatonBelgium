"""The energy intelligence ontology: what kind of thing a graph entity is, its canonical id, and what a line means.

Code only ($0), no database. Shared by the agent (classification, quality checks) and the API (filters, wiki pages).
The same type and relation keys are stored in migration 46 (entity_types, relation_types); selftest_ontology checks
that the two lists agree.

  classify("Belgique", "organisation")            -> Classification(type="country", country="BE", ...)
  classify("pv magazine", "regulator")             -> Classification(type="media", ...)   a publisher is not a regulator
  canonical_key("EU DSO Entity", "association")    -> "association:eu-dso-entity"
  references("Projet de décision (B)1109/13")      -> {"1109/13"}
  relation_status("supported", "extracted")        -> "verified"

Rules, in order: a curated name (gazetteers below, in English, French, Dutch and German) > the companies agent's
typing (org_types) > name patterns (government, association, project ...) > the stored kind. Nothing is guessed from
outside knowledge at run time: every curated name below is a fact about the name, written down once.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from common.names import norm

# ------------------------------------------------------------------ the taxonomy
# key: (label, family, description). Families group the types in filters: actor, place, market, thing, rule,
# information, signal.
TYPES: dict[str, tuple[str, str, str]] = {
    "company":                ("Company", "actor", "A named company (utility, developer, manufacturer, trader)"),
    "tso":                    ("Transmission system operator", "actor", "Operates a high-voltage transmission grid"),
    "dso":                    ("Distribution system operator", "actor", "Operates a distribution grid"),
    "regulator":              ("Energy regulator", "actor", "National or EU energy regulatory authority"),
    "eu_institution":         ("EU institution", "actor", "Commission, Parliament, Council and their services"),
    "government_body":        ("Government body", "actor", "Government, ministry or public administration"),
    "association":            ("Association or network body", "actor", "Industry association, EU network body"),
    "market_operator":        ("Market or coordination operator", "actor", "Power exchange, NEMO, auction office, RCC"),
    "media":                  ("Media or publication platform", "actor", "Trade press and publication platforms"),
    "research_body":          ("Research body", "actor", "Research centre, university, think tank"),
    "organisation":           ("Organisation (unclassified)", "actor", "A named organisation not yet typed further"),
    "country":                ("Country", "place", "A country (ISO 3166 code)"),
    "region":                 ("Region", "place", "A region, sea basin, bidding zone or political union"),
    "market":                 ("Market", "market", "A traded market timeframe (day-ahead, intraday)"),
    "market_product":         ("Market product", "market", "A balancing or market product (aFRR, mFRR, FCR)"),
    "commodity":              ("Commodity", "thing", "A traded or supplied commodity (gas, hydrogen, copper)"),
    "technology":             ("Technology", "thing", "An energy technology (HVDC, batteries, heat pumps)"),
    "infrastructure_project": ("Infrastructure project", "thing", "A named grid, interconnector or plant project"),
    "regulation":             ("Regulation", "rule", "A law, network code, guideline or methodology"),
    "regulatory_document":    ("Regulatory document", "information", "A consultation, draft decision, position paper, report"),
    "document":               ("Document", "information", "A published document from an approved source"),
    "topic":                  ("Topic", "information", "A subject from the topics agent's list"),
    "event":                  ("Event", "signal", "A dated event (data alert, decision, incident)"),
    "risk":                   ("Risk", "signal", "A verified risk signal (geopolitics, supply)"),
    "opportunity":            ("Opportunity", "signal", "A verified opportunity signal (technology, market)"),
}
FAMILIES = ("actor", "place", "market", "thing", "rule", "information", "signal")

# ------------------------------------------------------------------ relations
# The ontology's relation types. Stored lines keep their own predicate (lower case, as the extractor wrote it);
# RELATION_OF maps each predicate to one ontology type and says whether the line reads the other way round
# ("CREG publishes X" is "X PUBLISHED_BY CREG").
RELATION_TYPES: dict[str, tuple[str, str]] = {
    "SUPPLIES":         ("supplies", "A supplies a commodity, product or service to B"),
    "PRODUCES":         ("produces", "A produces a commodity or output"),
    "DEPENDS_ON":       ("depends on", "A depends on B (supply, technology, approval)"),
    "LOCATED_IN":       ("located in", "A is located in a country or region"),
    "OPERATES_IN":      ("operates in", "A operates in a country, region or market"),
    "CONNECTED_TO":     ("connected to", "A is physically connected to B (grid, interconnector, pipeline)"),
    "INVESTS_IN":       ("invests in", "A invests in a project or company"),
    "REGULATED_BY":     ("regulated by", "A is decided, approved, consulted on or fined by B"),
    "AFFECTS":          ("affects", "A (a rule, event or decision) affects B"),
    "OWNS":             ("owns", "A owns B"),
    "PARTICIPATES_IN":  ("participates in", "A participates in a market, project or body"),
    "USES_TECHNOLOGY":  ("uses technology", "A uses a technology"),
    "PUBLISHED_BY":     ("published by", "A document is published by B"),
    "SUPPORTED_BY":     ("supported by", "A (a project, position or rule) is supported by B"),
    "ABOUT":            ("about", "A document or rule is about B"),
    "MENTIONS":         ("mentions", "A document names B (weakest link)"),
}
# predicate -> (relation type, reads inverted?)
RELATION_OF: dict[str, tuple[str, bool]] = {
    # the original nine predicates (migration 18)
    "publishes": ("PUBLISHED_BY", True),
    "decides_on": ("REGULATED_BY", True),
    "approves": ("REGULATED_BY", True),
    "consults_on": ("REGULATED_BY", True),
    "fines": ("REGULATED_BY", True),
    "applies_to": ("AFFECTS", False),
    "concerns": ("ABOUT", False),
    "about_product": ("ABOUT", False),
    "mentions": ("MENTIONS", False),
    # the ontology's own predicates (migration 46), one per type
    **{k.lower(): (k, False) for k in RELATION_TYPES if k not in ("ABOUT", "MENTIONS")},
}
NEW_PREDICATES = tuple(k.lower() for k in RELATION_TYPES if k not in ("ABOUT", "MENTIONS"))

# How sure a line is. confirmed: written by code from the source's own metadata (publisher -> document, the text names
# aFRR). verified: proposed by the extractor model, the quote found in the text by code AND judged supported by a
# second model. unverified: the verifier said "partly". inferred: no line states it; the two are named together in
# several documents (computed on read, never stored). rejected: hidden everywhere, kept for the audit.
STATUS_CONFIDENCE = {"confirmed": 1.0, "verified": 0.9, "unverified": 0.5, "inferred": 0.4, "rejected": 0.0}


def relation_status(verdict: str, origin: str | None = None) -> str:
    if verdict == "by_code":
        return "confirmed"
    if verdict == "supported":
        return "verified"
    if verdict in ("partly", "not_verified"):
        return "unverified"
    return "rejected"


def inferred_confidence(shared_documents: int) -> float:
    """Two entities named together in N documents, with no line between them: weak, capped below 'unverified'."""
    return round(min(0.2 + 0.05 * shared_documents, 0.45), 2)


# ------------------------------------------------------------------ gazetteers
# Countries: ISO code -> names in English, French, Dutch, German (and the usual short forms).
COUNTRIES: dict[str, tuple[str, ...]] = {
    "BE": ("Belgium", "Belgique", "België", "Belgien", "Belgian"),
    "NL": ("Netherlands", "the Netherlands", "Pays-Bas", "Nederland", "Niederlande", "Holland"),
    "FR": ("France", "Frankrijk", "Frankreich"),
    "DE": ("Germany", "Allemagne", "Duitsland", "Deutschland"),
    "LU": ("Luxembourg", "Luxemburg"),
    "GB": ("United Kingdom", "UK", "Great Britain", "Royaume-Uni", "Verenigd Koninkrijk", "Vereinigtes Königreich"),
    "IE": ("Ireland", "Irlande", "Ierland", "Irland"),
    "DK": ("Denmark", "Danemark", "Denemarken", "Dänemark"),
    "NO": ("Norway", "Norvège", "Noorwegen", "Norwegen"),
    "SE": ("Sweden", "Suède", "Zweden", "Schweden"),
    "FI": ("Finland", "Finlande", "Finnland"),
    "PL": ("Poland", "Pologne", "Polen"),
    "CZ": ("Czechia", "Czech Republic", "Tchéquie", "Tsjechië", "Tschechien"),
    "SK": ("Slovakia", "Slovaquie", "Slowakije", "Slowakei"),
    "AT": ("Austria", "Autriche", "Oostenrijk", "Österreich"),
    "CH": ("Switzerland", "Suisse", "Zwitserland", "Schweiz"),
    "IT": ("Italy", "Italie", "Italië", "Italien"),
    "ES": ("Spain", "Espagne", "Spanje", "Spanien"),
    "PT": ("Portugal",),
    "HU": ("Hungary", "Hongrie", "Hongarije", "Ungarn"),
    "RO": ("Romania", "Roumanie", "Roemenië", "Rumänien"),
    "BG": ("Bulgaria", "Bulgarie", "Bulgarije", "Bulgarien"),
    "GR": ("Greece", "Grèce", "Griekenland", "Griechenland"),
    "HR": ("Croatia", "Croatie", "Kroatië", "Kroatien"),
    "SI": ("Slovenia", "Slovénie", "Slovenië", "Slowenien"),
    "EE": ("Estonia", "Estonie", "Estland"),
    "LV": ("Latvia", "Lettonie", "Letland", "Lettland"),
    "LT": ("Lithuania", "Lituanie", "Litouwen", "Litauen"),
    "UA": ("Ukraine", "Oekraïne"),
    "RU": ("Russia", "Russie", "Rusland", "Russland"),
    "TR": ("Turkey", "Türkiye", "Turquie", "Turkije", "Türkei"),
    "US": ("United States", "USA", "US", "États-Unis", "Verenigde Staten", "Vereinigte Staaten"),
    "CN": ("China", "Chine"),
    "QA": ("Qatar",),
    "DZ": ("Algeria", "Algérie", "Algerije", "Algerien"),
    "AZ": ("Azerbaijan", "Azerbaïdjan", "Azerbeidzjan", "Aserbaidschan"),
    "JP": ("Japan", "Japon"),
    "IN": ("India", "Inde", "Indien"),
    "AU": ("Australia", "Australie", "Australië", "Australien"),
}
# Regions: key -> (names, the country it lies in or None)
REGIONS: dict[str, tuple[tuple[str, ...], str | None]] = {
    "EU": (("European Union", "EU", "Union européenne", "Europese Unie", "Europäische Union"), None),
    "EUROPE": (("Europe", "Europa"), None),
    "BE-VLG": (("Flanders", "Flandre", "Vlaanderen", "Flandern", "Flemish Region"), "BE"),
    "BE-WAL": (("Wallonia", "Wallonie", "Wallonië", "Wallonien", "Walloon Region"), "BE"),
    "BE-BRU": (("Brussels", "Bruxelles", "Brussel", "Brussels-Capital Region"), "BE"),
    "NORTH-SEA": (("North Sea", "Mer du Nord", "Noordzee", "Nordsee", "North Seas"), None),
    "BALTIC-SEA": (("Baltic Sea", "Mer Baltique", "Oostzee", "Ostsee"), None),
    "CWE": (("Central West Europe", "CWE"), None),
    "CORE": (("Core region", "Core CCR", "Core capacity calculation region"), None),
    "NORDICS": (("Nordics", "Nordic countries", "Scandinavia"), None),
}
COMMODITIES = ("electricity", "natural gas", "gas", "LNG", "liquefied natural gas", "hydrogen", "green hydrogen",
               "renewable hydrogen", "biomethane", "biogas", "coal", "oil", "crude oil", "uranium", "copper", "lithium",
               "nickel", "cobalt", "rare earths", "rare earth elements", "aluminium", "steel", "silicon", "polysilicon",
               "EU ETS allowances", "carbon allowances", "EUA", "CO2 allowances", "ammonia", "e-fuels")
TECHNOLOGIES = ("offshore wind", "onshore wind", "wind power", "solar PV", "photovoltaics", "solar power",
                "battery storage", "battery energy storage system", "BESS", "pumped hydro", "pumped storage",
                "heat pumps", "heat pump", "electrolysers", "electrolyzers", "electrolysis", "HVDC", "HVAC",
                "smart meters", "smart metering", "EV charging", "electric vehicles", "vehicle-to-grid", "V2G",
                "small modular reactors", "SMR", "nuclear power", "carbon capture and storage", "CCS",
                "demand response", "dynamic line rating", "grid-forming inverters", "phase shifting transformers",
                "STATCOM", "synchronous condensers", "data centres", "superconducting cables")

# Named actors whose type is not visible from the name. Normalised names.
_ACTORS: dict[str, str] = {}


def _add(type_key: str, *names: str):
    for n in names:
        _ACTORS[norm(n)] = type_key


_add("tso", "Elia", "Elia Transmission Belgium", "Elia System Operator", "Elia Group", "Elia Asset", "50Hertz",
     "TenneT", "TenneT TSO", "RTE", "Réseau de Transport d'Électricité", "Amprion", "TransnetBW", "Statnett",
     "Energinet", "Swissgrid", "APG", "Austrian Power Grid", "Fingrid", "Svenska kraftnät", "Red Eléctrica", "REE",
     "Terna", "PSE", "ČEPS", "CEPS", "SEPS", "MAVIR", "EirGrid", "National Grid ESO", "NESO", "Creos", "Litgrid",
     "AST", "Elering", "Fluxys", "Fluxys Belgium", "GRTgaz", "Gasunie", "Open Grid Europe")
_add("dso", "Fluvius", "ORES", "Sibelga", "RESA", "AIEG", "AIESH", "REW", "Enedis", "Stedin", "Liander", "Enexis",
     "Westnetz", "E.ON Energy Networks")
_add("regulator", "CREG", "ACER", "CWaPE", "VREG", "BRUGEL", "E-Control", "ÚRSO", "Ofgem", "Bundesnetzagentur",
     "BNetzA", "CRE", "ACM", "ARERA", "CNMC", "Energimarknadsinspektionen", "Utilitatsregulator", "ILR",
     "Commission de Régulation de l'Électricité et du Gaz", "Slovak energy regulator")
_add("eu_institution", "European Commission", "European Parliament", "European Council", "Council of the EU",
     "Council of the European Union", "DG ENER", "DG COMP", "DG GROW", "European Investment Bank", "EIB",
     "Commission européenne", "Europese Commissie", "Parlement européen")
_add("association", "ENTSO-E", "ENTSOG", "EU DSO Entity", "DSO Entity", "European DSO Entity", "E.DSO",
     "Eurelectric", "WindEurope", "SolarPower Europe", "Hydrogen Europe", "smartEn", "Energy Storage Europe",
     "EASE", "FEBEG", "ODE", "EDORA", "BOP", "Belgian Offshore Platform", "IFIEC", "Eurogas", "Europex", "CEDEC",
     "GEODE", "Eurochambres", "BusinessEurope", "Gas Infrastructure Europe", "GIE", "Febeliec")
_add("market_operator", "EPEX SPOT", "EPEX", "Nord Pool", "JAO", "Joint Allocation Office", "EEX", "ICE Endex",
     "Coreso", "TSCNET", "TSCNET Services", "Baltic RCC", "Nordic RCC", "SEleNe CC", "NEMO Committee", "Belpex",
     "OMIE", "GME")
_add("media", "pv magazine", "pv magazine Deutschland", "pv magazine France", "pv magazine International",
     "electrive", "Clean Energy Wire", "Energy Monitor", "TED", "Tenders Electronic Daily", "Montel", "Argus",
     "ICIS", "Reuters", "Bloomberg", "Euractiv", "Politico Europe", "Recharge", "Windpower Monthly", "L'Echo",
     "De Tijd")
_add("research_body", "JRC", "Joint Research Centre", "EnergyVille", "VITO", "Fraunhofer ISE", "Agora Energiewende",
     "Ember", "IEA", "International Energy Agency", "IRENA", "Bruegel", "Federal Planning Bureau",
     "Planbureau", "ENTSO-E Research")
_add("government_body", "Spanish Government", "Federal Public Service Economy", "FPS Economy", "SPF Economie",
     "FOD Economie", "Belgian Government", "Federal Government", "Flemish Government", "Walloon Government",
     "Bundesregierung", "BMWK")
_add("company", "Engie", "Engie Electrabel", "Electrabel", "Luminus", "TotalEnergies", "Eneco", "Ørsted", "Orsted",
     "RWE", "EDF", "Vattenfall", "Iberdrola", "Siemens Energy", "Hitachi Energy", "GE Vernova", "Prysmian", "NKT",
     "Nexans", "Jan De Nul", "DEME", "Parkwind", "Northland Power", "Otary", "Equinor", "Gazprom", "GIGA Storage",
     "Allego", "Fluence", "Tesla", "Ampeco", "Statkraft", "Uniper")

# Places that are well-known projects, not countries.
PROJECT = re.compile(
    r"\b(?:interconnector|island|link|hvdc|offshore (?:platform|grid|hub|zone)|converter|substation|ventilus|"
    r"boucle du hainaut|alegro|nautilus|tritonlink|neuconnect|nemo link|princess elisabeth|stevin|mog ?2?|"
    r"modular offshore grid|borwin|dolwin|sylwin|corridor|pipeline|lng terminal|storage facility|power station|"
    r"nuclear power plant|wind farm|windpark|solar park|data centre campus)\b", re.I)
GOVERNMENT = re.compile(
    r"\b(?:government|ministry|minist[eè]re?|ministerie|ministerium|federal public service|service public f[eé]d[eé]ral|"
    r"federale overheidsdienst|regierung|gouvernement|regering|cabinet of)\b", re.I)
ASSOCIATION = re.compile(r"\b(?:association|federation|f[eé]d[eé]ration|federatie|verband|alliance|council of|"
                         r"platform|network of|entity)\b", re.I)
RESEARCH = re.compile(r"\b(?:university|universit[eé]|universiteit|institute|institut|research centre|"
                      r"research center|think tank|laboratory|observatory)\b", re.I)
MEDIA = re.compile(r"\b(?:magazine|journal|news|times|monitor|wire|daily|review|gazette)\b", re.I)
COMPANY = re.compile(r"\b(?:sa|nv|bv|srl|sprl|gmbh|ag|se|ltd|plc|inc|llc|spa|s\.a\.|n\.v\.|b\.v\.)\.?$", re.I)

# A legal instrument: something with legal force. A regulatory document: something published about one.
INSTRUMENT = re.compile(
    r"\b(?:regulation|directive|act|code|network code|guideline|methodology|law|loi|wet|gesetz|décret|decreet|"
    r"arrêté|besluit|ordonnance|statute|statutes|rules?|terms and conditions|t&c|package|framework)\b", re.I)
REG_DOCUMENT = re.compile(
    r"\b(?:consultation|raadpleging|projet de d[eé]cision|draft decision|ontwerpbeslissing|position paper|report|"
    r"rapport|study|[eé]tude|studie|note|opinion|avis|recommendation|review|assessment|plan|roadmap|strategy|"
    r"proposal|white paper|green paper|monitoring|quarterly|annual|communication)\b", re.I)
DECISION = re.compile(r"\b(?:d[eé]cision|decision|beslissing|beschluss)\b", re.I)
MARKETS = {norm(n) for n in ("day-ahead", "intraday", "day-ahead market", "intraday market", "forward market",
                             "balancing market", "capacity market")}


def _lookup(table: dict[str, tuple[str, ...]]) -> dict[str, str]:
    return {norm(n): code for code, names in table.items() for n in names}


_COUNTRY = _lookup(COUNTRIES)
_REGION = {norm(n): k for k, (names, _) in REGIONS.items() for n in names}
_COMMODITY = {norm(n) for n in COMMODITIES}
_TECH = {norm(n) for n in TECHNOLOGIES}


@dataclass(frozen=True)
class Classification:
    type: str
    country: str | None      # ISO code for countries; the country a region lies in; None otherwise
    reason: str              # why, in one line (shown in the wiki and the audit)
    confidence: float        # 1.0 curated name, 0.8 pattern, 0.6 fallback from the stored kind

    @property
    def family(self) -> str:
        return TYPES[self.type][1]


def _bare(n: str) -> str:
    """A normalised name without legal forms at either end."""
    toks = n.split()
    while len(toks) > 1 and toks[-1] in _LEGAL:
        toks.pop()
    while len(toks) > 1 and toks[0] in _LEGAL:
        toks.pop(0)
    return " ".join(toks)


def place_of(name: str) -> tuple[str, str] | None:
    """('country', 'BE') or ('region', 'BE-VLG') when NAME is a known place, in any of its languages."""
    n = norm(name)
    if n in _COUNTRY:
        return "country", _COUNTRY[n]
    if n in _REGION:
        return "region", _REGION[n]
    return None


ORG_TYPE_MAP = {"company": "company", "public_body": "government_body", "publication": "media",
                "asset": "infrastructure_project"}


def classify(name: str, kind: str, org_type: str | None = None) -> Classification:
    """The ontology type of a graph entity. kind is the stored kind (migration 18); org_type the companies agent's."""
    n = norm(name or "")
    if kind == "document":
        return Classification("document", None, "a document from an approved source", 1.0)
    if kind == "event":
        return Classification("event", None, "a dated event (data alert)", 1.0)
    p = place_of(name)
    if p:
        t, code = p
        country = code if t == "country" else REGIONS[code][1]
        return Classification(t, country, f"'{name}' is a known {t} ({code})", 1.0)
    if kind == "product":
        if n in MARKETS:
            return Classification("market", None, "a market timeframe", 1.0)
        return Classification("market_product", None, "a balancing or market product", 1.0)
    if n in _COMMODITY or kind == "commodity":
        return Classification("commodity", None, f"'{name}' is a commodity", 1.0 if n in _COMMODITY else 0.8)
    if n in _TECH or kind == "technology":
        return Classification("technology", None, f"'{name}' is a technology", 1.0 if n in _TECH else 0.8)
    bare = _bare(n)                          # "Fluxys Belgium SA" is "Fluxys Belgium"
    hit = n if n in _ACTORS else bare if bare in _ACTORS else None
    if hit:
        return Classification(_ACTORS[hit], None, f"'{name}' is a known {TYPES[_ACTORS[hit]][0].lower()}", 1.0)
    if kind == "project":
        return Classification("infrastructure_project", None, "stored as a project", 0.8)
    if kind == "regulation":
        return _rule(name)
    if org_type in ORG_TYPE_MAP:
        t = ORG_TYPE_MAP[org_type]
        return Classification(t, None, f"the companies agent typed it '{org_type}'", 0.8)
    for rx, t in ((GOVERNMENT, "government_body"), (RESEARCH, "research_body"), (PROJECT, "infrastructure_project"),
                  (ASSOCIATION, "association"), (MEDIA, "media"), (COMPANY, "company")):
        if rx.search(name):
            return Classification(t, None, f"the name reads as a {TYPES[t][0].lower()} ('{rx.search(name).group(0)}')", 0.8)
    if kind == "tso":
        return Classification("tso", None, "stored as a grid operator", 0.6)
    if kind == "regulator":
        # the old publisher rule stored press and platforms as regulators: only a curated regulator stays one
        return Classification("organisation", None, "stored as a regulator but not a known regulator: needs review", 0.4)
    return Classification("organisation", None, "a named organisation, not typed further", 0.6)


def _rule(name: str) -> Classification:
    """A legal instrument (regulation) or a document about one (regulatory_document), with or without a number."""
    if REG_DOCUMENT.search(name) and not re.search(r"\b(?:regulation|directive|act)\s*(?:\(e[uc]\))?\s*(?:no\.?\s*)?\d", name, re.I):
        w = REG_DOCUMENT.search(name).group(0)
        return Classification("regulatory_document", None, f"a named regulatory document ('{w}')", 0.8)
    if DECISION.search(name) and references(name):
        return Classification("regulatory_document", None, "a numbered decision", 0.8)
    if INSTRUMENT.search(name) or references(name):
        return Classification("regulation", None, "a legal instrument (title or number)", 0.8)
    return Classification("regulation", None, "stored as a regulation", 0.6)


# ------------------------------------------------------------------ identifiers
_REF = re.compile(r"(?<![\w])(?:prd|pc|tc|b|c|e|z)?\s*\(?(?:b|prd|e|z)?\)?\s*(\d{2,}[a-z]?(?:\s*[/_.-]\s*[a-z]?\d+[a-z]?)*)", re.I)
_YEAR = re.compile(r"^(?:19|20)\d{2}$")


def references(name: str) -> set[str]:
    """Reference numbers in a rule's or document's name: 'Projet de décision (B)1109/13' -> {'1109/13'},
    'Directive (EU) 2024/1711' -> {'2024/1711'}, 'PRD658E/96' -> {'658e/96'}. A year alone is not a reference."""
    out = set()
    for m in _REF.finditer(name or ""):
        r = re.sub(r"\s+", "", m.group(1).lower()).replace("_", "/").replace("-", "/").replace(".", "/")
        if _YEAR.match(r) or len(re.sub(r"\D", "", r)) < 3:
            continue
        out.add(r)
    return out


def refs_conflict(a: str, b: str) -> bool:
    """Both names carry reference numbers and none is shared: two different documents or rules."""
    ra, rb = references(a), references(b)
    return bool(ra and rb and not (ra & rb))


_LEGAL = {"sa", "nv", "bv", "bvba", "sprl", "srl", "gmbh", "ag", "se", "ltd", "plc", "inc", "llc", "spa", "oy", "ab",
          "asa", "kg"}
_PREFIX = re.compile(r"^(?:the|eu|eus|european|europe ?s|europes|union ?s)\s+")
# Curated other names of one thing: normalised alias -> canonical normalised name.
SAME_AS = {norm(a): norm(b) for a, b in (
    ("DSO Entity", "EU DSO Entity"), ("European DSO Entity", "EU DSO Entity"),
    ("Entity for distribution system operators", "EU DSO Entity"),
    ("Elia Transmission Belgium", "Elia"), ("Elia System Operator", "Elia"), ("Elia Group", "Elia"),
    ("Joint Research Centre", "JRC"), ("Tenders Electronic Daily", "TED"), ("Joint Allocation Office", "JAO"),
    ("International Energy Agency", "IEA"), ("Austrian Power Grid", "APG"),
    ("Commission de Régulation de l'Électricité et du Gaz", "CREG"),
    ("Commission for Electricity and Gas Regulation", "CREG"),
    ("Agency for the Cooperation of Energy Regulators", "ACER"),
    ("Commission européenne", "European Commission"), ("Europese Commissie", "European Commission"),
)}


def slug(name: str) -> str:
    n = norm(name)
    n = SAME_AS.get(n, n)
    toks = n.split()
    while len(toks) > 1 and toks[-1] in _LEGAL:
        toks.pop()
    while len(toks) > 1 and toks[0] in _LEGAL:
        toks.pop(0)
    s = " ".join(toks)
    s = SAME_AS.get(s, s)
    if len(s.split()) > 2:                   # "Europe's Circular Economy Act" = "EU Circular Economy Act"
        s = _PREFIX.sub("", s)
    return s.replace(" ", "-")[:80] or "unnamed"


def canonical_key(name: str, type_key: str, country: str | None = None) -> str:
    """A stable id that does not depend on database ids: 'country:BE', 'tso:elia', 'regulation:2019/943'."""
    if type_key == "country" and country:
        return f"country:{country}"
    if type_key == "region":
        p = place_of(name)
        if p:
            return f"region:{p[1]}"
    if type_key in ("regulation", "regulatory_document"):
        refs = sorted(references(name))
        if refs and type_key == "regulation":
            art = re.match(r"^\s*(?:art(?:icle|ikel|\.)?)\s*(\d+)", name, re.I)   # a part is not the whole
            return f"regulation:{refs[0]}" + (f"#art{art.group(1)}" if art else "")
    fam = TYPES[type_key][1]
    prefix = "org" if fam == "actor" else type_key     # actors share one space: a TSO is not a second 'Elia'
    s = slug(name)
    if type_key in ("document", "event"):
        # a title is its identity: the slug is cut for readability, so the full title's hash keeps the 2022 and
        # 2023 editions of a long report apart
        full = norm(name)
        if len(full) > 80:
            s = f"{s}~{hashlib.sha1(full.encode()).hexdigest()[:8]}"
    return f"{prefix}:{s}"


# ------------------------------------------------------------------ what may not be an entity
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
URL = re.compile(r"^(?:https?://|www\.)|\.(?:pdf|html?|aspx?|php)$", re.I)
WEB_PAGE = re.compile(
    r"^cookies?$|\b(?:cookies? (?:policy|settings|notice|statement|preferences)|privacy(?: policy| notice| statement)?|terms (?:of use|and conditions of use)|"
    r"legal notice|disclaimer|mentions l[eé]gales|vie priv[eé]e|politique de confidentialit[eé]|gegevensbescherming|"
    r"datenschutz(?:erkl[aä]rung)?|impressum|sitemap|newsletter|subscribe|contact us|contact form|read more|"
    r"accessibility statement)\b", re.I)
_ROLE_WORDS = {"dso", "dsos", "tso", "tsos", "nra", "nras", "operator", "operators", "supplier", "suppliers",
               "consumer", "consumers", "producer", "producers", "generator", "generators", "member", "members",
               "member state", "member states", "stakeholder", "stakeholders", "participant", "participants",
               "parties", "party", "states", "authorities", "authority", "regulators", "utilities", "households", "customers",
               "companies", "developers", "investors", "aggregators", "associations", "networks", "entities"}
_QUALIFIERS = {"gas", "electricity", "power", "energy", "hydrogen", "h2", "gas h2", "and", "or", "the", "all", "other",
               "local", "national", "european", "eu", "renewable", "offshore", "onshore", "market", "system",
               "distribution", "transmission", "balancing", "grid", "network", "relevant", "concerned", "large",
               "small", "industrial", "domestic", "our", "their", "its", "of", "new", "existing", "eligible"}


def generic_role(name: str) -> bool:
    """'DSOs', 'Gas/H2 DSOs', 'gas and hydrogen DSOs', 'market participants': a group, not one named organisation."""
    toks = norm(name).split()
    if not toks:
        return False
    last = toks[-1]
    if last not in _ROLE_WORDS and " ".join(toks[-2:]) not in _ROLE_WORDS:
        return False
    return all(t in _QUALIFIERS or t in _ROLE_WORDS for t in toks)


def not_an_entity(name: str) -> str | None:
    """Why NAME is not a business entity (an address, a web page, a group of roles), or None."""
    n = (name or "").strip()
    if EMAIL.search(n):
        return f"'{n}' is an e-mail address, not an organisation"
    if URL.search(n):
        return f"'{n}' is a link or a file name, not an organisation"
    if WEB_PAGE.search(n) and len(n.split()) <= 6:
        return f"'{n}' is a page of a website (cookies, privacy, legal), not a thing"
    if generic_role(n):
        return f"'{n}' is a group of roles, not one named organisation"
    return None


STORED_KIND = {"regulator": "regulator", "eu_institution": "regulator", "government_body": "regulator", "tso": "tso",
               "regulation": "regulation", "regulatory_document": "regulation", "market": "product",
               "market_product": "product", "country": "place", "region": "place", "document": "document",
               "event": "event"}


def kind_fit(kind: str, type_key: str) -> int:
    """2: the stored kind is the one this type should have; 1: not contradictory; 0: contradictory (a publisher
    stored as a regulator). Used to choose which of two duplicates stays."""
    want = STORED_KIND.get(type_key, "organisation")
    if kind == want:
        return 2
    if kind == "regulator" and want != "regulator":
        return 0
    return 1


# ------------------------------------------------------------------ advice for the review queue
def review_advice(a_name: str, a_kind: str, b_name: str, b_kind: str, method: str,
                  a_org_type: str | None = None, b_org_type: str | None = None) -> tuple[str, str]:
    """(accept | reject | unsure, why) for a queued pair. Advice only: an approver decides (the database refuses
    anyone else). 'a' would disappear into 'b'."""
    if method == "kind" and norm(a_name) == norm(b_name):
        c = classify(a_name, b_kind, a_org_type)
        if c.type in ("regulator", "eu_institution"):
            return "reject", f"'{a_name}' is a {TYPES[c.type][0].lower()}: keep it a regulator"
        return "accept", f"'{a_name}' is a {TYPES[c.type][0].lower()} ({c.reason}), not a regulator"
    for n in (a_name, b_name):
        why = not_an_entity(n)
        if why:
            return "reject", why + "; it is flagged by the cleanup instead"
    if refs_conflict(a_name, b_name):
        return "reject", f"different reference numbers ({', '.join(sorted(references(a_name)))} / " \
                         f"{', '.join(sorted(references(b_name)))}): two documents"
    ca, cb = classify(a_name, a_kind, a_org_type), classify(b_name, b_kind, b_org_type)
    ka, kb = canonical_key(a_name, ca.type, ca.country), canonical_key(b_name, cb.type, cb.country)
    if ka == kb:
        return "accept", f"same canonical id {ka}"
    if ca.family != cb.family:
        if method == "kind":         # the extractor stored one of them as the wrong kind: that is the question here
            return "unsure", (f"stored as different kinds ({TYPES[ca.type][0].lower()} / {TYPES[cb.type][0].lower()}); "
                              f"one may be mis-stored: read both pages")
        return "reject", f"different kinds of thing ({TYPES[ca.type][0].lower()} / {TYPES[cb.type][0].lower()})"
    return "unsure", "names alike, no rule decides: read both pages"
