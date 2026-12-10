"""Builds common/asset_owners.json from the evidence checked on 2026-12-10 (kept so the file can be regenerated)."""
import json, sys

DECREE = "https://www.ejustice.just.fgov.be/cgi/article_body.pl?language=nl&caller=summary&pub_date=26-10-13&numac=2026007488"
DECREE_READ = "https://etaamb.openjustice.be/nl/2026007488.html"
NUC_JV = "https://nuclear.engie-electrabel.be/nl/nieuws/closing-van-de-overeenkomst-tussen-engie-en-de-belgische-overheid"
NUC_HOT = "https://nuclear.engie-electrabel.be/nl/pers/de-belgische-staat-en-engie-groep-zijn-overeengekomen-om-de-beoogde-datum-voor-de-afsluiting"
T1 = "https://nuclear.engie-electrabel.be/nl/kernenergie/de-stopzetting-van-onze-kerncentrales/definitieve-stopzetting-tihange-1"
COO = "https://corporate.engie.be/en/energy/water-reservoir/coo-pumped-storage-power-station"
FLEM = "https://tractebel-engie.com/nl-be/nieuws/engie-inaugurates-belgiums-flemalle-power-plant-supported-by-tractebels-expertise/"
TPOW = "https://www.tessenderlo.com/our-business/t-power"
RENTEL = "https://www.otary.be/en/projects/rentel"
ZAND = "https://www.basf.com/be/en/who-we-are/Group-Companies/BASF-Antwerpen/About-the-site/Partners-on-site"
ESTOR = "https://www.centrica.com/media-centre/news/2020/belgium-s-biggest-battery-park-set-to-open-in-2021/"
ESTOR_HIST = "https://www.socofe.be/participations/estor-lux/historique/"
LUM = "https://www.luminus.be/nl/corporate/energieproductie/thermische-energie/"
LUM_SER = "https://www.luminus.be/nl/corporate/energieproductie/thermische-energie/steg-seraing/"

def dsrc(what="CRM reference scenario 2027, annex table 1.4 (unit, owner, technology, fuel, net MW)"):
    return {"url": DECREE, "readable_copy": DECREE_READ, "what": what, "date": "2026-09-30"}

def ebl(match, unit, tech, fuel, mw, **kw):
    u = {"match": match, "unit": unit, "operator": "Electrabel (ENGIE)", "group": "ENGIE", "url": DECREE,
         "owner": "Engie - Electrabel (as listed in the decree)", "parent": "ENGIE",
         "technology": tech, "fuel": fuel, "capacity_mw": mw, "status": "operating", "confidence": "decree",
         "sources": [dsrc()]}
    u.update(kw)
    return u

def lum(match, unit, tech, fuel, mw, **kw):
    u = {"match": match, "unit": unit, "operator": "Luminus", "group": "Luminus", "url": DECREE,
         "owner": "Luminus (as listed in the decree)", "parent": None,
         "technology": tech, "fuel": fuel, "capacity_mw": mw, "status": "operating", "confidence": "decree+operator",
         "sources": [dsrc(), {"url": LUM, "what": "Luminus: its open-cycle (Angleur, Gent Ham, Izegem) and combined-cycle (Gent Ringvaart, Seraing) plants", "date": "2026-07-07"}],
         "flags": ["parent: EDF ownership of Luminus is not confirmed by a source fetched on 2026-12-10"]}
    u.update(kw)
    return u

units = [
    # ---------------- nuclear: ownership and operation are separate
    {"match": "DOEL 4", "unit": "DOEL 4", "operator": "Electrabel (ENGIE)", "group": "ENGIE", "groups": ["ENGIE"], "url": NUC_JV,
     "owner": "Joint venture owned equally by the Belgian State and ENGIE (since the closing on 14 March 2025); the decree names BE-NUC BV as party to the remuneration agreement, with Luminus",
     "joint_venture": [{"party": "Belgian State", "share": "50%"}, {"party": "ENGIE", "share": "50%"}],
     "parent": "ENGIE / Belgian State", "technology": "NU", "fuel": "nuclear", "capacity_mw": 1026, "status": "operating",
     "operational_responsibility": "Electrabel is the licensed nuclear operator (nucleaire uitbater)",
     "confidence": "operator+decree",
     "sources": [{"url": NUC_JV, "what": "ENGIE Electrabel: Doel 4 and Tihange 3 go into a joint venture owned equally by the Belgian State and ENGIE", "date": "2025-03-14"},
                 dsrc("annex 1.4 lists DOEL 4 with owner 'Engie - Electrabel', 1026 MW; recitals name BE-NUC BV and Luminus in the remuneration agreement of 13 Dec 2023"),
                 {"url": NUC_HOT, "what": "talks on a possible takeover of the nuclear activities by the Belgian State; Heads of Terms date moved to 12 Dec 2026", "date": "2026-11-04"}],
     "flags": ["PENDING: possible takeover of ENGIE's nuclear activities by the Belgian State (Heads of Terms due 12 Dec 2026); ownership may change",
               "the decree's table still lists 'Engie - Electrabel' as owner; the operator's own page says the units are in a 50/50 State-ENGIE joint venture",
               "BE-NUC BV is named in the decree; that it is the 50/50 joint venture is not stated in a fetched source",
               "Luminus is party to the remuneration agreement; its share is not confirmed by a fetched source"]},
    {"match": "TIHANGE 3", "unit": "TIHANGE 3", "operator": "Electrabel (ENGIE)", "group": "ENGIE", "groups": ["ENGIE"], "url": NUC_JV,
     "owner": "Joint venture owned equally by the Belgian State and ENGIE (since the closing on 14 March 2025); the decree names BE-NUC BV as party to the remuneration agreement, with Luminus",
     "joint_venture": [{"party": "Belgian State", "share": "50%"}, {"party": "ENGIE", "share": "50%"}],
     "parent": "ENGIE / Belgian State", "technology": "NU", "fuel": "nuclear", "capacity_mw": 1030, "status": "operating",
     "operational_responsibility": "Electrabel is the licensed nuclear operator (nucleaire uitbater)",
     "confidence": "operator+decree",
     "sources": [{"url": NUC_JV, "what": "ENGIE Electrabel: Doel 4 and Tihange 3 go into a joint venture owned equally by the Belgian State and ENGIE", "date": "2025-03-14"},
                 dsrc("annex 1.4 lists TIHANGE 3 with owner 'Engie - Electrabel', 1030 MW"),
                 {"url": NUC_HOT, "what": "possible State takeover of the nuclear activities; Heads of Terms date moved to 12 Dec 2026", "date": "2026-11-04"}],
     "flags": ["PENDING: possible takeover of ENGIE's nuclear activities by the Belgian State (Heads of Terms due 12 Dec 2026); ownership may change",
               "the decree's table still lists 'Engie - Electrabel' as owner; the operator's own page says the units are in a 50/50 State-ENGIE joint venture",
               "BE-NUC BV identity and Luminus share: see DOEL 4"]},
    {"match": "TIHANGE 1", "also_match": ["TIHANGE 1N", "TIHANGE 1S"], "unit": "TIHANGE 1 (TIHANGE 1N / 1S in the decree)", "operator": "Electrabel (ENGIE)", "group": "ENGIE", "groups": ["ENGIE"], "url": T1,
     "owner": "SEMO (Société belgo-française d'Énergie Nucléaire Mosane), 50% ENGIE / 50% EDF Belgium",
     "joint_venture": [{"party": "ENGIE (Electrabel)", "share": "50%"}, {"party": "EDF Belgium", "share": "50%"}],
     "parent": "ENGIE / EDF", "technology": "NU", "fuel": "nuclear", "capacity_mw": None, "status": "closed",
     "operational_responsibility": "Electrabel (nuclear operator, now in the definitive shutdown phase)",
     "confidence": "operator",
     "sources": [{"url": T1, "what": "Tihange 1, 50% ENGIE and 50% EDF Belgium, permanently disconnected on 30 Sep 2025", "date": "2025-10-01"},
                 dsrc("annex 1.6 (delivery period 2031-2032) lists TIHANGE 1N and TIHANGE 1S; recitals: 'possible availability of Tihange 1' for 2031-2032")],
     "flags": ["HISTORICAL: shut down on 30 Sep 2025; the decree keeps a possible availability for 2031-2032 (scenario, not a decision)",
               "EDF Belgium is not Luminus; the 50% EDF share is not attributed to any tracked company"]},
    {"match": "DOEL", "unit": "other Doel units (Doel 1, 2, 3)", "operator": "Electrabel (ENGIE)", "group": "ENGIE", "url": T1,
     "owner": None, "parent": "ENGIE", "technology": "NU", "fuel": "nuclear", "status": "closed", "confidence": "operator",
     "sources": [{"url": T1, "what": "Doel 1 and Doel 3 are permanently shut down (before Tihange 1, 30 Sep 2025)", "date": "2025-10-01"}],
     "flags": ["HISTORICAL catch-all kept for older outage records; legal owner per unit not verified (Doel 2 status not in a fetched source); DOEL 4 has its own row"]},
    {"match": "TIHANGE", "unit": "other Tihange units (Tihange 2)", "operator": "Electrabel (ENGIE)", "group": "ENGIE", "url": T1,
     "owner": None, "parent": "ENGIE", "technology": "NU", "fuel": "nuclear", "status": "closed", "confidence": "operator",
     "sources": [{"url": T1, "what": "Tihange 2 is permanently shut down (before Tihange 1, 30 Sep 2025)", "date": "2025-10-01"}],
     "flags": ["HISTORICAL catch-all kept for older outage records; legal owner not verified; TIHANGE 1 and TIHANGE 3 have their own rows"]},
    # ---------------- ENGIE (Electrabel) thermal and storage
    {"match": "COO", "also_match": ["COO-TROIS-PONTS"], "unit": "Coo 1-6 (pumped storage)", "operator": "Electrabel (ENGIE)", "group": "ENGIE", "url": COO,
     "owner": "ENGIE (Electrabel); ENGIE Belgium presents it as its own station", "parent": "ENGIE",
     "technology": "pumped storage", "fuel": "water", "capacity_mw": 1089, "status": "operating", "confidence": "decree+operator",
     "sources": [{"url": COO, "what": "ENGIE Belgium: Coo pumped storage, 1,089 MW, in its energy mix since 1972", "date": "2026-12-10"},
                 dsrc("annex 1.7: Coo 1-6, pumping capacity 1161 MW (no owner column for storage)")],
     "flags": ["legal entity not named on the page; the decree's storage table has no owner column"]},
    ebl("AMERCOEUR", "AMERCOEUR 1 GT / ST", "CCGT", "gas", 451),
    ebl("DROGENBOS", "DROGENBOS GT1 / GT2 / ST", "CCGT", "gas", 460),
    ebl("HERDERSBRUG", "HERDERSBRUG GT1 / GT2 / ST", "CCGT", "gas", 480.3),
    ebl("SAINT-GHISLAIN", "SAINT-GHISLAIN STEG", "CCGT", "gas", 385, also_match=["SAINT GHISLAIN", "ST-GHISLAIN", "ST GHISLAIN"]),
    ebl("KNIPPEGROEN", "KNIPPEGROEN STEG", "CL", "gas (steelworks gases)", 305, also_match=["ZELZATE 2 KNIPPEGROEN"],
        flags=["on the ArcelorMittal Gent site; any ArcelorMittal role (gas supply, offtake) is not stated in a fetched source"]),
    ebl("VILVOORDE GT", "VILVOORDE GT", "GT", "gas", 264),
    ebl("RODENHUIZE", "RODENHUIZE 4", "CL", "biomass", None,
        flags=["the decree gives no capacity ('-') for RODENHUIZE 4; operating status unclear"]),
    ebl("FLÉMALLE", "Flémalle NEW", "CCGT", "gas", 890,
        sources=[dsrc("annex 1.4: 'Flémalle NEW', owner Engie - Electrabel, CCGT, 890 MW"),
                 {"url": FLEM, "what": "ENGIE inaugurated its new 875 MW CCGT in Flémalle; available to the grid since 31 Oct 2025 (Tractebel is an ENGIE company)", "date": "2026-09-09"}],
        confidence="decree+operator"),
    ebl("AALTER TJ", "AALTER TJ", "TJ", "oil", 18),
    ebl("BEERSE TJ", "BEERSE TJ", "TJ", "oil", 32),
    ebl("CIERREUX TJ", "CIERREUX TJ", "TJ", "oil", 18),
    ebl("NOORDSCHOTE TJ", "NOORDSCHOTE TJ", "TJ", "oil", 18),
    ebl("ZEDELGEM TJ", "ZEDELGEM TJ", "TJ", "oil", 18),
    ebl("ZEEBRUGGE TJ", "ZEEBRUGGE TJ", "TJ", "oil", 18),
    ebl("ZELZATE TJ", "ZELZATE TJ", "TJ", "oil", 18, flags=["not in the decree's 2031-2032 list (expected to close)"]),
    ebl("MONSANTO LILLO", "MONSANTO LILLO WKK EBL", "CHP", "gas", 43),
    ebl("OORDEREN BAYER", "Oorderen Bayer", "CHP", "gas", 43),
    ebl("ZWIJNDRECHT LANXESS", "Zwijndrecht Lanxess GT", "CHP", "gas", 43, flags=["not in the decree's 2031-2032 list (expected to close)"]),
    ebl("ISVAG", "ISVAG", "IS", "waste", 12, flags=["owner as listed in the decree only; ISVAG is a waste incinerator, so the decree's owner may mean the generation contract holder: not cross-checked"]),
    # ---------------- joint venture
    {"match": "ZANDVLIET POWER", "unit": "ZANDVLIET POWER", "operator": "Electrabel (ENGIE)", "group": "ENGIE", "groups": ["ENGIE", "BASF Antwerpen"], "url": ZAND,
     "owner": "Zandvliet Power NV", "joint_venture": [{"party": "Electrabel (ENGIE)", "share": "50%"}, {"party": "BASF Antwerpen", "share": "50%"}],
     "parent": "ENGIE / BASF", "technology": "CHP (combined cycle)", "fuel": "gas", "capacity_mw": 419, "status": "operating",
     "operational_responsibility": "operated and maintained by Electrabel", "confidence": "decree+partner",
     "sources": [{"url": ZAND, "what": "BASF Antwerpen: Zandvliet Power NV (2002) is a 50/50 joint venture between Electrabel and BASF Antwerpen, operated and maintained by Electrabel", "date": "2026-12-10"},
                 dsrc("annex 1.4: ZANDVLIET POWER, owner Zandvliet Power NV, CHP, 419 MW")]},
    # ---------------- Luminus
    lum("RINGVAART", "RINGVAART STEG", "CCGT", "gas", 385),
    lum("EDF LUMINUS SERAING", "EDF LUMINUS SERAING NEW / TG1 / TG2", "CCGT + GT", "gas", 1185,
        sources=[dsrc("annex 1.4: EDF LUMINUS SERAING NEW (CCGT 885 MW), TG1 and TG2 (GT 150 MW each), owner Luminus"),
                 {"url": LUM_SER, "what": "Luminus builds a new CCGT next to its existing Seraing plant (in service since 1994)", "date": "2026-07-07"}]),
    lum("ANGLEUR", "ANGLEUR TG 31 / 32 / 41 / 42", "GT", "gas", 178),
    lum("HAM 31", "HAM 31", "GT", "gas", 58, also_match=["GENT HAM 31"]),
    lum("HAM 32", "HAM 32", "GT", "gas", 58, also_match=["GENT HAM 32"]),
    lum("HAM GENT", "HAM Gent-GT", "CHP", "gas", 39, also_match=["GENT HAM"]),
    lum("IZEGEM", "IZEGEM", "CHP", "gas", 20),
    # ---------------- TotalEnergies
    {"match": "MARCINELLE ENERGIE", "unit": "MARCINELLE ENERGIE TGV", "operator": "Direct Energie (TotalEnergies group)", "group": "TotalEnergies", "url": DECREE,
     "owner": "Direct Energie (as listed in the decree)", "parent": "TotalEnergies (not confirmed by a fetched source)",
     "technology": "CCGT", "fuel": "gas", "capacity_mw": 413, "status": "operating", "confidence": "decree",
     "sources": [dsrc("annex 1.4: MARCINELLE ENERGIE TGV, owner Direct Energie, CCGT, 413 MW")],
     "flags": ["the decree names Direct Energie; that it belongs to TotalEnergies is not confirmed by a fetched source (no Marcinelle page on corporate.totalenergies.be)"]},
    {"match": "WILMARSDONK TOTAL", "unit": "WILMARSDONK TOTAL GT1 / GT2 / GT3", "operator": "TotalEnergies", "group": "TotalEnergies", "url": DECREE,
     "owner": "TOTAL (as listed in the decree)", "parent": "TotalEnergies", "technology": "CHP", "fuel": "gas", "capacity_mw": 129,
     "status": "operating", "confidence": "decree", "sources": [dsrc("annex 1.4: WILMARSDONK TOTAL GT1-GT3, owner TOTAL, CHP, 43 MW each")]},
    # ---------------- other owners
    {"match": "T-POWER", "also_match": ["T POWER", "TPOWER"], "unit": "T-POWER", "operator": "T-Power NV", "group": "Tessenderlo Group", "url": TPOW,
     "owner": "T-Power NV", "parent": "Tessenderlo Group (100% since October 2018)", "technology": "CCGT", "fuel": "gas", "capacity_mw": 425,
     "status": "operating", "offtaker": "RWE (15-year gas-to-electricity tolling agreement)", "confidence": "decree+parent",
     "sources": [{"url": TPOW, "what": "Tessenderlo Group: owns 100% of T-Power since Oct 2018; 425 MW CCGT in Tessenderlo; tolling agreement with RWE", "date": "2026-12-10"},
                 dsrc("annex 1.4: T-POWER, owner T-Power, CCGT, 425 MW")]},
    {"match": "RENTEL", "unit": "Rentel offshore wind farm (42 turbines)", "operator": "Otary (development and daily management)", "group": "Otary", "url": RENTEL,
     "owner": None, "parent": None, "technology": "offshore wind", "fuel": "wind", "capacity_mw": None, "status": "operating", "confidence": "operator",
     "sources": [{"url": RENTEL, "what": "Otary developed Rentel and 'now takes care of its daily management'; fully operational since late 2018", "date": "2026-12-10"}],
     "flags": ["legal owner (project company and shareholders) not stated on the page", "not in the decree (renewables are not modelled per unit); outage asset name not checked against Elia data"]},
    {"match": "ESTOR-LUX", "also_match": ["ESTOR LUX", "ESTORLUX"], "unit": "EStor-Lux battery park, Bastogne (10 MW / 20 MWh)", "operator": "EStor-Lux; optimised by Centrica Business Solutions (2020)", "group": "EStor-Lux", "url": ESTOR,
     "owner": "EStor-Lux (in 2020: joint venture of Rent-a-Port, Idelux, Socofe and SRIW)",
     "joint_venture": [{"party": "Rent-a-Port", "share": None}, {"party": "Idelux", "share": None}, {"party": "Socofe", "share": None}, {"party": "SRIW", "share": None}],
     "parent": None, "technology": "battery", "fuel": "storage", "capacity_mw": 10, "status": "unresolved", "confidence": "historical",
     "sources": [{"url": ESTOR, "what": "Centrica (2020): EStor-Lux, a JV of Rent-a-Port, Idelux, Socofe and SRIW, builds a 10 MW/20 MWh battery in Bastogne; Centrica operates and optimises it", "date": "2020"},
                 {"url": ESTOR_HIST, "what": "Socofe: EStor-Lux ownership history (NOT READ: the site's TLS certificate failed verification on 2026-12-10)", "date": None}],
     "flags": ["HISTORICAL (2020): current shareholders and the Centrica contract are not verified", "the ownership-history page could not be read (TLS error); not bypassed"]},
]

groups = {
    "ENGIE": {"names": ["ENGIE", "Electrabel", "ENGIE Electrabel", "Engie Belgium"], "url": "https://corporate.engie.be/en/our-ambition"},
    "Luminus": {"names": ["Luminus", "EDF Luminus"], "url": LUM},
    "TotalEnergies": {"names": ["TotalEnergies", "Direct Energie", "TotalEnergies Belgium"], "url": "https://corporate.totalenergies.be/nl/nieuws"},
    "Tessenderlo Group": {"names": ["Tessenderlo Group", "T-Power"], "url": TPOW},
    "Otary": {"names": ["Otary", "Rentel"], "url": RENTEL},
    "BASF Antwerpen": {"names": ["BASF Antwerpen", "BASF Antwerp"], "url": ZAND},
    "EStor-Lux": {"names": ["EStor-Lux", "Estor Lux"], "url": ESTOR},
}

doc = {
    "about": ("Reference list: who owns and who operates the main Belgian generation and storage units named in outage messages "
              "(REMIT, ENTSO-E and Elia outage data carry no owner). Primary source: the ministerial decree of 30 September 2026 "
              "(Belgian Official Journal 13 Oct 2026, numac 2026007488), whose annex lists each thermal unit with its owner as used in "
              "the CRM reference scenario; nuclear, storage, wind and joint ventures are checked against the operators' or partners' own "
              "pages. Checked 2026-12-10. Not collected or verified by the pipeline, so answers label it 'reference list', never a "
              "measured fact. 'operator' runs the unit; 'owner' is the legal owner (the decree's owner column, unless a newer operator or "
              "partner source says otherwise); 'joint_venture' lists the partners; 'flags' mark unresolved, pending or historical points. "
              "Matching: case-, accent- and spacing-insensitive start of the outage's asset name ('match' or 'also_match'), not followed "
              "by a letter; the longest match wins. The outage names were NOT checked against live Elia or ENTSO-E data on 2026-12-10 "
              "(ENTSO-E token refused, Elia's robots.txt disallows the API for this collector); the decree's unit names are Elia's own."),
    "version": 2,
    "checked_on": "2026-12-10",
    "primary_source": {"title": "Ministerieel besluit van 30 september 2026 tot vaststelling van het referentiescenario voor de T-4, T-2 en T-1 veiling in 2027",
                       "url": DECREE, "readable_copy": DECREE_READ, "published": "2026-10-13", "numac": "2026007488"},
    "groups": groups,
    "units": units,
    "unresolved": [
        {"item": "Live outage names", "note": "Not checked against Elia ods202 or ENTSO-E A80 on 2026-12-10: the ENTSO-E token answered 401 and Elia's robots.txt disallows /api/ for this collector. Re-check when Grid Intel's ENTSO-E token works."},
        {"item": "Nuclear ownership", "note": "Possible Belgian State takeover of ENGIE's nuclear activities; Heads of Terms due 12 Dec 2026. Re-check DOEL 4 / TIHANGE 3 after that date."},
        {"item": "BE-NUC BV and Luminus share in Doel 4 / Tihange 3", "note": "Named in the decree's recitals; structure and Luminus share not confirmed by a fetched source."},
        {"item": "Platte Taille 1-4 (pumped storage, 144 MW)", "note": "In the decree's storage table without an owner; no operator source fetched. Left out."},
        {"item": "Luminus parent (EDF)", "note": "Not confirmed by a fetched source; the bare alias 'EDF' was removed from the Luminus group because it attributed French EDF questions to Luminus."},
        {"item": "Short name 'SERAING'", "note": "The old catch-all row 'SERAING' -> Luminus was removed: other assets in Seraing could match it. Luminus' units match on their decree names (EDF LUMINUS SERAING ...)."},
        {"item": "Marcinelle Energie", "note": "Decree owner 'Direct Energie'; its link to TotalEnergies is not confirmed by a fetched source."},
        {"item": "Rentel legal owner", "note": "Otary manages it; the project company's shareholders are not stated on the page."},
        {"item": "EStor-Lux", "note": "Only 2020 evidence; Socofe's history page failed TLS verification (not bypassed)."},
        {"item": "Other decree owners", "note": "Units of owners that are not tracked companies (Indaver, INEOS, Inovyn, Borealis, ExxonMobil, Stora, ...) are not listed."},
    ],
}
# ===================================================================== evidence round 2 (2026-12-10, afternoon)
# Official EU decisions read through the Publications Office's open-data API (CELLAR, by CELEX number): eur-lex.europa.eu
# answered its bot challenge (HTTP 202, empty body) and was not bypassed. news.belgium.be and totalenergies.com answered
# 403 and were not used.
EU_2370 = "https://eur-lex.europa.eu/eli/dec/2025/2370/oj/eng"
EU_2370_READ = "https://publications.europa.eu/resource/celex/32025D2370"
EU_477 = "https://eur-lex.europa.eu/eli/dec_impl/2025/477/oj/eng"
EU_477_READ = "https://publications.europa.eu/resource/celex/32025D0477"
SEC_TOTAL = "https://www.sec.gov/Archives/edgar/data/879764/000163462119000019/ex151.htm"
BSTOR = "https://bstor.be/news/daniel-dobbeni-appointed-as-an-independent-board-member-of-bstor/"
DEME = "https://www.deme-group.com/projects/rentel-offshore-wind-farm"
ELIA_FIXTURE = "collector/collector/fixtures/elia_outages_sample.json (real Elia ods202 records, 2026-12-06, Elia Open Data Licence)"

def eu2370(what):
    return {"url": EU_2370, "readable_copy": EU_2370_READ, "what": what, "date": "2025-02-21 (OJ 16.12.2025)"}

by_match = {u["match"]: u for u in units}
LTO_OWNERSHIP = [
    {"holder": "BE-NUC", "share_pct": 89.807, "group": None,   # a joint venture, NOT an ENGIE company: ENGIE's part is indirect
     "holder_owned_by": [{"party": "Electrabel (ENGIE)", "share_pct": 50, "group": "ENGIE"}, {"party": "Belgian State", "share_pct": 50, "group": None}]},
    {"holder": "Luminus", "share_pct": 10.193, "group": "Luminus"}]
for m in ("DOEL 4", "TIHANGE 3"):
    u = by_match[m]
    u.update({
        "owner": "BE-NUC 89.807% (a joint venture owned 50% by Electrabel and 50% by the Belgian State) and Luminus 10.193%",
        "ownership": LTO_OWNERSHIP, "groups": ["ENGIE", "Luminus"],
        "joint_venture": [{"party": "Electrabel (ENGIE)", "share": "50% of BE-NUC"}, {"party": "Belgian State", "share": "50% of BE-NUC"}],
        "parent": "ENGIE (via Electrabel) and the Belgian State, through BE-NUC; Luminus (EDF group) directly",
        "url": EU_2370,
        "confidence": "EU decision+operator+decree"})
    u["sources"] = [eu2370("BE-NUC, owned 50% by Electrabel and 50% by the Belgian State, owns 89.807% of the LTO units Doel 4 "
                           "and Tihange 3; the remaining 10.193% stays with Luminus; Electrabel remains the nuclear operator"),
                    *[s for s in u["sources"]]]
    u["flags"] = ["PENDING: possible takeover of ENGIE's nuclear activities by the Belgian State (Heads of Terms due 12 Dec 2026); ownership may change",
                  "the decree's table lists 'Engie - Electrabel' as owner (the CRM capacity holder), not the legal owners above",
                  "ENGIE holds NO direct stake: its 44.9035% is indirect (50% of BE-NUC's 89.807%); the Belgian State holds the other 44.9035%; Luminus 10.193% directly; Electrabel operates"]

t1 = by_match["TIHANGE 1"]
t1["ownership"] = [{"holder": "Electrabel (ENGIE)", "share_pct": 50, "group": "ENGIE"}, {"holder": "EDF Belgium", "share_pct": 50, "group": None}]
t1["sources"].insert(0, eu2370("Tihange 1: Electrabel 50%, EDF Belgium 50%; revised deactivation 30 Sep 2025"))
t1["flags"].append("EDF Belgium's 50% is direct, not through Luminus: Tihange 1 is NOT a Luminus unit")
t1["capacity_mw"] = 962
t1["owner"] = "Electrabel (ENGIE) 50%, EDF Belgium 50% (EU decision 2025/2370)"
t1["history"] = [{"date": "1969", "fact": "built for SEMO (Société belgo-française d'Énergie Nucléaire Mosane), owned equally by EDF and Electrabel", "url": T1}]
t1.pop("joint_venture", None)

def closed_unit(match, mw, ownership, groups, closed_on, note):
    return {"match": match, "unit": match, "operator": "Electrabel (ENGIE)", "group": "ENGIE", "groups": groups, "url": EU_2370,
            "owner": " / ".join(f"{o['holder']} {o['share_pct']}%" for o in ownership) + " (as of the 2025 decision)",
            "ownership": ownership, "parent": "ENGIE", "technology": "NU", "fuel": "nuclear", "capacity_mw": mw, "status": "closed",
            "operational_responsibility": "Electrabel (nuclear operator, decommissioning)", "confidence": "EU decision",
            "sources": [eu2370(f"table 'Ownership 2023': {match} " + ", ".join(f"{o['holder']} ({o['share_pct']}%)" for o in ownership) + f"; {note}")],
            "flags": [f"HISTORICAL: closed ({closed_on})", "ownership is the 2023 table of the decision, kept for older outage records"]}

E100 = [{"holder": "Electrabel (ENGIE)", "share_pct": 100, "group": "ENGIE"}]
ESPLIT = [{"holder": "Electrabel (ENGIE)", "share_pct": 89.807, "group": "ENGIE"}, {"holder": "Luminus", "share_pct": 10.193, "group": "Luminus"}]
new_closed = [
    closed_unit("DOEL 1", 445, E100, ["ENGIE"], "revised deactivation 14 Feb 2025 per the decision", "revised deactivation 14 Feb 2025"),
    closed_unit("DOEL 2", 433, E100, ["ENGIE"], "revised deactivation 30 Nov 2025 per the decision; the closure itself is not in a fetched source", "revised deactivation 30 Nov 2025"),
    closed_unit("DOEL 3", 1006, ESPLIT, ["ENGIE", "Luminus"], "deactivated 23 Sep 2022", "deactivated 23 Sep 2022"),
    closed_unit("TIHANGE 2", None, ESPLIT, ["ENGIE", "Luminus"], "closed before Tihange 1 (operator page)", "closed"),
]
i = units.index(by_match["DOEL"])
units[i:i] = new_closed
for m in ("DOEL", "TIHANGE"):
    by_match[m]["unit"] = f"other {m.title()} names (catch-all)"
    by_match[m]["flags"] = ["catch-all for names that are not a known unit; owner unknown on purpose (the units differ: see the DOEL n / TIHANGE n rows)"]
    by_match[m]["owner"] = None

# Luminus parent (EU 2025/477)
LUM_PARENT = "EDF Belgium 68.63% (EDF group), per Commission Implementing Decision (EU) 2025/477 of 6 Mar 2025"
for u in units:
    if u["group"] == "Luminus" and "Luminus (as listed in the decree)" == u.get("owner"):
        u["parent"] = LUM_PARENT
        u["flags"] = [f for f in u.get("flags", []) if "EDF ownership" not in f]
        if not u["flags"]:
            u.pop("flags")
        u["sources"].append({"url": EU_477, "readable_copy": EU_477_READ, "what": "Luminus is 68.63% owned by EDF Belgium SA, a subsidiary of the EDF Group", "date": "2025-03-06"})
groups["Luminus"]["parent"] = LUM_PARENT

# Marcinelle: 2018 evidence + 2026 decree; current group link inferred, labelled so
mar = by_match["MARCINELLE ENERGIE"]
mar.update({"operator": "Marcinelle Energie (Direct Énergie, TotalEnergies group)", "owner": "Direct Energie (decree, 2026); the company Marcinelle Energie was a 100% TOTAL subsidiary in 2018",
            "parent": "TotalEnergies (TOTAL S.A. acquired 100% of Direct Énergie in 2018)", "eic": "22WMARCIN150179H",
            "also_match": ["MARCINELLE ENERGIE (CARSID)"], "confidence": "decree+parent(2018)",
            "elia_name": "Marcinelle Energie (Carsid)"})
mar["sources"] += [{"url": SEC_TOTAL, "what": "TOTAL 2018 Registration Document (SEC Form 20-F exhibit 15.1): 'Marcinelle Energie 100.00% Belgium' in the subsidiaries list; TOTAL S.A. acquired 100% of Direct Énergie SA in 2018", "date": "2019"},
                   {"url": "https://opendata.elia.be/explore/dataset/ods202/", "local_copy": ELIA_FIXTURE, "what": "Elia names the unit 'Marcinelle Energie (Carsid)', EIC 22WMARCIN150179H, technical Pmax 413 MW (read from the local copy, not fetched)", "date": "2026-12-06"}]
mar["flags"] = ["CURRENT ownership inferred: the 2018 group structure plus the 2026 decree naming Direct Energie; no 2026 TotalEnergies source could be read (totalenergies.com answered 403)"]
mar["also_match"] = []  # the plain prefix already covers the Elia name; listed in elia_name for reference

# EStor-Lux: current (2024) owner vs 2020 history
es = by_match["ESTOR-LUX"]
es.update({"owner": "EStor-Lux project: BSTOR 75% (March 2024); remaining 25% not named",
           "ownership": [{"holder": "BSTOR", "share_pct": 75, "group": None, "as_of": "2024-03-15",
                          "holder_owned_by": [{"party": "Ackermans & van Haaren", "share_pct": 40}, {"party": "Wallonie Entreprendre", "share_pct": 40}, {"party": "BEWATT", "share_pct": 20}]},
                         {"holder": "not named", "share_pct": 25, "group": None}],
           "operator": "EStor-Lux / BSTOR (operation vehicle); Centrica named as optimiser in 2020", "status": "operating", "confidence": "owner(2024)",
           "history": [{"date": "2020", "fact": "joint venture of Rent-a-Port, Idelux, Socofe and SRIW; Centrica Business Solutions to operate and optimise", "url": ESTOR}]})
es.pop("joint_venture", None)
es["url"] = BSTOR
es["sources"] = [{"url": BSTOR, "what": "BSTOR owns 75% of the ESTOR-LUX project in Bastogne (10 MW / 20 MWh); BSTOR is 40% Ackermans & van Haaren, 40% Wallonie Entreprendre, 20% BEWATT", "date": "2024-03-15"},
                 {"url": ESTOR, "what": "HISTORICAL: 2020 shareholders and Centrica role", "date": "2020"},
                 {"url": ESTOR_HIST, "what": "Socofe ownership history: NOT READ (TLS certificate failed verification, not bypassed)", "date": None}]
es["flags"] = ["the remaining 25% holder is not named in the 2024 source", "ownership is as of March 2024; Centrica's current role is not verified (2020 only)"]

# Rentel: owner company and (historical) shareholders
re_ = by_match["RENTEL"]
re_.update({"owner": "Rentel NV, a consortium of eight Belgian shareholders including DEME, Otary Offshore Energy and Elicio",
            "ownership": [{"holder": "Rentel NV", "share_pct": 100, "group": None,
                           "holder_owned_by": [{"party": "DEME Group"}, {"party": "Otary Offshore Energy", "group": "Otary"}, {"party": "Elicio NV"}, {"party": "five other Belgian shareholders (not named)"}]}],
            "capacity_mw": 309, "confidence": "operator+partner"})
re_["sources"].append({"url": DEME, "what": "DEME: Rentel, 309 MW, developed by Rentel NV, a consortium of eight Belgian shareholders including DEME, Otary Offshore Energy and Elicio (project 2016-2018)", "date": "project page"})
re_["flags"] = ["shareholder list is from the 2016-2018 project description: all eight holders and their shares are not stated, and later changes are not checked",
                "not in the decree (renewables are not modelled per unit); Elia's outage name not checked"]

# ===================================================================== round 3: direct vs indirect (economic) ownership
# 'ownership' lists only DIRECT legal holders of the unit, each with 'group' set ONLY when that holder is the tracked
# company itself or its wholly-owned operating company (Electrabel for ENGIE). A joint venture or project company is a
# holder with group None; its shareholders go in 'holder_owned_by', and a tracked company's share through it is INDIRECT.
# 'economic_shares_pct' is derived here (look-through: holder share x shareholder share) and checked by the tests
# against agent/briefs.ownership_of(). The older 'joint_venture' lists are folded into 'ownership'.
by_match = {u["match"]: u for u in units}   # refresh: the closed nuclear rows were inserted after the first index
zv = by_match["ZANDVLIET POWER"]
zv["ownership"] = [{"holder": "Zandvliet Power NV", "share_pct": 100, "group": None,
                    "holder_owned_by": [{"party": "Electrabel (ENGIE)", "share_pct": 50, "group": "ENGIE"},
                                        {"party": "BASF Antwerpen", "share_pct": 50, "group": "BASF Antwerpen"}]}]
tp = by_match["T-POWER"]
tp["ownership"] = [{"holder": "T-Power NV", "share_pct": 100, "group": None,
                    "holder_owned_by": [{"party": "Tessenderlo Group", "share_pct": 100, "group": "Tessenderlo Group"}]}]
mar["ownership"] = [{"holder": "Marcinelle Energie (Direct Energie)", "share_pct": 100, "group": None,
                     "basis": "decree 2026 names Direct Energie; TOTAL's 2018 list gives Marcinelle Energie at 100%",
                     "holder_owned_by": [{"party": "TotalEnergies", "share_pct": 100, "group": "TotalEnergies", "as_of": "2018 (inferred for today)"}]}]
for m in ("DOEL 1", "DOEL 2", "DOEL 3", "TIHANGE 2", "TIHANGE 1"):
    by_match[m]["parent"] = "ENGIE (Electrabel is a wholly-owned ENGIE company)"
for u in units:
    u.pop("joint_venture", None)
    u.pop("effective_shares_pct", None)

def look_through(u):
    """{party: economic %} from 'ownership'; None when any needed share is unknown."""
    out = {}
    for o in u.get("ownership") or []:
        sh = o.get("share_pct")
        subs = o.get("holder_owned_by")
        if sh is None:
            return None
        if subs:
            if any(p.get("share_pct") is None for p in subs):
                return None
            for p in subs:
                out[p["party"]] = round(out.get(p["party"], 0) + sh * p["share_pct"] / 100, 4)
        else:
            out[o["holder"]] = round(out.get(o["holder"], 0) + sh, 4)
    return out or None
for u in units:
    eco = look_through(u)
    if eco:
        u["economic_shares_pct"] = eco

doc["sources_round_2"] = {"eu_2025_2370": EU_2370, "eu_2025_477": EU_477, "total_2018": SEC_TOTAL, "bstor_2024": BSTOR, "deme_rentel": DEME,
                          "not_read": {"news.belgium.be": "HTTP 403", "totalenergies.com": "HTTP 403", "eur-lex.europa.eu": "bot challenge (HTTP 202, empty); read through CELLAR instead", "socofe.be": "TLS certificate failed"}}
doc["version"] = 3
doc["unresolved"] = [x for x in doc["unresolved"] if x["item"] not in (
    "BE-NUC BV and Luminus share in Doel 4 / Tihange 3", "Luminus parent (EDF)", "Marcinelle Energie", "Rentel legal owner", "EStor-Lux")] + [
    {"item": "Marcinelle current owner", "note": "2018 TOTAL subsidiary list + 2026 decree (Direct Energie); no 2026 TotalEnergies source readable (403)."},
    {"item": "EStor-Lux remaining 25%", "note": "BSTOR holds 75% (March 2024); the other holder is not named."},
    {"item": "Rentel shareholders", "note": "Rentel NV: eight Belgian shareholders incl. DEME, Otary Offshore Energy, Elicio (2016-2018 project page); full list and shares not stated."},
    {"item": "Doel 2 closure", "note": "Revised deactivation 30 Nov 2025 per EU 2025/2370; the closure itself is not in a fetched source."}]
doc["about"] = doc["about"].replace("Checked 2026-12-10.", "Checked 2026-12-10, with nuclear ownership from Commission Decision (EU) 2025/2370 and Luminus' parent from Implementing Decision (EU) 2025/477. 'ownership' gives shares where a source states them; a unit owned by more than one tracked company lists all of them in 'groups' and counts once per company, never with its full capacity for each. 'ownership' holds DIRECT holders only; a joint venture or project company is a holder whose shareholders are in 'holder_owned_by', so a tracked company's share through it is INDIRECT; 'economic_shares_pct' is the look-through result (e.g. Doel 4: Electrabel (ENGIE) 44.9035 indirect via BE-NUC, Belgian State 44.9035, Luminus 10.193 direct). 'operator' / 'operational_responsibility' say who runs the unit, which is not ownership.")

json.dump(doc, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(units), "units,", len(groups), "groups")
