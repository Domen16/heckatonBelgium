"""Selftest for the reference list common/asset_owners.json and its matching in briefs.py. No network, no database.

  docker compose run --rm --no-deps --entrypoint python agent -m agent.selftest_asset_owners

Checks: (1) the file keeps the shape older readers use (groups{names,url}, units[{match, operator, group, url}]) and
every row names its sources; (2) the decree's own unit names (Elia style) land on the right company, also without
accents or with other spacing; (3) near-miss names and common words do NOT match (false attributions found on
2026-12-10: 'total capacity' -> TotalEnergies, 'EDF' nuclear -> Luminus, 'SERAING ...' -> Luminus).
"""
from __future__ import annotations

from . import briefs as b

passed = failed = 0


def check(ok: bool, what: str, got=None) -> None:
    global passed, failed
    passed, failed = passed + ok, failed + (not ok)
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f"   got: {got!r}"))


def unit(name: str):
    u = b.unit_of(name)
    return (u["match"], u["group"]) if u else None


def run() -> int:
    o = b.owners()
    units, groups = o["units"], o["groups"]

    # 1. shape and sources (compatibility with existing readers)
    check(all({"match", "operator", "group", "url"} <= u.keys() for u in units), "every unit has match, operator, group, url")
    check(all(u["url"].startswith("https://") for u in units), "every unit url is https")
    check(all(isinstance(g.get("names"), list) and g.get("url", "").startswith("https://") for g in groups.values()),
          "every group has names[] and an https url")
    check(all(u["group"] in groups for u in units), "every unit's group is a known group",
          [u["group"] for u in units if u["group"] not in groups])
    check(all(set(b.unit_groups(u)) <= groups.keys() for u in units), "every joint-venture partner is a known group")
    check(all(u.get("sources") and all(s["url"].startswith("https://") for s in u["sources"]) for u in units),
          "every unit lists its sources")
    check("wikipedia" not in str(o).lower(), "no Wikipedia references left")
    check(all(u.get("flags") for u in units if u.get("status") in ("closed", "unresolved")),
          "closed or unresolved units carry a flag saying so")
    matches = [b._norm_asset(m) for u in units for m in [u["match"], *u.get("also_match", [])]]
    check(len(matches) == len(set(matches)), "no match string is used twice",
          sorted({m for m in matches if matches.count(m) > 1}))

    # 2. decree names (annex 1.4/1.6/1.7, Elia's own spelling) -> company
    expect = {
        "DOEL 4": ("DOEL 4", "ENGIE"), "TIHANGE 3": ("TIHANGE 3", "ENGIE"),
        "TIHANGE 1N": ("TIHANGE 1", "ENGIE"), "TIHANGE 1S": ("TIHANGE 1", "ENGIE"),
        "DOEL 1": ("DOEL 1", "ENGIE"), "TIHANGE 2": ("TIHANGE 2", "ENGIE"), "DOEL 9": ("DOEL", "ENGIE"),
        "Coo 1-6": ("COO", "ENGIE"), "COO-TROIS-PONTS 3": ("COO", "ENGIE"),
        "AMERCOEUR 1 GT": ("AMERCOEUR", "ENGIE"), "DROGENBOS ST": ("DROGENBOS", "ENGIE"),
        "HERDERSBRUG GT2": ("HERDERSBRUG", "ENGIE"), "SAINT-GHISLAIN STEG": ("SAINT-GHISLAIN", "ENGIE"),
        "ST GHISLAIN STEG": ("SAINT-GHISLAIN", "ENGIE"),
        "KNIPPEGROEN STEG": ("KNIPPEGROEN", "ENGIE"), "ZELZATE 2 KNIPPEGROEN": ("KNIPPEGROEN", "ENGIE"),
        "ZELZATE TJ": ("ZELZATE TJ", "ENGIE"), "VILVOORDE GT": ("VILVOORDE GT", "ENGIE"),
        "RODENHUIZE 4": ("RODENHUIZE", "ENGIE"),
        "Flémalle NEW": ("FLÉMALLE", "ENGIE"), "FLEMALLE NEW": ("FLÉMALLE", "ENGIE"), "FLÉMALLE  NEW": ("FLÉMALLE", "ENGIE"),
        "flemalle new": ("FLÉMALLE", "ENGIE"),
        "ZANDVLIET POWER": ("ZANDVLIET POWER", "ENGIE"),
        "RINGVAART STEG": ("RINGVAART", "Luminus"), "EDF LUMINUS SERAING NEW": ("EDF LUMINUS SERAING", "Luminus"),
        "EDF LUMINUS SERAING TG1": ("EDF LUMINUS SERAING", "Luminus"), "ANGLEUR TG 41": ("ANGLEUR", "Luminus"),
        "HAM 31": ("HAM 31", "Luminus"), "HAM Gent-GT": ("HAM GENT", "Luminus"), "IZEGEM": ("IZEGEM", "Luminus"),
        "MARCINELLE ENERGIE TGV": ("MARCINELLE ENERGIE", "TotalEnergies"),
        "WILMARSDONK TOTAL GT2": ("WILMARSDONK TOTAL", "TotalEnergies"),
        "T-POWER": ("T-POWER", "Tessenderlo Group"), "T POWER": ("T-POWER", "Tessenderlo Group"),
        "RENTEL": ("RENTEL", "Otary"), "EStor-Lux": ("ESTOR-LUX", "EStor-Lux"),
    }
    for name, want in expect.items():
        got = unit(name)
        check(got == want, f"{name!r} -> {want[1]} ({want[0]})", got)

    # 3. no false attribution
    for name in ["COOLING WATER PUMP", "HAMME WINDPARK", "HAM-SUR-HEURE", "SERAING STEEL WORKS", "DOELSTRA",
                 "TIHANGEWEG SUBSTATION", "TESSENDERLO CHEMIE", "INESCO GT1", "SCHELDELAAN EXXONMOBIL", "BEVEREN SLECO",
                 "BOREALIS KALLO COGEN GT-ST", "ANGLEURX", "RENTELSTRAAT", "", None]:
        check(b.unit_of(name) is None, f"{name!r} matches nothing", unit(name or ""))
    for name, want in [("DOEL4", ("DOEL 4", "ENGIE")), ("TIHANGE3", ("TIHANGE 3", "ENGIE")), ("HAM31", ("HAM 31", "Luminus")),
                       ("TIHANGE1N", ("TIHANGE 1", "ENGIE")), ("EDF LUMINUS SERAING TG1", ("EDF LUMINUS SERAING", "Luminus"))]:
        check(unit(name) == want, f"no space between name and number: {name!r} -> {want[0]}", unit(name))
    # the longest match wins
    check(unit("DOEL 4") == ("DOEL 4", "ENGIE") and unit("DOEL 3") == ("DOEL 3", "ENGIE") and unit("DOEL 7") == ("DOEL", "ENGIE"),
          "'DOEL 4' and 'DOEL 3' take their own rows; an unknown 'DOEL 7' falls to the catch-all")
    check(b.unit_of("DOEL 7")["owner"] is None, "the catch-all claims no owner (the units' owners differ)")
    check(all(b.unit_of(n)["status"] == "closed" for n in ("DOEL 1", "DOEL 2", "DOEL 3", "TIHANGE 1", "TIHANGE 2")),
          "Doel 1-3, Tihange 1-2 are closed")

    # nuclear: direct ownership, indirect (economic) ownership and operation are three different things (EU 2025/2370)
    import datetime as dt
    for n in ("DOEL 4", "TIHANGE 3"):
        u = b.unit_of(n)
        check("Electrabel" in u["operator"] and "operational_responsibility" in u, f"{n}: operated by Electrabel")
        sh = {o["holder"]: o["share_pct"] for o in u["ownership"]}
        check(sh == {"BE-NUC": 89.807, "Luminus": 10.193}, f"{n}: direct holders BE-NUC 89.807%, Luminus 10.193%", sh)
        check(u["ownership"][0]["group"] is None, f"{n}: BE-NUC is a joint venture, not an ENGIE company (group None)")
        jv = {p["party"]: p["share_pct"] for p in u["ownership"][0]["holder_owned_by"]}
        check(jv == {"Electrabel (ENGIE)": 50, "Belgian State": 50}, f"{n}: BE-NUC is 50% Electrabel, 50% Belgian State", jv)
        e = b.ownership_of(u, "ENGIE")
        check(e == {"direct_pct": 0, "indirect_pct": 44.9035, "economic_pct": 44.9035, "via": ["BE-NUC"]},
              f"{n}: ENGIE has NO direct stake and 44.9035% indirect via BE-NUC (not 89.807%)", e)
        l = b.ownership_of(u, "Luminus")
        check(l == {"direct_pct": 10.193, "indirect_pct": 0, "economic_pct": 10.193, "via": []}, f"{n}: Luminus 10.193% direct", l)
        check(u["economic_shares_pct"] == {"Electrabel (ENGIE)": 44.9035, "Belgian State": 44.9035, "Luminus": 10.193},
              f"{n}: stored look-through shares: ENGIE 44.9035, State 44.9035, Luminus 10.193", u["economic_shares_pct"])
        check(b.unit_groups(u) == ["ENGIE", "Luminus"], f"{n}: counts for ENGIE and Luminus", b.unit_groups(u))
        check(any("PENDING" in f for f in u["flags"]), f"{n}: flags the pending State takeover talks")
        check(not any("89.807" in f and "ENGIE" in f and "indirect" not in f for f in u["flags"]), f"{n}: no flag gives ENGIE 89.807%")
        line = b.unit_reference(n, u, "ENGIE", "nuclear", True, dt.date(2026, 12, 10))
        check("operated by Electrabel" in line and "no direct stake" in line and "44.9035% indirect through BE-NUC" in line
              and "ENGIE holds 89.807" not in line, f"{n}: the ENGIE brief line separates operation, direct and indirect", line)
    t1 = b.unit_of("TIHANGE 1")
    check(b.unit_groups(t1) == ["ENGIE"] and b.ownership_of(t1, "Luminus") is None,
          "Tihange 1: EDF Belgium's 50% is direct, so NOT a Luminus unit", b.unit_groups(t1))
    check(b.ownership_of(t1, "ENGIE")["direct_pct"] == 50, "Tihange 1: ENGIE (Electrabel) 50% direct")
    d3 = b.ownership_of(b.unit_of("DOEL 3"), "ENGIE")
    check(d3["direct_pct"] == 89.807 and d3["indirect_pct"] == 0, "Doel 3 (before BE-NUC): Electrabel 89.807% direct", d3)

    # the other jointly owned / project-company units
    z = b.unit_of("ZANDVLIET POWER")
    for g in ("ENGIE", "BASF Antwerpen"):
        st = b.ownership_of(z, g)
        check(st == {"direct_pct": 0, "indirect_pct": 50.0, "economic_pct": 50.0, "via": ["Zandvliet Power NV"]},
              f"Zandvliet Power: {g} 50% indirect via Zandvliet Power NV, no direct stake", st)
    check("Electrabel" in z["operator"], "Zandvliet Power: operated by Electrabel (operation is not ownership)")
    r = b.ownership_of(b.unit_of("RENTEL"), "Otary")
    check(r is not None and r["economic_pct"] is None and r["direct_pct"] == 0 and r["via"] == ["Rentel NV"],
          "Rentel: Otary's stake is indirect via Rentel NV and its size is NOT stated (economic None)", r)
    check("unstated indirect share" in b.unit_reference("RENTEL", b.unit_of("RENTEL"), "Otary", "wind", True, dt.date(2026, 12, 10)),
          "Rentel: the brief says the share is unstated, it does not invent one")
    m = b.unit_of("MARCINELLE ENERGIE (CARSID)")
    check(b.ownership_of(m, "TotalEnergies")["direct_pct"] == 0 and "[as of 2018" in
          b.unit_reference("X", m, "TotalEnergies", "gas", True, dt.date(2026, 12, 10)),
          "Marcinelle: TotalEnergies indirect via the project company, labelled as 2018 (inferred)")
    check(b.ownership_of(b.unit_of("T-POWER"), "Tessenderlo Group")["indirect_pct"] == 100, "T-Power: Tessenderlo 100% via T-Power NV")
    es = b.ownership_of(b.unit_of("ESTOR-LUX"), "EStor-Lux")
    check(es is None, "EStor-Lux: the project company is the operator; no ownership share is claimed for it", es)

    # no double counting, for every unit with ownership
    for u in units:
        own = u.get("ownership") or []
        if not own:
            check(len(b.unit_groups(u)) == 1, f"{u['match']}: a unit without stated ownership belongs to one company only")
            continue
        total = sum(o.get("share_pct") or 0 for o in own)
        check(total <= 100.0005, f"{u['match']}: direct holders total {total}% (<= 100%)")
        for o in own:
            subs = o.get("holder_owned_by") or []
            st = sum(p.get("share_pct") or 0 for p in subs)
            check(st <= 100.0005, f"{u['match']}: shareholders of {o['holder']} total {st}% (<= 100%)")
            check(not (o.get("group") and subs), f"{u['match']}: {o['holder']} is either a tracked company or a vehicle with shareholders, not both")
        tracked = {o["group"] for o in own if o.get("group")} | {p["group"] for o in own for p in o.get("holder_owned_by") or [] if p.get("group")}
        check(tracked <= set(b.unit_groups(u)), f"{u['match']}: every tracked (co-)owner is in its groups", (tracked, b.unit_groups(u)))
        eco = [b.ownership_of(u, g) for g in b.unit_groups(u)]
        known = [x["economic_pct"] for x in eco if x and x["economic_pct"] is not None]
        check(sum(known) <= 100.0005, f"{u['match']}: tracked companies' economic shares total {sum(known)}% (<= 100%)")
        if u.get("economic_shares_pct"):
            check(abs(sum(u["economic_shares_pct"].values()) - total) < 0.001, f"{u['match']}: look-through shares add up to the direct holdings")
            for g in b.unit_groups(u):
                st = b.ownership_of(u, g)
                party = next((p for p in u["economic_shares_pct"] if g in p), None)
                if st and st["economic_pct"] is not None and party:
                    check(abs(u["economic_shares_pct"][party] - st["economic_pct"]) < 0.001,
                          f"{u['match']}: stored share for {g} matches the code ({st['economic_pct']}%)")
        if u.get("capacity_mw"):
            mw = sum(u["capacity_mw"] * x / 100 for x in known)
            check(mw <= u["capacity_mw"] + 0.01, f"{u['match']}: capacity attributed to tracked companies {mw:.1f} <= {u['capacity_mw']} MW")
    d4 = b.unit_of("DOEL 4")
    check(abs(d4["capacity_mw"] * b.ownership_of(d4, "ENGIE")["economic_pct"] / 100 - 1026 * 0.449035) < 0.01,
          "Doel 4: ENGIE's economic capacity is 44.9035% of 1026 MW (~460.7 MW), not 89.807%")

    # Luminus' parent (EU 2025/477) and Marcinelle (2018 evidence, labelled)
    check(all("EDF Belgium 68.63%" in (u.get("parent") or "") for u in units if u["group"] == "Luminus"),
          "Luminus units name EDF Belgium 68.63% as parent")
    m = b.unit_of("MARCINELLE ENERGIE TGV")
    check("2018" in m["parent"] and any("inferred" in f for f in m["flags"]), "Marcinelle: TotalEnergies link labelled as 2018 evidence")

    # real Elia names, from the local fixture (no network): production units match, grid elements do not
    import json, pathlib
    fx = pathlib.Path(__file__).resolve().parents[1] / "collector" / "fixtures" / "elia_outages_sample.json"
    if fx.exists():
        raw = json.loads(fx.read_text(encoding="utf-8"))
        prod = {r["productionunitname"] for r in raw.get("ods202", [])}
        grid = {r.get("assetname") or r.get("assetlocation") for r in raw.get("ods203", [])}
        for n in sorted(prod):
            check(unit(n) == ("MARCINELLE ENERGIE", "TotalEnergies"), f"real Elia name {n!r} -> TotalEnergies", unit(n))
        for n in sorted(grid):
            check(b.unit_of(n) is None, f"real Elia grid element {n!r} matches no plant", unit(n))
    else:
        print("SKIP  real Elia names (collector fixture not mounted in this container)")

    # joint venture counts for both partners
    z = b.unit_of("ZANDVLIET POWER")
    check(b.unit_groups(z) == ["ENGIE", "BASF Antwerpen"], "Zandvliet Power belongs to ENGIE and BASF Antwerpen", b.unit_groups(z))
    check(b.unit_groups(b.unit_of("RINGVAART STEG")) == ["Luminus"], "a normal unit has its one group")

    # 4. company names in questions (no database): common words and other companies do not match
    for q, want in [("What is the total capacity offered in aFRR today?", None),
                    ("Total imbalance volume yesterday?", None),
                    ("How did EDF French nuclear availability move prices?", None),
                    ("Prepare my meeting with Electrabel", "ENGIE"), ("Meeting with EDF Luminus on Monday", "Luminus"),
                    ("What did TotalEnergies say about Marcinelle?", "TotalEnergies"),
                    ("Is T-Power running?", "Tessenderlo Group"), ("Brief me on Otary", "Otary"),
                    ("What does Zandvliet Power do?", None)]:
        got = b.company_in(q)
        check(got == want, f"company_in({q!r}) -> {want}", got)

    print(f"{passed}/{passed + failed} passed")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(run())
