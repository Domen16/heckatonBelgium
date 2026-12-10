"""Change detector: finds candidate changes ONCE for everyone. Plain code, no LLM, $0.

  python -m collector detect [--dry-run]

Reads only the approved_* views (data from unapproved sources can never become a change).
Each rule's thresholds live in the change_rules table, so admins tune them without code.
Writes to `changes` with a unique dedup_key: running it twice adds nothing new.
Personal watches (watch.py) then decide which changes reach which person.
"""
from __future__ import annotations

import datetime as dt
import re
import statistics
from dataclasses import dataclass, field

from psycopg.types.json import Jsonb

from . import store, watch

QH = dt.timedelta(minutes=15)


@dataclass
class Change:
    rule: str
    severity: str
    subject: str
    predicate: str | None
    happened_from: dt.datetime
    summary: str
    dedup_key: str
    happened_to: dt.datetime | None = None
    old_value: float | None = None
    new_value: float | None = None
    unit: str | None = None
    baseline: dict | None = None
    title: str | None = None
    claim_ids: list[int] = field(default_factory=list)
    source_ids: list[int] = field(default_factory=list)
    products: list[str] = field(default_factory=list)
    regions: list[str] = field(default_factory=list)
    publisher: str | None = None


# ------------------------------------------------------------------ data access
def rules(conn) -> dict[str, dict]:
    return {n: p for n, p in conn.execute("SELECT name, params FROM change_rules WHERE enabled")}


def series(conn, predicate: str) -> list[tuple]:
    """Latest known value per quarter-hour: (happened_at, value, unit, claim_id, source_id, subject)."""
    return conn.execute("""
        SELECT DISTINCT ON (subject, happened_at) happened_at, value_num::float, unit, id, source_id, subject
        FROM approved_claims
        WHERE predicate = %s AND value_num IS NOT NULL
        ORDER BY subject, happened_at, learned_at DESC, id DESC""", (predicate,)).fetchall()


def _fmt(t: dt.datetime) -> str:
    return f"{t:%Y-%m-%d %H:%M}"


def _events(points: list[tuple], flagged, gap_minutes: int = 60) -> list[list[tuple]]:
    """Group flagged quarter-hours into events; flags less than gap_minutes apart are one event."""
    out: list[list[tuple]] = []
    gap = max(QH, dt.timedelta(minutes=gap_minutes))
    for p in points:
        if not flagged(p):
            continue
        if out and p[0] - out[-1][-1][0] <= gap:
            out[-1].append(p)
        else:
            out.append([p])
    return out


def _percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


# ------------------------------------------------------------------ number rules
def price_spike(conn, p: dict) -> list[Change]:
    pts = series(conn, p["predicate"])
    window, min_days = dt.timedelta(days=p["window_days"]), dt.timedelta(days=p["min_days"])
    first = pts[0][0] if pts else None
    thresholds: dict = {}

    def threshold(t):
        day = t.date()
        if day not in thresholds:
            start = dt.datetime.combine(day, dt.time(), t.tzinfo)
            base = [v for (h, v, *_ ) in pts if start - window <= h < start]
            # Too little history -> no percentile; only the absolute 'major' line applies.
            thresholds[day] = (_percentile(base, p["percentile"]), len(base)) \
                if first and start - first >= min_days else (None, len(base))
        return thresholds[day]

    def flagged(pt):
        thr, _ = threshold(pt[0])
        return pt[1] > p["major_above"] or (thr is not None and pt[1] > thr)

    out = []
    for ev in _events(pts, flagged, p.get("merge_gap_minutes", 60)):
        peak = max(ev, key=lambda x: x[1])
        thr, n = threshold(ev[0][0])
        sev = "major" if peak[1] > p["major_above"] else "notable"
        out.append(Change(
            "price_spike", sev, peak[5], p["predicate"], ev[0][0],
            # Say exactly what was flagged: a merged event mixes quarter-hours above the 99th
            # percentile with (for majors) quarter-hours above the absolute line.
            f"Imbalance price spike: peak {peak[1]:g} {peak[2]} at {_fmt(peak[0])} UTC; "
            f"{len(ev)} quarter-hour(s) between {_fmt(ev[0][0])} and {ev[-1][0] + QH:%H:%M} UTC were flagged ("
            + (f"above the 7-day 99th percentile of {thr:g}" if thr is not None else "")
            + (" or " if thr is not None else "") + f"above {p['major_above']} {peak[2]}"
            + f"; {sum(1 for x in ev if x[1] > p['major_above'])} of them above {p['major_above']})",
            f"price_spike:{peak[5]}:{ev[0][0].isoformat()}",
            happened_to=ev[-1][0] + QH, new_value=peak[1], unit=peak[2],
            baseline={"p99": thr, "baseline_points": n, "major_above": p["major_above"]},
            claim_ids=[x[3] for x in ev], source_ids=sorted({x[4] for x in ev}),
            products=["imbalance"], regions=["BE"], publisher="Elia"))
    return out


def negative_price(conn, p: dict) -> list[Change]:
    pts = series(conn, p["predicate"])
    out = []
    for ev in _events(pts, lambda x: x[1] < p["below"], p.get("merge_gap_minutes", 60)):
        low = min(ev, key=lambda x: x[1])
        sev = "major" if low[1] <= p["major_at_or_below"] else "notable"
        out.append(Change(
            "negative_price", sev, low[5], p["predicate"], ev[0][0],
            f"Negative imbalance price: lowest {low[1]:g} {low[2]} at {_fmt(low[0])} UTC, "
            f"{len(ev)} quarter-hour(s) below {p['below']} between {_fmt(ev[0][0])} and {ev[-1][0] + QH:%H:%M} UTC",
            f"negative_price:{low[5]}:{ev[0][0].isoformat()}",
            happened_to=ev[-1][0] + QH, new_value=low[1], unit=low[2],
            baseline={"below": p["below"], "major_at_or_below": p["major_at_or_below"]},
            claim_ids=[x[3] for x in ev], source_ids=sorted({x[4] for x in ev}),
            products=["imbalance"], regions=["BE"], publisher="Elia"))
    return out


def imbalance_extreme(conn, p: dict) -> list[Change]:
    pts = series(conn, p["predicate"])
    out = []
    for ev in _events(pts, lambda x: abs(x[1]) > p["abs_above"], p.get("merge_gap_minutes", 60)):
        peak = max(ev, key=lambda x: abs(x[1]))
        side = "long (surplus)" if peak[1] > 0 else "short (deficit)"
        out.append(Change(
            "imbalance_extreme", "notable", peak[5], p["predicate"], ev[0][0],
            f"System imbalance {side}: peak {peak[1]:g} {peak[2]} at {_fmt(peak[0])} UTC, "
            f"{len(ev)} quarter-hour(s) beyond +/-{p['abs_above']} {peak[2]} between {_fmt(ev[0][0])} and {ev[-1][0] + QH:%H:%M} UTC",
            f"imbalance_extreme:{peak[5]}:{ev[0][0].isoformat()}",
            happened_to=ev[-1][0] + QH, new_value=peak[1], unit=peak[2],
            baseline={"abs_above": p["abs_above"]},
            claim_ids=[x[3] for x in ev], source_ids=sorted({x[4] for x in ev}),
            products=["imbalance"], regions=["BE"], publisher="Elia"))
    return out


def daily_move(conn, p: dict) -> list[Change]:
    pts = series(conn, p["predicate"])
    days: dict = {}
    for h, v, unit, cid, sid, subj in pts:
        days.setdefault(h.date(), []).append((v, sid, subj, unit))
    full = sorted(d for d, vs in days.items() if len(vs) == 96)       # only complete UTC days
    out = []
    for prev, cur in zip(full, full[1:]):
        a = statistics.fmean(v for v, *_ in days[prev])
        b = statistics.fmean(v for v, *_ in days[cur])
        if abs(a) < 10:                                               # % of ~0 is meaningless
            continue
        pct = (b - a) / abs(a) * 100
        if abs(pct) <= p["pct"]:
            continue
        subj, unit = days[cur][0][2], days[cur][0][3]
        out.append(Change(
            "daily_move", "notable", subj, p["predicate"],
            dt.datetime.combine(cur, dt.time(), dt.timezone.utc),
            f"Daily average imbalance price {cur}: {b:.2f} {unit}, {pct:+.0f}% vs {prev} ({a:.2f} {unit})",
            f"daily_move:{subj}:{cur}",
            happened_to=dt.datetime.combine(cur, dt.time(), dt.timezone.utc) + dt.timedelta(days=1),
            old_value=round(a, 2), new_value=round(b, 2), unit=unit,
            baseline={"previous_day": str(prev), "pct_threshold": p["pct"]},
            source_ids=sorted({s for _, s, *_ in days[prev] + days[cur]}),
            products=["imbalance"], regions=["BE"], publisher="Elia"))
    return out


# ------------------------------------------------------------------ document rules
REGION = {"CREG": "BE", "Elia": "BE", "ACER": "EU", "European Commission": "EU", "ENTSO-E": "EU"}
PRODUCTS = ("aFRR", "mFRR", "FCR")
PDF_LINE = re.compile(r"\n?Full document \(PDF\):.*$", re.S)


def _documents(conn) -> dict[str, list[tuple]]:
    """All versions per document URL, oldest first: (id, publisher, title, published_at, fetched_at, text)."""
    docs: dict[str, list[tuple]] = {}
    for row in conn.execute("""SELECT url, id, publisher, title, published_at, fetched_at, coalesce(raw_text, '')
                               FROM approved_sources WHERE coalesce(kind, 'data') <> 'data'
                               ORDER BY url, fetched_at, id"""):
        docs.setdefault(row[0], []).append(row[1:])
    return docs


def _words(text: str, words: list[str]) -> list[str]:
    return [w for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, re.I)]


def new_document(conn, p: dict) -> list[Change]:
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for url, versions in _documents(conn).items():
        sid, pub, title, published, fetched, text = versions[0]
        when = published or fetched
        if now - when > dt.timedelta(days=p["max_age_days"]):
            continue
        # match_in: "title" (default; whole texts mention 'capacity' everywhere) or "text"
        hits = _words(title or "" if p.get("match_in", "title") == "title" else f"{title or ''} {text}",
                      p["watch_words"])
        out.append(Change(
            "new_document", "notable" if hits else "info", pub, "published_document", when,
            f"{pub} published \"{title}\" ({when:%Y-%m-%d})" + (f"; mentions {', '.join(hits)}" if hits else ""),
            f"new_document:{url}", title=title, source_ids=[sid], publisher=pub,
            baseline={"watch_words_found": hits},
            products=[w for w in hits if w in PRODUCTS], regions=[REGION.get(pub, "EU")]))
    return out


def document_version(conn, p: dict) -> list[Change]:
    out = []
    for url, versions in _documents(conn).items():
        for old, new in zip(versions, versions[1:]):
            if old[5] == new[5]:
                continue
            only_pdf = PDF_LINE.sub("", old[5]).strip() == PDF_LINE.sub("", new[5]).strip()
            what = "only the list of attached PDF links changed" if only_pdf else \
                f"text changed ({len(old[5])} -> {len(new[5])} characters)"
            out.append(Change(
                "document_version", "info" if only_pdf else "notable", new[1], "published_document", new[4],
                f"{new[1]} \"{new[2]}\": new version fetched {new[4]:%Y-%m-%d %H:%M} UTC; {what}",
                f"document_version:{new[0]}", title=new[2], source_ids=[old[0], new[0]], publisher=new[1],
                baseline={"previous_version": old[0], "only_pdf_links": only_pdf},
                regions=[REGION.get(new[1], "EU")]))
    return out


VERB = {"fines": "fines", "decides_on": "decides on", "approves": "approves", "consults_on": "consults on",
        "applies_to": "applies to"}


def _stable_key(conn, rows) -> int:
    """The group's first line among ALL its lines, flagged ones included: when a bubble is later flagged
    (a value, a person or a role), the alert is CORRECTED under the same key, not raised again as new."""
    first = rows[0]
    row = conn.execute("""
        SELECT min(r.id) FROM relations r
        WHERE r.source_id = %s AND r.predicate = %s AND r.verdict = 'supported' AND r.origin = 'extracted'
          AND canonical_entity(r.subject_id) = %s""", (first[8], first[1], first[11])).fetchone()
    return row[0] or first[0]


def graph_fact(conn, p: dict) -> list[Change]:
    """New verified fact lines from the knowledge graph (graph_lines: verified, approved, merged names)."""
    now = dt.datetime.now(dt.timezone.utc)
    # One alert per (who, what they do, document): three lines about one fine are ONE alert, not three.
    groups: dict[tuple, list[tuple]] = {}
    for row in conn.execute("""
            SELECT g.id, g.predicate, s.name, s.kind, o.name, o.kind, g.quote, g.detail, g.source_id, src.publisher,
                   coalesce(g.published_at, src.published_at, src.fetched_at), g.subject_cid
            FROM graph_lines g JOIN entities s ON s.id = g.subject_cid JOIN entities o ON o.id = g.object_cid
            JOIN approved_sources src ON src.id = g.source_id
            WHERE g.origin = 'extracted' AND g.verdict = 'supported' AND g.predicate = ANY(%s)
            ORDER BY g.id""", (p["predicates"],)):
        if row[10] is None or now - row[10] > dt.timedelta(days=p.get("max_age_days", 60)):
            continue
        groups.setdefault((row[11], row[1], row[8]), []).append(row)
    out = []
    for (_cid, pred, sid), rows in groups.items():
        first = rows[0]
        subj, pub, published = first[2], first[9], first[10]
        objs = list(dict.fromkeys(r[4] for r in rows))
        # the quote that carries a number (an amount, a date) says most; else the first one
        # the quote that carries a number (an amount, a date) says most. Quotes come from ALL the group's
        # verified lines, also those whose other end was flagged (a role): a quote is the source's own words.
        all_quotes = [q for (q,) in conn.execute("""
            SELECT r.quote FROM relations r WHERE r.source_id = %s AND r.predicate = %s AND r.verdict = 'supported'
              AND r.origin = 'extracted' AND canonical_entity(r.subject_id) = %s ORDER BY r.id""",
            (sid, pred, first[11]))] or [r[6] for r in rows]
        quote = next((q for q in all_quotes if re.search(r"\d", q)), first[6])
        q = quote if len(quote) <= 220 else quote[:217] + "..."
        products = sorted({r[4] for r in rows if r[5] == "product"} | ({subj} if first[3] == "product" else set())
                          | set(_words(" ".join(r[6] for r in rows), list(PRODUCTS))))
        severity = ("major" if pred in p.get("major", []) else "info" if pred in p.get("info", []) else "notable")
        what = f"{subj} {VERB.get(pred, pred)} {'; '.join(objs[:4])}" + (f" (+{len(objs) - 4} more)" if len(objs) > 4 else "")
        out.append(Change(
            "graph_fact", severity, subj, pred, published,
            f'{what}: "{q}" ({pub}, {published:%Y-%m-%d})',
            f"graph:{_stable_key(conn, rows)}", title=what, source_ids=[sid], publisher=pub,
            baseline={"relation_ids": [r[0] for r in rows], "objects": objs}, products=products,
            regions=[REGION.get(pub, "EU")]))
    return out


# ------------------------------------------------------------------ revisions (the 3 dates at work)
def _history(conn):
    """Each claim next to the previous claim for the same quarter-hour and series."""
    return conn.execute("""
        SELECT * FROM (
          SELECT id, subject, predicate, happened_at, value_num::float, unit, source_id, published_at,
                 qualifiers->>'quality_status' AS q,
                 lag(id)        OVER w AS prev_id,
                 lag(value_num::float) OVER w AS prev_value,
                 lag(published_at) OVER w AS prev_published,
                 lag(qualifiers->>'quality_status') OVER w AS prev_q,
                 lag(source_id) OVER w AS prev_source
          FROM approved_claims WHERE value_num IS NOT NULL
          WINDOW w AS (PARTITION BY subject, predicate, happened_at ORDER BY learned_at, id)
        ) x WHERE prev_id IS NOT NULL""").fetchall()


def _pub(t):
    return f"{t:%Y-%m-%d %H:%M}" if t else "?"


# Grid Intel series (gi_*, gridintel_event) are re-pulled and refined on purpose: measured values settle,
# forecasts update. A later value there is normal, not a revision worth an alert. The rule is for a
# published Elia value (imbalance price, system imbalance) that changed after publication.
REVISION_SKIP_PREFIXES = ("gi_", "gridintel_")


def _series_names(conn) -> dict:
    return dict(conn.execute("SELECT key, name FROM market_series").fetchall())


def revision(conn, p: dict) -> list[Change]:
    out = []
    names = None
    for (cid, subj, pred, hap, val, unit, sid, pub, q, pid, pval, ppub, pq, psid) in _history(conn):
        if pval is None or abs(val - pval) < 1e-9 or (pred or "").startswith(REVISION_SKIP_PREFIXES):
            continue
        names = names if names is not None else _series_names(conn)
        when = [f"first published {_pub(ppub)}" if ppub else None, f"revised {_pub(pub)}" if pub else None]
        when = ", ".join(w for w in when if w)
        out.append(Change(
            "revision", "major", subj, pred, hap,
            f"Elia revised {names.get(pred, pred.replace('_', ' '))} for {_fmt(hap)} UTC: {pval:g} -> {val:g} {unit or ''}"
            + (f" ({when})" if when else ""),
            f"revision:{cid}", old_value=pval, new_value=val, unit=unit,
            baseline={"previous_claim": pid}, claim_ids=[pid, cid], source_ids=sorted({psid, sid}),
            products=["imbalance"], regions=["BE"], publisher="Elia"))
    return out


def validation(conn, p: dict) -> list[Change]:
    out = []
    for (cid, subj, pred, hap, val, unit, sid, pub, q, pid, pval, ppub, pq, psid) in _history(conn):
        if q == pq or (pval is not None and abs(val - pval) >= 1e-9):     # value changes are revisions
            continue
        out.append(Change(
            "validation", "info", subj, pred, hap,
            f"{pred} for {_fmt(hap)} UTC ({val:g} {unit or ''}): quality status {pq} -> {q}",
            f"validation:{cid}", old_value=pval, new_value=val, unit=unit,
            baseline={"previous_status": pq, "status": q}, claim_ids=[pid, cid], source_ids=sorted({psid, sid}),
            products=["imbalance"], regions=["BE"], publisher="Elia"))
    return out


TYPE_WORDS = {"deadline": "deadline", "consultation": "consultation closes", "effective_date": "applies from",
              "publication": "planned publication", "decision": "decision"}


def _topic_events(conn, where: str, args: tuple) -> list[tuple]:
    return conn.execute(f"""
        SELECT e.id, e.topic_key, e.topic, e.event_type, e.event_date, e.title, e.quote, e.source_id, e.publisher,
               e.published_at, coalesce(t.products, '{{}}'), t.parent
        FROM approved_topic_events e JOIN topics t ON t.key = e.topic_key WHERE {where}
        ORDER BY e.event_date""", args).fetchall()


def _topic_change(rule: str, sev: str, r: tuple, when: dt.datetime, verb: str) -> Change:
    eid, key, topic, etype, day, title, quote, sid, pub, published, products, parent = r
    q = " ".join(quote.split()[:30])
    return Change(rule, sev, pub, etype, when,
                  f"{topic}: {verb} on {day:%d %b %Y}: {title} (\"{q}\", {pub}"
                  + (f", {published:%Y-%m-%d})" if published else ")"),
                  f"{rule}:{eid}", title=title, source_ids=[sid], publisher=pub, products=list(products),
                  baseline={"event_id": eid, "event_date": day.isoformat(), "event_type": etype,
                            "topics": [key] + ([parent] if parent else [])})


def topic_deadline(conn, p: dict) -> list[Change]:
    """A verified deadline / consultation closing / date of effect in the next N days (once per event)."""
    today = dt.date.today()
    rows = _topic_events(conn, "e.event_type IN ('deadline', 'consultation', 'effective_date', 'publication') "
                               "AND e.event_date BETWEEN %s AND %s", (today, today + dt.timedelta(days=p["days_ahead"])))
    return [_topic_change("topic_deadline", "notable", r,
                          dt.datetime.combine(r[4], dt.time(), dt.timezone.utc), TYPE_WORDS[r[3]]) for r in rows]


def topic_decision(conn, p: dict) -> list[Change]:
    """A verified decision in a document published in the last N days."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p["max_age_days"])
    rows = _topic_events(conn, "e.event_type = 'decision' AND e.published_at >= %s", (since,))
    return [_topic_change("topic_decision", "notable", r, r[9] or dt.datetime.combine(r[4], dt.time(), dt.timezone.utc),
                          "decision") for r in rows]


# ------------------------------------------------------------------ News agent
def news_story(conn, p: dict) -> list[Change]:
    """A top news story with a verified brief (the current ranking, score >= min_score, lead article published in the
    last N days); once per lead article. Notable when it names Belgium or a tracked company; info otherwise."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p.get("max_age_days", 7))
    out = []
    for (sid, rank, score, reasons, regions, cids, tps, pubs, head, what, quote, pub, published, members) in conn.execute("""
            SELECT lead_source_id, rank, score, reasons, regions, company_ids, topics, publishers, headline, what,
                   quote, lead_publisher, lead_published, member_ids
            FROM approved_news WHERE brief_id IS NOT NULL AND score >= %s AND lead_published >= %s
            ORDER BY rank""", (p.get("min_score", 6), since)):
        sev = "notable" if ("BE" in regions or cids) else "info"
        out.append(Change(
            "news_story", sev, pub, "news", published,
            f"{head}: {what} (\"{' '.join(quote.split()[:30])}\", {pub}, {published:%Y-%m-%d}). "
            f"Ranked #{rank} for Elia: {'; '.join(reasons)}.",
            f"news_story:{sid}", title=head, source_ids=list(members), publisher=pub,
            regions=[r for r in regions if r != "EU"],
            baseline={"rank": rank, "score": score, "company_ids": list(cids), "topics": list(tps)}))
    return out


# ------------------------------------------------------------------ Grid mix agent
def grid_mix(conn, p: dict) -> list[Change]:
    """Per complete UTC day of the last N days (Belgium, ENTSO-E; computed in the grid_day view):
    the renewable share at its highest / lowest of the trailing window (notable; needs 7 earlier complete days),
    and a day-ahead load forecast that missed by forecast_notable_pct or more on average (notable; major from
    forecast_major_pct)."""
    rows = conn.execute("""SELECT day, renewable_share_pct, forecast_mape_pct, forecast_bias_mw, load_peak_mw,
                                  low_carbon_share_pct, source_ids FROM grid_day WHERE complete ORDER BY day""").fetchall()
    since = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=p.get("days", 7))
    win, out = p.get("window_days", 30), []
    for i, (day, ren, mape, bias, peak, lowc, sids) in enumerate(rows):
        if day < since:
            continue
        at = dt.datetime.combine(day, dt.time(), dt.timezone.utc)
        before = [float(r[1]) for r in rows[max(0, i - win):i] if r[1] is not None and (day - r[0]).days <= win]
        if ren is not None and len(before) >= 7 and (float(ren) > max(before) or float(ren) < min(before)):
            hi = float(ren) > max(before)
            out.append(Change(
                "grid_mix", "notable", "Belgium generation mix", "renewable_share", at,
                f"Belgium {day}: renewable share {float(ren):g}% of generation, the {'highest' if hi else 'lowest'} "
                f"of the last {len(before) + 1} complete days (previous range {min(before):g}% to {max(before):g}%; "
                f"low-carbon {float(lowc):g}%). Computed from ENTSO-E values.",
                f"grid_mix:{day}:renewable_{'high' if hi else 'low'}", happened_to=at + dt.timedelta(days=1),
                new_value=float(ren), unit="%", source_ids=list(sids or []), publisher="ENTSO-E",
                title=f"Renewable share {'high' if hi else 'low'}: {float(ren):g}%",
                baseline={"window_min": min(before), "window_max": max(before), "days": len(before),
                          "topics": ["generation"]}))
        if mape is not None and float(mape) >= p.get("forecast_notable_pct", 5):
            sev = "major" if float(mape) >= p.get("forecast_major_pct", 10) else "notable"
            out.append(Change(
                "grid_mix", sev, "Belgium load forecast", "load_forecast_error", at,
                f"Belgium {day}: the day-ahead load forecast was off by {float(mape):g}% on average (bias "
                f"{float(bias):+g} MW, positive = forecast too high); load peaked at {float(peak):,.0f} MW. "
                "Computed from ENTSO-E values.",
                f"grid_mix:{day}:forecast_error", happened_to=at + dt.timedelta(days=1), new_value=float(mape),
                unit="%", source_ids=list(sids or []), publisher="ENTSO-E",
                title=f"Load forecast off by {float(mape):g}%", baseline={"bias_mw": float(bias), "topics": ["demand"]}))
    return out


# ------------------------------------------------------------------ Financial agent
FIN_MAJOR = {"capital_increase", "bond_issue", "credit_rating"}


def financial_fact(conn, p: dict) -> list[Change]:
    """A verified company financial fact from a document published in the last N days (once per fact).
    Major for a tracked company's guidance, capital increase, bond or rating; notable for a tracked company; else info."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p.get("max_age_days", 45))
    out = []
    for (fid, company, cid, metric, status, value, unit, vtext, period, title, quote, sid, pub,
         published, learned) in conn.execute("""
            SELECT id, company, company_id, metric, status, value, unit, value_text, period, title, quote, source_id,
                   publisher, published_at, learned_at
            FROM approved_fin_facts WHERE coalesce(published_at, learned_at) >= %s
            ORDER BY coalesce(published_at, learned_at), id""", (since,)):
        sev = "major" if cid and (status == "guidance" or metric in FIN_MAJOR) else "notable" if cid else "info"
        val = f"{float(value):g} {unit or ''}".strip() if value is not None else (vtext or "")
        q = " ".join(quote.split()[:30])
        out.append(Change(
            "financial_fact", sev, company, metric, published or learned,
            f"{company}: {metric.replace('_', ' ')} {val} for {period} ({status}): {title} (\"{q}\", {pub}"
            + (f", {published:%Y-%m-%d})" if published else ")"),
            f"financial_fact:{fid}", title=title, new_value=float(value) if value is not None else None, unit=unit,
            source_ids=[sid], publisher=pub,
            baseline={"fact_id": fid, "metric": metric, "status": status, "period": period,
                      "company_ids": [cid] if cid else [], "topics": []}))
    return out


# ------------------------------------------------------------------ Technology agent
TECH_NEAR = {"NL", "FR", "DE", "LU", "GB", "EU"}


def tech_signal(conn, p: dict) -> list[Change]:
    """A verified technology signal from a document published in the last N days (once per signal).
    Notable when it concerns Belgium, or is a milestone / policy in a neighbour or the EU; otherwise info."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p.get("max_age_days", 30))
    out = []
    for (gid, key, tech, kind, stage, project, title, value, unit, day, prec, regions, quote, sid, pub,
         published, learned) in conn.execute("""
            SELECT id, tech_key, technology, kind, stage, project, title, value, unit, event_date, date_precision,
                   regions, quote, source_id, publisher, published_at, learned_at
            FROM approved_tech_signals WHERE coalesce(published_at, learned_at) >= %s
            ORDER BY coalesce(published_at, learned_at), id""", (since,)):
        regions = list(regions or [])
        sev = "notable" if "BE" in regions or (kind in ("milestone", "policy") and set(regions) & TECH_NEAR)             else "info"
        q = " ".join(quote.split()[:30])
        val = f" ({float(value):g} {unit or ''})".replace(" )", ")") if value is not None else ""
        out.append(Change(
            "tech_signal", sev, pub, kind, published or learned,
            f"{tech}: {title}{val} (\"{q}\", {pub}" + (f", {published:%Y-%m-%d})" if published else ")"),
            f"tech_signal:{gid}", title=title, new_value=float(value) if value is not None else None, unit=unit,
            source_ids=[sid], publisher=pub, regions=regions,
            baseline={"signal_id": gid, "kind": kind, "stage": stage, "project": project,
                      "event_date": day.isoformat() if day else None, "date_precision": prec,
                      "topics": [key, "technology"]}))
    return out


# ------------------------------------------------------------------ Geopolitical agent
GEO_NEAR = {"NL", "FR", "DE", "LU", "GB", "NO", "EU"}


def geo_severity(theme: str, kind: str, regions) -> str:
    """Same rule as agent.geopolitics.severity (the collector image does not ship the agent package)."""
    regions = set(regions or [])
    if theme == "infrastructure_security" and kind == "event" and "BE" in regions:
        return "major"
    if ("BE" in regions or (kind in ("event", "measure") and regions & GEO_NEAR)
            or (theme == "infrastructure_security" and kind in ("event", "risk") and regions & (GEO_NEAR | {"BE"}))):
        return "notable"
    return "info"


def geo_signal(conn, p: dict) -> list[Change]:
    """A verified geopolitical signal from a document published in the last N days (once per signal)."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p.get("max_age_days", 30))
    out = []
    for (gid, key, theme, kind, title, value, unit, day, prec, regions, quote, sid, pub,
         published, learned) in conn.execute("""
            SELECT id, theme_key, theme, kind, title, value, unit, event_date, date_precision,
                   regions, quote, source_id, publisher, published_at, learned_at
            FROM approved_geo_signals WHERE coalesce(published_at, learned_at) >= %s
            ORDER BY coalesce(published_at, learned_at), id""", (since,)):
        regions = list(regions or [])
        q = " ".join(quote.split()[:30])
        val = f" ({float(value):g} {unit or ''})".replace(" )", ")") if value is not None else ""
        out.append(Change(
            "geo_signal", geo_severity(key, kind, regions), pub, kind, published or learned,
            f"{theme}: {title}{val} (\"{q}\", {pub}" + (f", {published:%Y-%m-%d})" if published else ")"),
            f"geo_signal:{gid}", title=title, new_value=float(value) if value is not None else None, unit=unit,
            source_ids=[sid], publisher=pub, regions=regions,
            baseline={"signal_id": gid, "kind": kind, "event_date": day.isoformat() if day else None,
                      "date_precision": prec, "topics": [key, "geopolitics"]}))
    return out


# ------------------------------------------------------------------ Companies agent
def _positions(conn) -> list[dict]:
    keys = ("id", "company_id", "company", "topic_key", "topic_name", "stance", "kind", "statement", "quote",
            "source_id", "publisher", "published_at", "parent", "products")
    return [dict(zip(keys, r)) for r in conn.execute("""
        SELECT p.id, p.company_id, p.company, p.topic_key, p.topic_name, p.stance, p.kind, p.statement, p.quote,
               p.source_id, p.publisher, p.published_at, t.parent, coalesce(t.products, '{}')
        FROM approved_company_positions p JOIN topics t ON t.key = p.topic_key
        WHERE p.published_at IS NOT NULL ORDER BY p.company_id, p.topic_key, p.published_at, p.id""")]


def stance_changes(rows: list[dict]) -> list[tuple[dict, dict]]:
    """(before, after) pairs where a company's stance on a topic changed over time. Rows: one company and
    topic, oldest first. 'neutral' is no stance, so it neither starts nor ends a change; the same stance
    again is no change; on the same day nothing is a change (two sentences of one document)."""
    out, last = [], None
    for r in rows:
        if r["stance"] == "neutral":
            continue
        if last and r["stance"] != last["stance"] and r["published_at"].date() != last["published_at"].date():
            out.append((last, r))
        last = r
    return out


def _company_change(rule: str, sev: str, r: dict, summary: str, key: str, baseline: dict) -> Change:
    return Change(rule, sev, r["company"], r["topic_key"], r["published_at"], summary, key, title=r["statement"][:200],
                  source_ids=[r["source_id"]], publisher=r["publisher"], products=list(r["products"]),
                  baseline={"company_id": r["company_id"], "company_ids": [r["company_id"]], "position_id": r["id"],
                            "topics": [r["topic_key"]] + ([r["parent"]] if r["parent"] else []), **baseline})


def position_change(conn, p: dict) -> list[Change]:
    """A company's verified stance on a topic differs from its earlier verified stance (once per pair)."""
    groups: dict = {}
    for r in _positions(conn):
        groups.setdefault((r["company_id"], r["topic_key"]), []).append(r)
    out = []
    for rows in groups.values():
        for a, b in stance_changes(rows):
            q = " ".join(b["quote"].split()[:30])
            out.append(_company_change(
                "position_change", "notable", b,
                f"{b['company']} changed its stance on {b['topic_name']}: {a['stance'].replace('_', ' ')} "
                f"({a['published_at']:%d %b %Y}, {a['publisher']}) -> {b['stance'].replace('_', ' ')} "
                f"({b['published_at']:%d %b %Y}): \"{q}\" ({b['publisher']})",
                f"position_change:{a['id']}:{b['id']}",
                {"before_id": a["id"], "before_stance": a["stance"], "after_stance": b["stance"]}))
    return out


def company_statement(conn, p: dict) -> list[Change]:
    """A new verified position / statement of a tracked company, from a recent document (once each)."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p["max_age_days"])
    out = []
    for r in _positions(conn):
        if r["published_at"] >= since:
            q = " ".join(r["quote"].split()[:30])
            out.append(_company_change(
                "company_statement", "info", r,
                f"{r['company']} ({r['kind'].replace('_', ' ')} on {r['topic_name']}): \"{q}\" "
                f"({r['publisher']}, {r['published_at']:%Y-%m-%d})",
                f"company_statement:{r['id']}", {"stance": r["stance"], "kind": r["kind"]}))
    return out


# ------------------------------------------------------------------ Markets agent
FLAG_WORDS = {"high_anomaly": "unusually high day", "low_anomaly": "unusually low day", "volatile": "volatile day",
              "calm": "calm day", "long": "long (surplus) day", "short": "short (deficit) day",
              "big_move": "big move vs the month before"}
PROVIDER = {"elia": ("Elia", ["BE"], "BE"), "entsoe": ("ENTSO-E", ["BE"], "BE"),
            "worldbank": ("World Bank", [], "global"), "gridintel": ("Grid Intel", ["BE"], "BE")}


def _market_flags(conn, flags: tuple, max_age_days: int) -> list[Change]:
    since = dt.date.today() - dt.timedelta(days=max_age_days)
    out = []
    for (fid, series, day, flag, sev, value, reason, claim_ids, source_ids, ctx, key, name, unit, products,
         topic, parent, provider, freq) in conn.execute("""
            SELECT f.id, f.series, f.day, f.flag, f.severity, f.value, f.reason, f.claim_ids, f.source_ids, f.context,
                   split_part(f.dedup_key, '#', 1), m.name, m.unit, m.products, m.topic_key, t.parent, m.provider,
                   m.frequency
            FROM current_market_flags f JOIN market_series m ON m.key = f.series LEFT JOIN topics t ON t.key = m.topic_key
            WHERE f.flag = ANY(%s) AND f.day >= %s - CASE WHEN m.frequency = 'month' THEN 31 ELSE 0 END
            ORDER BY f.day, f.id""", (list(flags), since)):
        ctx_txt = ""
        if ctx:
            ctx_txt = (" Same day, as context only (not a cause): "
                       + "; ".join(f"{c['publisher']}: {c['what'][:80]}" for c in ctx[:2]) + ".")
        rule = "market_anomaly" if flag.endswith("anomaly") or flag == "big_move" else "market_regime"
        start = dt.datetime.combine(day, dt.time(), dt.timezone.utc)
        monthly = freq == "month"
        end = (dt.datetime.combine((day.replace(day=28) + dt.timedelta(days=4)).replace(day=1), dt.time(),
                                   dt.timezone.utc) if monthly else start + dt.timedelta(days=1))
        pub, regions, subject = PROVIDER.get(provider, ("Elia", ["BE"], "BE"))
        words = FLAG_WORDS[flag].replace(" day", " month") if monthly else FLAG_WORDS[flag]
        out.append(Change(rule, sev, subject, series, start,
                          f"{name}, {day:{'%B %Y' if monthly else '%d %b %Y'}}: {words}: {reason}.{ctx_txt}",
                          f"market:{key}", happened_to=end,
                          new_value=float(value) if value is not None else None, unit=unit,
                          claim_ids=list(claim_ids), source_ids=list(source_ids), products=list(products),
                          regions=regions, publisher=pub,
                          baseline={"flag_id": fid, "flag": flag, "series": series,
                                    "topics": [x for x in (topic, parent) if x], "context": ctx}))
    return out


def market_anomaly(conn, p: dict) -> list[Change]:
    """A day far outside its series' recent days (Markets agent flag)."""
    return _market_flags(conn, ("high_anomaly", "low_anomaly", "big_move"), p["max_age_days"])


def market_regime(conn, p: dict) -> list[Change]:
    """A volatile / calm / long / short day (Markets agent flag)."""
    return _market_flags(conn, ("volatile", "calm", "long", "short"), p["max_age_days"])


# ------------------------------------------------------------------ Infrastructure & procurement agent (TED)
def _notices(conn, where: str, args: tuple) -> list[tuple]:
    try:
        return conn.execute(f"""
            SELECT id, notice_id, notice_type, buyer, buyer_group, country, title, cpv_codes, value_eur, currency,
                   deadline, award_date, winner, matched, url, published_at, source_id, first_notice_id, versions
            FROM current_procurement_notices WHERE {where} ORDER BY id""", args).fetchall()
    except Exception:                 # view not there yet (migrations 32, 35)
        conn.rollback()
        return []


def _regions(country: str) -> list[str]:
    return sorted({{"BEL": "BE", "DEU": "DE"}.get(c.strip(), c.strip()) for c in (country or "").split(",") if c.strip()})


def procurement_deadline(conn, p: dict) -> list[Change]:
    """An open tender (Elia group, or grid equipment in BE/DE) closes in the next N days (once per notice)."""
    today = dt.date.today()
    out = []
    for (nid, pid, ntype, buyer, group, country, title, cpv, value, cur, deadline, _, _, matched, url, published,
         sid, first, versions) in _notices(conn, "deadline BETWEEN %s AND %s AND notice_type NOT LIKE 'can%%'",
                          (today, today + dt.timedelta(days=p["days_ahead"]))):
        val = f", value {float(value):,.0f} {cur} as stated" if value is not None else ""
        out.append(Change("procurement_deadline", "notable", buyer, "tender_deadline",
                          dt.datetime.combine(deadline, dt.time(), dt.timezone.utc),
                          f"Tender closes {deadline:%d %b %Y}: {buyer}: {title}{val} (TED {pid})",
                          f"procurement_deadline:{first}", title=title, source_ids=[sid], publisher="TED",
                          regions=_regions(country),
                          baseline={"notice_id": pid, "first_notice_id": first, "versions": versions,
                                    "deadline": deadline.isoformat(), "cpv": list(cpv),
                                    "matched": list(matched), "url": url, "topics": []}))
    return out


def procurement_award(conn, p: dict) -> list[Change]:
    """A contract award by the Elia group published in the last N days."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p["max_age_days"])
    out = []
    for (nid, pid, ntype, buyer, group, country, title, cpv, value, cur, deadline, award, winner, matched, url,
         published, sid, first, versions) in _notices(conn, "buyer_group = 'Elia group' AND notice_type LIKE 'can%%' "
                                           "AND published_at >= %s", (since,)):
        val = f" for {float(value):,.0f} {cur} as stated" if value is not None else ""
        out.append(Change("procurement_award", "notable" if value is not None else "info", buyer, "contract_award",
                          published, f"{buyer} awarded {title}" + (f" to {winner}" if winner else "") + val
                          + (f" (contract {award:%d %b %Y})" if award else "") + f" (TED {pid})",
                          f"procurement_award:{first}", title=title, new_value=float(value) if value is not None else None,
                          unit=cur, source_ids=[sid], publisher="TED", regions=_regions(country),
                          baseline={"notice_id": pid, "winner": winner, "cpv": list(cpv), "url": url, "topics": []}))
    return out


# ------------------------------------------------------------------ Outages agent
def _outage_rows(conn, p: dict) -> list[dict]:
    keys = ("id", "feed", "message_id", "version", "asset_name", "company_id", "fuel", "zone", "unavailable_mw",
            "installed_mw", "starts_at", "ends_at", "planned", "status", "reason", "publisher", "url", "source_id",
            "learned_at", "published_at")
    try:
        return [dict(zip(keys, r)) for r in conn.execute("""
            SELECT id, feed, message_id, version, asset_name, company_id, fuel, bidding_zone, unavailable_mw,
                   installed_mw, starts_at, ends_at, planned, status, reason, publisher, url, source_id, learned_at,
                   published_at
            FROM approved_outage_events WHERE NOT planned AND bidding_zone = ANY(%s)
            ORDER BY feed, message_id, version, id""", (p["zones"],))]
    except Exception:                   # table not there yet (migration 34)
        conn.rollback()
        return []


def _outage_change(rule: str, sev: str, r: dict, summary: str, key: str, old=None) -> Change:
    return Change(rule, sev, r["asset_name"], "unavailable_mw", r["starts_at"], summary, key,
                  happened_to=r["ends_at"], old_value=old, new_value=float(r["unavailable_mw"] or 0), unit="MW",
                  title=f"Outage {r['asset_name']}", source_ids=[r["source_id"]], publisher=r["publisher"],
                  regions=[r["zone"]],
                  baseline={"outage_id": r["id"], "message_id": r["message_id"], "version": r["version"],
                            "fuel": r["fuel"], "url": r["url"], "topics": ["outages"],
                            "company_ids": [r["company_id"]] if r["company_id"] else []})


def _when(t) -> str:
    return f"{t:%d %b %Y %H:%M} UTC" if t else "open end"


def outage_events(rows: list[dict], p: dict, now: dt.datetime) -> list[tuple[str, dict, dict | None]]:
    """(rule, version, previous version) for new big forced outages and big updates to them. Pure: easy to test.
    New: the first version of a message, min_mw or more, published by the publisher in the last max_age_days.
    Update: a later version of such a message that moves the end later or changes the MW by mw_change or more.
    A message whose latest version is cancelled or has ended gives no alert (old versions are not judged alone)."""
    latest = {}
    for r in rows:
        latest[(r["feed"], r["message_id"])] = r
    out, prev = [], {}
    for r in rows:
        k = (r["feed"], r["message_id"])
        before = prev.get(k)
        prev[k] = r
        last = latest[k]
        if last["status"] == "cancelled" or (last["ends_at"] is not None and last["ends_at"] < now):
            continue
        mw = float(r["unavailable_mw"] or 0)
        recent = (r.get("published_at") or r["learned_at"]) >= now - dt.timedelta(days=p["max_age_days"])
        ended = r["ends_at"] is not None and r["ends_at"] < now
        if not recent or ended or r["status"] == "cancelled":
            continue
        if before is None:
            if mw >= p["min_mw"]:
                out.append(("outage_new", r, None))
            continue
        bmw = float(before["unavailable_mw"] or 0)
        if max(mw, bmw) < p["min_mw"]:
            continue
        later = r["ends_at"] and before["ends_at"] and r["ends_at"] > before["ends_at"]
        if later or abs(mw - bmw) >= p.get("mw_change", 50):
            out.append(("outage_update", r, before))
    return out


def outage_new(conn, p: dict) -> list[Change]:
    """A new forced outage of 100 MW or more in BE or a neighbour (once per message)."""
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for rule, r, _ in outage_events(_outage_rows(conn, p), p, now):
        if rule != "outage_new":
            continue
        mw = float(r["unavailable_mw"])
        out.append(_outage_change(
            "outage_new", "major" if mw >= 500 else "notable", r,
            f"Forced outage in {r['zone']}: {r['asset_name']}" + (f" ({r['fuel']})" if r["fuel"] else "")
            + f", {mw:,.0f} MW unavailable from {_when(r['starts_at'])} to {_when(r['ends_at'])}"
            + (f". Reason: {r['reason'][:120]}" if r["reason"] else "") + f" ({r['publisher']}, message version {r['version']})",
            f"outage_new:{r['feed']}:{r['message_id']}"))
    return out


def outage_update(conn, p: dict) -> list[Change]:
    """A later version of a big forced outage: later end, or a MW change of 50 or more (once per version)."""
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for rule, r, b in outage_events(_outage_rows(conn, p), p, now):
        if rule != "outage_update":
            continue
        what = []
        if r["ends_at"] and b["ends_at"] and r["ends_at"] > b["ends_at"]:
            what.append(f"end moved from {_when(b['ends_at'])} to {_when(r['ends_at'])}")
        if abs(float(r["unavailable_mw"] or 0) - float(b["unavailable_mw"] or 0)) >= p.get("mw_change", 50):
            what.append(f"unavailable MW {float(b['unavailable_mw'] or 0):,.0f} -> {float(r['unavailable_mw'] or 0):,.0f}")
        out.append(_outage_change(
            "outage_update", "notable", r,
            f"Outage update in {r['zone']}: {r['asset_name']}: {'; '.join(what)} ({r['publisher']}, version "
            f"{b['version']} -> {r['version']})", f"outage_update:{r['feed']}:{r['message_id']}:v{r['version']}",
            old=float(b["unavailable_mw"] or 0)))
    return out


GI_SEVERITY = {"warning": "info", "serious": "notable", "critical": "major"}
_RANK = {"info": 0, "notable": 1, "major": 2}
GI_REGIONS = {"be": ["BE"], "nl": ["NL"], "fr": ["FR"], "de-lu": ["DE", "LU"], "fcr": ["BE"]}


def gridintel_event(conn, p: dict) -> list[Change]:
    """An anomaly event found by Grid Intel's rules (gridintel.py stores them as claims). Its severity maps
    warning -> info, serious -> notable, critical -> major; only events at min_severity or above become changes."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p.get("max_age_days", 30))
    out = []
    for cid, sid, value, unit, start, q in conn.execute("""
            SELECT DISTINCT ON (subject) id, source_id, value_num::float, unit, happened_at, qualifiers
            FROM approved_claims WHERE predicate = 'gridintel_event' AND happened_at >= %s
            ORDER BY subject, learned_at DESC, id DESC""", (since,)):
        sev = GI_SEVERITY.get(q.get("severity"), "info")
        if _RANK[sev] < _RANK[p.get("min_severity", "notable")]:
            continue
        series = q.get("gridintel_series") or ""
        rule = q.get("rule") or ""
        out.append(Change(
            "gridintel_event", sev, q.get("series_name") or series, q.get("predicate"), start,
            f"{q.get('title')} ({q.get('series_name')}). {q.get('detail')} Found by Grid Intel rule {rule}"
            + (f"; origin: {q['origin']}" if q.get("origin") else "") + ".",
            f"gridintel_event:{q.get('event_id')}",
            happened_to=dt.datetime.fromisoformat(q["ts_end"]) if q.get("ts_end") else None,
            new_value=value, unit=unit, title=q.get("title"),
            baseline={"rule": rule, "threshold": q.get("threshold"), "gridintel_severity": q.get("severity"),
                      "gridintel_series": series, "link": q.get("link")},
            claim_ids=[cid], source_ids=[sid],
            products=["imbalance"] if "imbalance" in rule else [],
            regions=GI_REGIONS.get(series.split(".")[0], []), publisher="Grid Intel"))
    return out


_CONF = {"low": 0, "medium": 1, "high": 2}


def gridintel_analysis(conn, p: dict) -> list[Change]:
    """What Grid Intel's specialist agents concluded about a rare change in a market series, or about whether a news
    item shows in the data (gridintel.py, adapter grid_intel_agents). A model-written explanation, so the summary says
    whose reading it is. Changes: only those rarer than about 1 in min_every_days days; news: only when the agents see
    (or expect) an effect in the data. Below min_confidence nothing is raised."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p.get("max_age_days", 30))
    kinds = set(p.get("kinds", ["change", "news"]))
    out = []
    for cid, sid, value, start, q in conn.execute("""
            SELECT DISTINCT ON (subject) id, source_id, value_num::float, happened_at, qualifiers
            FROM approved_claims WHERE predicate = 'gridintel_analysis' AND happened_at >= %s
            ORDER BY subject, learned_at DESC, id DESC""", (since,)):
        kind = q.get("kind")
        if kind not in kinds or _CONF.get(q.get("confidence"), 0) < _CONF[p.get("min_confidence", "medium")]:
            continue
        if kind == "change" and (value or 0) < p.get("min_every_days", 30) and not q.get("beyond"):
            continue
        if kind == "news" and q.get("impact") not in ("already visible", "expected"):
            continue
        cause = next(iter(q.get("causes") or []), None)
        about = (q.get("series_name") or q.get("gridintel_series") or "a market series") if kind == "change"             else f"news '{q.get('news_title')}'"
        rarity = (f" (about 1 in {value:,.0f} days{', beyond 13 months of history' if q.get('beyond') else ''})"
                  if kind == "change" and value else "")
        summary = (f"Grid Intel's agents on {about}{rarity}: {q.get('headline')} {q.get('what_happened') or ''}".strip()
                   + (f" Most likely cause ({cause['confidence']} confidence): {cause['cause']}." if cause else "")
                   + (f" Impact on the data: {q.get('impact')}." if kind == "news" else "")
                   + f" This is the agents' reading ({', '.join(q.get('agents') or []) or 'specialists'}; "
                     f"{q.get('model') or 'LLM'}), with every number checked against their evidence, "
                     f"not a measurement.")
        series = q.get("gridintel_series") or ""
        out.append(Change(
            "gridintel_analysis", "notable", about, None, start, summary,
            f"gridintel_analysis:{kind}:{q.get('finding_id') or q.get('news_id')}",
            happened_to=_utc_day_end(q.get("day_to")) if q.get("day_to") else None,
            new_value=value if kind == "change" else None, unit="days (1 in N)" if kind == "change" and value else None,
            title=q.get("headline"),
            baseline={"kind": kind, "investigation_id": q.get("investigation_id"), "confidence": q.get("confidence"),
                      "gridintel_series": series or None, "detector": q.get("detector"), "impact": q.get("impact"),
                      "link": q.get("link"), "generated_by": q.get("generated_by"), "model": q.get("model")},
            claim_ids=[cid], source_ids=[sid],
            regions=GI_REGIONS.get(series.split(".")[0], []) if series else [], publisher="Grid Intel"))
    return out


def _utc_day_end(day: str) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(day[:10]), dt.time(23, 59), dt.timezone.utc)


CONSULT_REGIONS = {"CREG": ["BE"], "ACER": ["EU"]}


def _consultation_rows(conn, where: str, args: tuple) -> list[tuple]:
    try:
        return conn.execute(f"""SELECT id, publisher, code, title, url, status, opened_at, deadline, policy_area,
                                       source_id, first_seen FROM approved_consultations WHERE {where}
                                ORDER BY deadline NULLS LAST, id""", args).fetchall()
    except Exception:                       # the table comes with migration 39
        conn.rollback()
        return []


def consultation_open(conn, p: dict) -> list[Change]:
    """A public consultation that is open now and was first seen in the last max_age_days."""
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=p.get("max_age_days", 30))
    out = []
    for cid, pub, code, title, url, status, opened, deadline, area, sid, first in _consultation_rows(
            conn, "status = 'open' AND (opened_at >= %s OR first_seen >= %s)", (since, since)):
        until = f"until {deadline:%d %b %Y}" if deadline else "deadline not stated"
        name = title if code and title.startswith(code) else f"{code}: {title}"
        out.append(Change("consultation_open", "notable", pub, None, opened or first,
                          f"{pub} opened public consultation {name} ({until})."
                          + (f" Policy area: {area}." if area else ""),
                          f"consultation_open:{url}", happened_to=deadline, title=title,
                          baseline={"code": code, "url": url, "policy_area": area},
                          source_ids=[sid] if sid else [], regions=CONSULT_REGIONS.get(pub, []), publisher=pub))
    return out


def consultation_deadline(conn, p: dict) -> list[Change]:
    """An open public consultation that closes within days_before days."""
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for cid, pub, code, title, url, status, opened, deadline, area, sid, first in _consultation_rows(
            conn, "status = 'open' AND deadline BETWEEN %s AND %s", (now, now + dt.timedelta(days=p.get("days_before", 14)))):
        days = (deadline.astimezone(dt.timezone.utc).date() - now.date()).days     # calendar days, not hours
        when = "today" if days <= 0 else "tomorrow" if days == 1 else f"in {days} days"
        what = title[len(code):].lstrip(" :-–") if code and title.startswith(code) else title
        out.append(Change("consultation_deadline", "notable", pub, None, deadline,
                          f"Consultation {code} by {pub} closes on {deadline:%d %b %Y} ({when}): {what}.",
                          f"consultation_deadline:{url}:{deadline:%Y-%m-%d}", title=title,
                          baseline={"code": code, "url": url, "deadline": deadline.isoformat()},
                          source_ids=[sid] if sid else [], regions=CONSULT_REGIONS.get(pub, []), publisher=pub))
    return out


RULES = {"price_spike": price_spike, "negative_price": negative_price,
         "daily_move": daily_move, "imbalance_extreme": imbalance_extreme,
         "new_document": new_document, "document_version": document_version,
         "revision": revision, "validation": validation, "graph_fact": graph_fact,
         "topic_deadline": topic_deadline, "topic_decision": topic_decision,
         "position_change": position_change, "company_statement": company_statement,
         "market_anomaly": market_anomaly, "market_regime": market_regime,
         "procurement_deadline": procurement_deadline, "procurement_award": procurement_award,
         "outage_new": outage_new, "outage_update": outage_update, "gridintel_event": gridintel_event,
         "gridintel_analysis": gridintel_analysis,
         "tech_signal": tech_signal, "geo_signal": geo_signal, "financial_fact": financial_fact,
         "grid_mix": grid_mix, "news_story": news_story,
         "consultation_open": consultation_open, "consultation_deadline": consultation_deadline}


# ------------------------------------------------------------------ run
def _current(conn, key: str):
    """The latest version of an event (its dedup_key, or key#2, key#3 ... for corrections)."""
    return conn.execute("""
        SELECT id, summary, severity, new_value, old_value,
               (SELECT count(*) FROM changes v WHERE split_part(v.dedup_key, '#', 1) = %(k)s) AS versions
        FROM changes c WHERE split_part(c.dedup_key, '#', 1) = %(k)s
          AND NOT EXISTS (SELECT 1 FROM changes n WHERE n.supersedes = c.id)""", {"k": key}).fetchone()


def _same(row, c: Change) -> bool:
    def num(v):
        return None if v is None else round(float(v), 6)
    return (row[1] == c.summary and row[2] == c.severity
            and num(row[3]) == num(c.new_value) and num(row[4]) == num(c.old_value))


def save(conn, changes: list[Change], reason: str | None = None) -> tuple[int, int]:
    """Insert new events; if a known event now reads differently, add a CORRECTING row
    (append-only: the old row stays, the new one points to it with a reason)."""
    new = corrected = 0
    with conn.transaction():
        for c in changes:
            cur_row = _current(conn, c.dedup_key)
            if cur_row and _same(cur_row, c):
                continue
            supersedes, key, why = None, c.dedup_key, None
            if cur_row:
                supersedes, key = cur_row[0], f"{c.dedup_key}#{cur_row[5] + 1}"
                why = reason or "re-detected: the rule's output for this event changed"
            conn.execute("""
                INSERT INTO changes (rule, severity, subject, predicate, happened_from, happened_to, old_value,
                    new_value, unit, baseline, summary, title, claim_ids, source_ids, products, regions,
                    publisher, dedup_key, supersedes, correction_reason)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (c.rule, c.severity, c.subject, c.predicate, c.happened_from, c.happened_to, c.old_value,
                 c.new_value, c.unit, Jsonb(c.baseline) if c.baseline is not None else None, c.summary,
                 c.title, c.claim_ids, c.source_ids, c.products, c.regions, c.publisher, key,
                 supersedes, why))
            if supersedes:
                corrected += 1
                print(f"  CORRECTION of change {supersedes}: {c.summary[:110]}")
            else:
                new += 1
    return new, corrected


def run(args) -> int:
    with store.connect() as conn:
        active = rules(conn)
        found: list[Change] = []
        for name, fn in RULES.items():
            if name in active:
                got = fn(conn, active[name])
                print(f"  {name:18} {len(got)} found")
                found += got
        conn.rollback()
        new, corrected = (0, 0) if args.dry_run else save(conn, found, args.reason)
        delivered = 0 if args.dry_run else watch.deliver(conn)
    order = {"major": 0, "notable": 1, "info": 2}
    if not args.quiet:
        for c in sorted(found, key=lambda c: (order[c.severity], c.happened_from)):
            print(f"  [{c.severity:7}] {c.summary}")
    print(f"\n{len(found)} change(s) found: " + ("dry run, nothing written" if args.dry_run else
                                               f"{new} new, {corrected} corrected, "
                                               f"{len(found) - new - corrected} unchanged; "
                                               f"{delivered} new notification(s) for watches"))
    return 0


def add_parser(sub) -> None:
    d = sub.add_parser("detect", help="find changes in approved data (once, for everyone)")
    d.add_argument("--dry-run", action="store_true")
    d.add_argument("--reason", help="logged on any correcting entry this run creates")
    d.add_argument("--quiet", action="store_true", help="only print the totals and corrections")
    d.set_defaults(func=run)
