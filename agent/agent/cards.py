"""Intel cards: one simple format for everything the agents found, in 4 categories plus a summary.

  market          Markets agent: unusual / volatile days, latest daily statistics      (Elia; World Bank once approved)
  regulatory      Topics agent + public consultations (CREG, ACER): deadlines, decisions (CREG, ACER, EC, ...)
  companies       Companies agent: verified positions, proposals, stance changes
  infrastructure  Procurement agent: TED tenders and awards for grid equipment          (once TED is approved)
  technology      Technology agent: storage, hydrogen, offshore wind / HVDC, solar, EVs, grid tech, nuclear
  geopolitics     Geopolitical agent: gas supply, sanctions and trade, critical materials, infrastructure security,
                  wars and conflicts, EU energy security
  summary         the most important cards of the 4 categories, plus labelled estimates ("what this may mean
                  for Elia", status=estimate) that each point to the cards they rest on

Every card comes from data that is already approved and checked; nothing here calls a model. A card:
  {id, category, kind, title, headline, trend, text, sources[{publisher, url, published_at}], happened_at,
   status: verified | estimate | unconfirmed, severity, tags{topics, companies, products}, ask_prompt, ref}
"""
from __future__ import annotations

import datetime as dt
import re

CATEGORIES = ("market", "gridmix", "news", "regulatory", "companies", "financial", "infrastructure", "technology",
              "geopolitics", "outages", "summary")
LABELS = {"market": "Market", "regulatory": "Regulation", "companies": "Companies", "outages": "Outages",
          "financial": "Financial", "gridmix": "Generation & demand", "news": "Top news",
          "technology": "Technology", "geopolitics": "Geopolitics",
          "infrastructure": "Infrastructure & procurement", "summary": "Summary"}
NOTES = {"infrastructure": "Empty until the TED source is approved. Only grid tenders are shown (grid operators, or grid equipment as the main CPV); corrected notices are merged.",
         "outages": "Empty until the Elia outage source is approved (it is proposed; Domen approves it).",
         "summary": "The top cards of the 4 categories, plus estimates labelled status=estimate (not facts)."}
SEV = {"major": 0, "notable": 1, "info": 2}


def _sources(conn, ids) -> list[dict]:
    if not ids:
        return []
    rows = conn.execute("""SELECT id, publisher, url, published_at, fetched_at FROM approved_sources
                           WHERE id = ANY(%s) ORDER BY id""", (list(ids),)).fetchall()
    seen, out = set(), []
    for _, pub, url, published, fetched in rows:
        if url in seen:
            continue
        seen.add(url)
        out.append({"publisher": pub, "url": url, "published_at": published or fetched})
    return out[:3]


def _num(v, unit=""):
    if v is None:
        return None
    f = float(v)
    s = f"{f:,.0f}" if abs(f) >= 1000 else f"{f:g}"
    return f"{s} {unit}".strip()


def _day(d) -> dt.datetime:
    return d if isinstance(d, dt.datetime) else dt.datetime.combine(d, dt.time(), dt.timezone.utc)


# ---------------------------------------------------------------- market
FLAG_TITLE = {"high_anomaly": "unusually high day", "low_anomaly": "unusually low day", "volatile": "volatile day",
              "calm": "calm day", "long": "long (surplus) day", "short": "short (deficit) day",
              "big_move": "big move vs the month before"}
PUBLISHER = {"elia": "Elia", "entsoe": "ENTSO-E", "worldbank": "World Bank"}


def market(conn, limit: int = 50) -> list[dict]:
    out = []
    for (fid, series, day, flag, sev, value, reason, src, name, unit, products, topic, freq, base) in conn.execute("""
            SELECT f.id, f.series, f.day, f.flag, f.severity, f.value, f.reason, f.source_ids, m.name, m.unit,
                   m.products, m.topic_key, m.frequency, f.baseline
            FROM current_market_flags f JOIN market_series m ON m.key = f.series
            ORDER BY f.day DESC, array_position(ARRAY['major','notable','info'], f.severity), f.id LIMIT %s""",
                                                                                  (limit,)):
        trend = {"high_anomaly": "up", "low_anomaly": "down", "long": "up", "short": "down"}.get(flag)
        monthly = freq == "month"
        if flag == "big_move":
            trend = "up" if (base or {}).get("change_pct", 0) > 0 else "down"
        when = f"{day:%B %Y}" if monthly else f"{day:%d %B %Y}"
        out.append({"id": f"market:flag:{fid}", "category": "market", "kind": "market_flag",
                    "title": f"{name}: {FLAG_TITLE[flag].replace(' day', ' month') if monthly else FLAG_TITLE[flag]}", "headline": _num(value, unit if "anomaly" in flag else
                                                                            ("MW" if flag in ("long", "short") else unit)),
                    "trend": trend, "text": reason[0].upper() + reason[1:] + ".",
                    "sources": _sources(conn, src), "happened_at": _day(day), "status": "verified",
                    "severity": sev, "tags": {"topics": [topic] if topic else [], "companies": [], "products": products},
                    "ask_prompt": (f"How did the {name} move in {when}, and how does that compare with the months "
                                   f"before?" if monthly else f"Was {when} an unusual day for the {name.lower()}?"),
                    "ref": {"flag_id": fid, "series": series, "day": day}})
    # the latest complete day of every live series, as a plain statistics card
    for series, name, unit, products, topic, day, mn, mx, mean, p50, src in conn.execute("""
            SELECT DISTINCT ON (s.series) s.series, m.name, m.unit, m.products, m.topic_key, s.day, s.min, s.max,
                   s.mean, s.p50, s.source_ids
            FROM market_daily_stats s JOIN market_series m ON m.key = s.series
            WHERE s.complete OR s.points >= 90 ORDER BY s.series, s.day DESC"""):
        out.append({"id": f"market:day:{series}:{day}", "category": "market", "kind": "market_day",
                    "title": f"{name}, {day:%d %b %Y}", "headline": f"median {_num(p50, unit)}", "trend": None,
                    "text": f"Range {_num(mn)} to {_num(mx, unit)}, average {_num(mean, unit)} (UTC day).",
                    "sources": _sources(conn, src), "happened_at": _day(day), "status": "verified",
                    "severity": "info", "tags": {"topics": [topic] if topic else [], "companies": [],
                                                 "products": products},
                    "ask_prompt": f"What were the median and 95th percentile of the {name.lower()} on {day:%d %B %Y}?",
                    "ref": {"series": series, "day": day}})
    # the latest month of every live monthly series (World Bank Pink Sheet), with the change vs the month before
    for series, name, unit, products, topic, month, value, chg, yoy, lo, hi, sid in conn.execute("""
            SELECT DISTINCT ON (s.series) s.series, m.name, m.unit, m.products, m.topic_key, s.month, s.value,
                   s.change_pct, s.yoy_pct, s.min_12m, s.max_12m, s.source_id
            FROM market_monthly_stats s JOIN market_series m ON m.key = s.series ORDER BY s.series, s.month DESC"""):
        out.append({"id": f"market:month:{series}:{month:%Y-%m}", "category": "market", "kind": "market_month",
                    "title": f"{name}, {month:%B %Y}", "headline": _num(value, unit),
                    "trend": None if chg is None else ("up" if chg > 0 else "down" if chg < 0 else "flat"),
                    "text": (f"{float(chg):+.1f}% vs the month before" if chg is not None else "First month stored")
                            + (f", {float(yoy):+.1f}% vs a year before" if yoy is not None else "")
                            + f". 12-month range {_num(lo)} to {_num(hi, unit)}. Monthly average.",
                    "sources": _sources(conn, [sid]), "happened_at": _day(month), "status": "verified",
                    "severity": "info", "tags": {"topics": [topic] if topic else [], "companies": [],
                                                 "products": products},
                    "ask_prompt": f"How has the {name} developed over the last 12 months?",
                    "ref": {"series": series, "month": month}})
    return out


# ---------------------------------------------------------------- regulatory
def regulatory(conn, limit: int = 50) -> list[dict]:
    today = dt.date.today()
    out = []
    for (eid, key, topic, etype, day, title, quote, sid, pub, url, published, parent) in conn.execute("""
            SELECT e.id, e.topic_key, e.topic, e.event_type, e.event_date, e.title, e.quote, e.source_id,
                   e.publisher, e.url, e.published_at, t.parent
            FROM approved_topic_events e JOIN topics t ON t.key = e.topic_key
            ORDER BY (e.event_date >= current_date) DESC,
                     CASE WHEN e.event_date >= current_date THEN e.event_date END ASC, e.event_date DESC
            LIMIT %s""", (limit,)):
        days = (day - today).days
        when = (f"in {days} days" if days > 1 else "tomorrow" if days == 1 else "today" if days == 0
                else f"{day:%d %b %Y}")
        sev = "notable" if 0 <= days <= 14 or (etype == "decision" and days > -60) else "info"
        out.append({"id": f"regulatory:event:{eid}", "category": "regulatory", "kind": f"topic_{etype}",
                    "title": f"{topic}: {title}", "headline": when if days >= 0 else f"{day:%d %b %Y}",
                    "trend": None, "text": f"“{' '.join(quote.split()[:40])}”",
                    "sources": [{"publisher": pub, "url": url, "published_at": published}],
                    "happened_at": _day(day), "status": "verified", "severity": sev,
                    "tags": {"topics": [key] + ([parent] if parent else []), "companies": [], "products": []},
                    "ask_prompt": f"What is coming up on {topic.lower()}?" if days >= 0
                    else f"What did {pub} decide on {topic.lower()}, and when?",
                    "ref": {"event_id": eid, "event_type": etype, "chunk_id": None}})
    return consultations(conn) + out


def consultations(conn, limit: int = 20) -> list[dict]:
    """Public consultations (CREG, ACER): the open ones, nearest deadline first, then the most recently closed."""
    today = dt.date.today()
    out = []
    try:
        rows = conn.execute("""
            SELECT id, publisher, code, title, status, opened_at, deadline, policy_area, url, source_id
            FROM approved_consultations
            ORDER BY status = 'open' DESC, CASE WHEN status = 'open' THEN deadline END ASC NULLS LAST,
                     deadline DESC NULLS LAST LIMIT %s""", (limit,)).fetchall()
    except Exception:                       # the table comes with migration 39
        conn.rollback()
        return []
    for cid, pub, code, title, status, opened, deadline, area, url, sid in rows:
        days = (deadline.date() - today).days if deadline else None
        if status == "open":
            head = ("closes today" if days == 0 else "closes tomorrow" if days == 1
                    else f"closes in {days} days" if days is not None and days > 1 else "open")
        else:
            head = f"closed {deadline:%d %b %Y}" if deadline else "closed"
        name = title if code and title.startswith(code) else f"{code}: {title}"
        out.append({"id": f"regulatory:consultation:{cid}", "category": "regulatory",
                    "kind": f"consultation_{status}", "title": f"{pub} consultation {name}"[:160], "headline": head,
                    "trend": None,
                    "text": (f"Deadline {deadline:%d %B %Y}." if deadline else "Deadline not stated.")
                            + (f" Policy area: {area}." if area else ""),
                    "sources": _sources(conn, [sid]) or [{"publisher": pub, "url": url, "published_at": opened}],
                    "happened_at": deadline or opened, "status": "verified",
                    "severity": "notable" if status == "open" and days is not None and days <= 14 else "info",
                    "tags": {"topics": [], "companies": [], "products": []},
                    "ask_prompt": f"What is {pub} consultation {code} about, and who answered it?",
                    "ref": {"consultation_id": cid, "code": code, "url": url}})
    return out


# ---------------------------------------------------------------- companies
def companies(conn, limit: int = 50) -> list[dict]:
    out = []
    for (pid, cid, company, key, tname, kind, stance, stmt, quote, sid, pub, url, published, own) in conn.execute("""
            SELECT id, company_id, company, topic_key, topic_name, kind, stance, statement, quote, source_id,
                   publisher, url, published_at, own_source
            FROM approved_company_positions ORDER BY published_at DESC NULLS LAST, id DESC LIMIT %s""", (limit,)):
        out.append({"id": f"companies:position:{pid}", "category": "companies", "kind": f"company_{kind}",
                    "title": f"{company} on {tname or 'other topics'}",
                    "headline": stance.replace("_", " "), "trend": None,
                    "text": (stmt if own else f"According to {pub}: {stmt}")
                    + ("" if quote.strip().rstrip(".") in stmt else f" “{' '.join(quote.split()[:35])}”"),
                    "sources": [{"publisher": pub, "url": url, "published_at": published}],
                    "happened_at": published, "status": "verified", "severity": "info",
                    "tags": {"topics": [key] if key else [], "companies": [cid], "products": []},
                    "ask_prompt": f"What does {company} want on {(tname or 'this topic').lower()}?",
                    "ref": {"position_id": pid, "company_id": cid, "own_source": own}})
    for (chid, sev, summary, happened, src, base) in conn.execute("""
            SELECT id, severity, summary, happened_from, source_ids, baseline FROM approved_changes
            WHERE rule = 'position_change' ORDER BY happened_from DESC LIMIT 20"""):
        out.append({"id": f"companies:change:{chid}", "category": "companies", "kind": "position_change",
                    "title": summary.split(":")[0], "headline": f"{base.get('before_stance')} → "
                                                                f"{base.get('after_stance')}",
                    "trend": None, "text": summary, "sources": _sources(conn, src), "happened_at": happened,
                    "status": "verified", "severity": sev,
                    "tags": {"topics": base.get("topics") or [], "companies": base.get("company_ids") or [],
                             "products": []},
                    "ask_prompt": "How has this company's position changed over time?", "ref": {"change_id": chid}})
    return out


# ---------------------------------------------------------------- infrastructure
def infrastructure(conn, limit: int = 50) -> list[dict]:
    try:
        rows = conn.execute("""
            SELECT id, notice_id, notice_type, buyer, title, cpv_codes, value_eur, currency, deadline, award_date,
                   winner, country, url, published_at, source_id, versions, version_ids
            FROM current_procurement_notices
            ORDER BY (deadline >= current_date) IS TRUE DESC,        -- open tenders first, nearest deadline first
                     CASE WHEN deadline >= current_date THEN deadline END, published_at DESC LIMIT %s""",
                            (limit,)).fetchall()
    except Exception:                       # the procurement tables come with the TED source (migrations 32, 35)
        conn.rollback()
        return []
    today, out = dt.date.today(), []
    for (nid, notice, ntype, buyer, title, cpv, value, cur, deadline, award, winner, country, url, published,
         sid, versions, version_ids) in rows:
        open_ = deadline and deadline >= today
        head = (f"deadline in {(deadline - today).days} days" if open_
                else _num(value, cur or "EUR") if value is not None else (ntype or "notice"))
        text = f"{buyer} ({country}): {title}." + (f" CPV {', '.join(cpv[:3])}." if cpv else "") \
            + (f" Value {_num(value, cur or 'EUR')} (as stated)." if value is not None else " No value stated.") \
            + (f" Awarded to {winner}." if winner else "")             + (f" Newest of {versions} TED notices for this tender." if versions > 1 else "")
        out.append({"id": f"infrastructure:notice:{nid}", "category": "infrastructure",
                    "kind": f"procurement_{ntype or 'notice'}", "title": title[:120], "headline": head,
                    "trend": None, "text": text,
                    "sources": [{"publisher": "TED", "url": url, "published_at": published}],
                    "happened_at": published, "status": "verified",
                    "severity": "notable" if open_ and (deadline - today).days <= 14 else "info",
                    "tags": {"topics": [], "companies": [], "products": []},
                    "ask_prompt": f"What is {buyer} buying, and until when can suppliers bid?",
                    "ref": {"notice_id": notice, "versions": versions, "version_ids": list(version_ids)}})
    return out


# ---------------------------------------------------------------- outages
def outages(conn, limit: int = 50) -> list[dict]:
    """Outages that are active now or end in the future, then those that ended in the last 2 days (latest version)."""
    try:
        rows = conn.execute("""
            SELECT id, feed, message_id, version, asset_name, asset_type, asset_detail, company_id, fuel, bidding_zone,
                   border, installed_mw, unavailable_mw, starts_at, ends_at, planned, reason, state, publisher, url,
                   published_at
            FROM current_outages WHERE state <> 'cancelled' AND (ends_at IS NULL OR ends_at > now() - interval '2 days')
            ORDER BY (starts_at <= now() AND (ends_at IS NULL OR ends_at > now())) DESC, planned,
                     unavailable_mw DESC NULLS LAST, starts_at LIMIT %s""", (limit,)).fetchall()
    except Exception:                       # the outage tables come with migration 34
        conn.rollback()
        return []
    now, out = dt.datetime.now(dt.timezone.utc), []
    for (oid, feed, mid, ver, name, atype, detail, cid, fuel, zone, border, inst, mw, start, end, planned, reason,
         state, pub, url, published) in rows:
        active = start <= now and (end is None or end > now)
        kind = "planned" if planned else "forced"
        mwf = float(mw) if mw is not None else None
        sev = "info" if planned or mwf is None or mwf < 100 else "major" if mwf >= 500 else "notable"
        when = f"{start:%d %b %H:%M} to " + (f"{end:%d %b %Y %H:%M} UTC" if end else "open end")
        what = (f"{zone}, {fuel or ('generation unit' if atype == 'generation' else detail or atype)}"
                + (f", border {border}" if border else ""))
        out.append({"id": f"outages:{feed}:{mid}", "category": "outages", "kind": f"outage_{kind}",
                    "title": f"{name}: {kind} outage" + ("" if active else (" (ended)" if end and end <= now
                                                                           else " (coming)")),
                    "headline": f"{mwf:,.0f} MW unavailable" if mwf is not None else kind, "trend": None,
                    "text": f"{what}. {when}" + (f" of {float(inst):,.0f} MW installed" if inst is not None else "")
                            + "." + (f" Reason: {reason[:120]}." if reason else "")
                            + (f" Version {ver}." if ver > 1 else ""),
                    "sources": [{"publisher": pub, "url": url, "published_at": published}],
                    "happened_at": start, "status": "verified", "severity": sev,
                    "tags": {"topics": ["outages"], "companies": [cid] if cid else [], "products": []},
                    "ask_prompt": f"Which outages were active in {'Belgium' if zone == 'BE' else zone} on "
                                  f"{(now if active else start):%d %B %Y}?",
                    "ref": {"outage_id": oid, "message_id": mid, "version": ver, "zone": zone, "active": active}})
    return out


# ---------------------------------------------------------------- news
def news(conn, limit: int = 10) -> list[dict]:
    """The top stories with a verified brief, in rank order. Notable when the story names Belgium or a tracked
    company; info otherwise. The reasons (rules) are shown with each card."""
    from . import news as nw
    out = []
    for s in nw.listing(conn, limit, verified_only=True):
        sev = "notable" if ("BE" in s["regions"] or s["company_ids"]) else "info"
        more = [p for p in s["publishers"] if p != s["lead_publisher"]]
        out.append({"id": f"news:story:{s['lead_source_id']}", "category": "news", "kind": "news_story",
                    "title": s["headline"], "headline": f"#{s['rank']}", "trend": None,
                    "text": f"{s['what']} Why here: {'; '.join(s['reasons'])}."
                            + (f" Also reported by {', '.join(more)}." if more else ""),
                    "sources": _sources(conn, s["member_ids"]), "happened_at": s["lead_published"],
                    "status": "verified", "severity": sev,
                    "tags": {"topics": s["topics"], "companies": s["company_ids"], "products": []},
                    "ask_prompt": f"What happened: {s['headline']}?",
                    "ref": {"lead_source_id": s["lead_source_id"], "chunk_id": s["chunk_id"], "score": s["score"],
                            "reasons": s["reasons"], "quote": s["quote"]}})
    return out


# ---------------------------------------------------------------- generation mix and demand
def gridmix(conn, limit: int = 7) -> list[dict]:
    """One card per recent complete UTC day: the mix, demand and how good the load forecast was (ENTSO-E).
    Notable when the forecast missed by 5% or more on average (major from 10%); info otherwise."""
    from . import gridmix as gm
    out = []
    for d in gm.days(conn, limit, complete_only=True):
        fs = gm.fuels(conn, d["day"])
        mape = d["forecast_mape_pct"] or 0
        sev = "major" if mape >= 10 else "notable" if mape >= 5 else "info"
        top = ", ".join(f"{f['name']} {f['share_pct']:g}%" for f in fs if f["share_pct"])
        out.append({"id": f"gridmix:day:{d['day']}", "category": "gridmix", "kind": "grid_day",
                    "title": f"Belgium's electricity on {d['day']:%a %d %b} (UTC day)",
                    "headline": f"{d['low_carbon_share_pct']:g}% low-carbon", "trend": None,
                    "text": (f"Generation: {top}. Load peaked at {d['load_peak_mw']:,.0f} MW; the day-ahead forecast "
                             f"was off by {mape:g}% on average. Generation minus load: "
                             f"{d['gen_minus_load_mwh']:,.0f} MWh (estimate, not a measured flow)."),
                    "sources": _sources(conn, d["source_ids"]),
                    "happened_at": d["load_peak_at"], "status": "verified", "severity": sev,
                    "tags": {"topics": ["generation", "demand"], "companies": [], "products": []},
                    "ask_prompt": f"What was Belgium's generation mix and demand on {d['day']}?",
                    "ref": {"day": str(d["day"]), "fuels": {f["fuel"]: f["share_pct"] for f in fs},
                            "renewable_share_pct": d["renewable_share_pct"], "forecast_mape_pct": mape}})
    return out


# ---------------------------------------------------------------- financial
FIN_WORDS = {"revenue": "Revenue", "ebitda": "EBITDA", "ebit": "EBIT", "net_profit": "Net profit", "capex": "Capex",
             "investment_programme": "Investment programme", "rab": "Regulated asset base", "net_debt": "Net debt",
             "dividend": "Dividend", "capital_increase": "Capital increase", "bond_issue": "Bond issue", "loan": "Loan",
             "credit_rating": "Credit rating", "acquisition": "Acquisition", "regulated_return": "Regulated return"}
FIN_MAJOR = {"capital_increase", "bond_issue", "credit_rating"}


def financial(conn, limit: int = 50) -> list[dict]:
    """Verified company financial facts, newest first. Notable for a tracked company; major for its guidance,
    capital increase, bond or rating."""
    out = []
    for (fid, company, cid, metric, status, value, unit, vtext, period, title, quote, sid, chid, pub, url,
         published, learned) in conn.execute("""
            SELECT id, company, company_id, metric, status, value, unit, value_text, period, title, quote, source_id,
                   chunk_id, publisher, url, published_at, learned_at
            FROM approved_fin_facts ORDER BY coalesce(published_at, learned_at) DESC, id LIMIT %s""", (limit,)):
        sev = ("major" if cid and (status == "guidance" or metric in FIN_MAJOR) else "notable" if cid else "info")
        headline = (f"{_num(value)} {unit or ''}".strip() if value is not None else (vtext or status))
        out.append({"id": f"financial:fact:{fid}", "category": "financial", "kind": f"fin_{metric}",
                    "title": f"{company}: {FIN_WORDS.get(metric, metric)} {period}"
                             + (" (guidance)" if status == "guidance" else ""),
                    "headline": headline, "trend": None,
                    "text": f"{title}. “{' '.join(quote.split()[:40])}”",
                    "sources": [{"publisher": pub, "url": url, "published_at": published or learned}],
                    "happened_at": published or learned, "status": "verified", "severity": sev,
                    "tags": {"topics": [], "companies": [cid] if cid else [], "products": []},
                    "ask_prompt": f"What are {company}'s latest financial results and guidance?",
                    "ref": {"fact_id": fid, "metric": metric, "status": status, "period": period,
                            "company_id": cid, "chunk_id": chid}})
    return out


# ---------------------------------------------------------------- technology
TECH_NEAR = {"NL", "FR", "DE", "LU", "GB", "EU"}


def technology(conn, limit: int = 50) -> list[dict]:
    """Verified technology signals: Belgium first, then the newest. Notable when about Belgium, or a milestone /
    policy in a neighbour or the EU."""
    out = []
    for (gid, key, tech, kind, stage, project, title, value, unit, day, prec, regions, quote, sid, chid, pub,
         url, published, learned) in conn.execute("""
            SELECT id, tech_key, technology, kind, stage, project, title, value, unit, event_date, date_precision,
                   regions, quote, source_id, chunk_id, publisher, url, published_at, learned_at
            FROM approved_tech_signals
            ORDER BY coalesce(published_at, learned_at) DESC, ('BE' = ANY(regions)) DESC, id LIMIT %s""", (limit,)):
        regions = list(regions or [])
        sev = ("notable" if "BE" in regions or (kind in ("milestone", "policy") and set(regions) & TECH_NEAR)
               else "info")
        when = (f"{day:%d %b %Y}" if prec == "day" else f"{day:%b %Y}" if prec == "month" else f"{day:%Y}")             if day else None
        headline = (_num(value, unit or "") if value is not None
                    else (stage or kind).replace("_", " "))
        bits = [tech] + ([project] if project else []) + ([stage.replace("_", " ")] if stage else [])             + ([when] if when else []) + ([", ".join(regions)] if regions else [])
        out.append({"id": f"technology:signal:{gid}", "category": "technology", "kind": f"tech_{kind}",
                    "title": f"{tech}: {title}", "headline": headline, "trend": None,
                    "text": f"{' · '.join(bits)}. “{' '.join(quote.split()[:40])}”",
                    "sources": [{"publisher": pub, "url": url, "published_at": published or learned}],
                    "happened_at": published or learned, "status": "verified", "severity": sev,
                    "tags": {"topics": [key, "technology"], "companies": [], "products": []},
                    "ask_prompt": f"What is new in {tech.lower()}"
                                  + (" in Belgium?" if "BE" in regions else "?"),
                    "ref": {"signal_id": gid, "tech_key": key, "kind": kind, "stage": stage, "project": project,
                            "regions": regions, "chunk_id": chid}})
    return out


# ---------------------------------------------------------------- geopolitics
def geopolitics(conn, limit: int = 50) -> list[dict]:
    """Verified geopolitical signals, newest first (Belgium first on the same day). Severity by code
    (geopolitics.severity); the card says why the theme matters to a TSO, as a fixed note."""
    from . import geopolitics as geo
    out = []
    for (gid, key, theme, kind, title, value, unit, day, prec, regions, quote, sid, chid, pub, url, published,
         learned) in conn.execute("""
            SELECT id, theme_key, theme, kind, title, value, unit, event_date, date_precision, regions, quote,
                   source_id, chunk_id, publisher, url, published_at, learned_at
            FROM approved_geo_signals
            ORDER BY coalesce(published_at, learned_at) DESC, ('BE' = ANY(regions)) DESC, id LIMIT %s""", (limit,)):
        regions = list(regions or [])
        when = (f"{day:%d %b %Y}" if prec == "day" else f"{day:%b %Y}" if prec == "month" else f"{day:%Y}") \
            if day else None
        bits = [theme, kind] + ([when] if when else []) + \
               ([", ".join(geo.REGION_NAMES.get(r, r) for r in regions)] if regions else [])
        out.append({"id": f"geopolitics:signal:{gid}", "category": "geopolitics", "kind": f"geo_{kind}",
                    "title": f"{theme}: {title}",
                    "headline": _num(value, unit or "") if value is not None else kind,
                    "trend": None,
                    "text": f"{' · '.join(bits)}. “{' '.join(quote.split()[:40])}”",
                    "sources": [{"publisher": pub, "url": url, "published_at": published or learned}],
                    "happened_at": published or learned, "status": "verified",
                    "severity": geo.severity(key, kind, regions),
                    "tags": {"topics": [key, "geopolitics"], "companies": [], "products": []},
                    "ask_prompt": f"How could recent {theme.lower()} developments affect Elia and the Belgian grid?",
                    "ref": {"signal_id": gid, "theme_key": key, "kind": kind, "regions": regions, "chunk_id": chid,
                            "why_it_matters": geo.WHY.get(key)}})
    return out


# ---------------------------------------------------------------- summary
def summary(conn, limit: int = 12) -> list[dict]:
    """The most important cards of the 4 categories, then the latest estimates (clearly labelled)."""
    picks = []
    for cat in ("market", "gridmix", "news", "regulatory", "companies", "financial", "infrastructure", "technology",
                "geopolitics", "outages"):
        cs = BUILDERS[cat](conn, 30)
        cs.sort(key=lambda c: (SEV.get(c["severity"], 3), -(c["happened_at"].timestamp() if c["happened_at"] else 0)))
        picks += cs[:3]
    picks.sort(key=lambda c: SEV.get(c["severity"], 3))
    est = []
    try:
        for (iid, text, card_ids, shown, created, model) in conn.execute("""
                SELECT id, text, card_ids, cards, created_at, model FROM intel_estimates
                WHERE scope = 'summary' AND created_at > now() - interval '7 days'
                ORDER BY created_at DESC, id LIMIT 3"""):
            est.append({"id": f"summary:estimate:{iid}", "category": "summary", "kind": "estimate",
                        "title": "What this may mean for Elia", "headline": "estimate", "trend": None,
                        "text": re.sub(r"\s*\[card:[^\]]+\]", "", text), "sources": [], "happened_at": created,
                        "status": "estimate",
                        "severity": "info", "tags": {"topics": [], "companies": [], "products": []},
                        "ask_prompt": "Which verified facts is this estimate based on?",
                        "ref": {"based_on": card_ids, "based_on_titles": [c["title"] for c in shown], "model": model,
                                "note": "An interpretation by a small model, not a fact. Check the cards it cites."}})
    except Exception:
        conn.rollback()
    return [dict(c, category="summary", from_category=c["category"]) for c in picks[:limit]] + est


BUILDERS = {"market": market, "regulatory": regulatory, "companies": companies, "infrastructure": infrastructure,
            "technology": technology, "geopolitics": geopolitics, "financial": financial, "gridmix": gridmix, "news": news, "outages": outages,
            "summary": summary}


def cards(conn, category: str | None = None, limit: int = 50, tags: dict | None = None) -> list[dict]:
    cats = [category] if category else [c for c in CATEGORIES if c != "summary"]
    out = []
    for c in cats:
        out += BUILDERS[c](conn, limit) if c != "summary" else BUILDERS[c](conn)
    if tags and any(tags.values()):         # "mine": only cards about the user's watched topics / companies / products
        def hit(card):
            t = card["tags"]
            return (set(t["topics"]) & set(tags.get("topics", [])) or set(t["companies"]) & set(tags.get("companies", []))
                    or set(t["products"]) & set(tags.get("products", [])) or card["status"] == "estimate")
        out = [c for c in out if hit(c)]
    return out[:limit] if category else out


def tags_of(conn, owner: str) -> dict:
    """What a user follows, from their active watches: topic keys and words, company ids, products."""
    tags = {"topics": set(), "companies": set(), "products": set()}
    for topics, products, comps, keys in conn.execute("""SELECT topics, products, companies, topic_keys FROM watches
                                                         WHERE owner = %s AND active""", (owner,)):
        tags["topics"] |= set(keys or []) | set(topics or [])
        tags["companies"] |= set(comps or [])
        tags["products"] |= set(products or [])
    return {k: sorted(v) for k, v in tags.items()}


def top(conn, owner: str | None = None, n: int = 8) -> list[dict]:
    """The most important verified cards (for one user's watches when owner is given; all when they match none)."""
    cs = cards(conn, None, 60, tags_of(conn, owner) if owner else None) or cards(conn, None, 60)
    cs = [c for c in cs if c["status"] == "verified"]
    cs.sort(key=lambda c: (SEV.get(c["severity"], 3), -(c["happened_at"].timestamp() if c["happened_at"] else 0)))
    picked, per = [], {}
    for c in cs:                                 # a mix of categories, at most 3 each
        if per.get(c["category"], 0) < 3:
            picked.append(c)
            per[c["category"]] = per.get(c["category"], 0) + 1
    return picked[:n]


def _note(conn, c: str):
    if c == "market":
        n = conn.execute("""SELECT count(*), string_agg(DISTINCT provider, ', ') FROM market_series
                            WHERE status = 'waiting_for_approval'""").fetchone()
        if n[0]:
            return (f"{n[0]} more series ({n[1].replace('worldbank', 'World Bank')}) start once their proposed "
                    f"source is approved.")
    return None if c in ("infrastructure", "outages") else NOTES.get(c)


def categories(conn) -> list[dict]:
    out = []
    for c in CATEGORIES:
        cs = cards(conn, c, 500)
        now = dt.datetime.now(dt.timezone.utc)
        when = [x["happened_at"] for x in cs if x["happened_at"] and x["status"] != "estimate"]
        latest = max((w for w in when if w <= now), default=None)
        upcoming = min((w for w in when if w > now), default=None)       # e.g. the next consultation deadline
        out.append({"key": c, "label": LABELS[c], "count": len(cs), "latest": latest, "next": upcoming,
                    "note": _note(conn, c) if cs or c not in ("infrastructure", "outages") else NOTES.get(c),
                    "by_status": {s: sum(1 for x in cs if x["status"] == s)
                                  for s in ("verified", "estimate", "unconfirmed")}})
    return out
