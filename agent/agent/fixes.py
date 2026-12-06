"""Code checks on an answer, before the citation checker and the verifier.

1. repair_stat_citations: a sentence that states a daily mean / median / percentile / spread but cites a claim
   (or a made-up id) gets the citation of the stats row that holds that number. The number is not touched.
2. check_extremes: a sentence that says highest / lowest / peak / maximum / minimum and cites a claim must cite
   the TRUE extreme of that series in the period. Code recomputes it from the database; a wrong one is replaced by
   a code-written sentence citing the true extreme (or removed when that is not possible).
3. add_flagged_extremes: an answer about an unusual / volatile day that leaves out the extreme the Markets agent
   flagged (the day's lowest for an unusually low day, highest for a high one, both for a volatile one) gets one
   code-written sentence with that value and its claim citation. Runs after the verifier: no model can drop it.
"""
from __future__ import annotations

import datetime as dt
import re

from . import citations

CITE_ANY = re.compile(r"\[\s*(?:claim|source|doc)\s*:[^\]]*\]", re.I)
NUM = re.compile(r"(?<![\w.:/-])-?\d[\d,]*(?:\.\d+)?(?![\w:/])")
HIGH = re.compile(r"\b(?:highest|maximum|max|peak(?:ed)?|record|top)\b", re.I)
LOW = re.compile(r"\b(?:lowest|minimum|min|bottom|trough)\b", re.I)
ORDINAL = re.compile(r"\b(?:second|third|2nd|3rd|top \d+|average|mean|median|percentile|daily)\b", re.I)
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
DATE_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")(?:\s+(\d{4}))?", re.I)
# "December 3" / "December 3, 2026" -- but never the "20" of "December 2026" (a day is not followed by a digit)
DATE_MDY = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", re.I)
DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _f(t: str):
    try:
        return float(t.replace(",", ""))
    except ValueError:
        return None


def repair_stat_citations(text: str, seen) -> tuple[str, list[str]]:
    stat = getattr(seen, "stat_cites", {}) or {}
    if not stat:
        return text, []
    out, fixes = [], []
    for sent in citations.sentences(text):
        cites = CITE_ANY.findall(sent)
        body = CITE_ANY.sub("", sent)
        nums = [n for n in map(_f, NUM.findall(citations.DATES.sub("", body))) if n is not None]
        # a claim citation on a stats sentence is wrong even when source citations sit next to it
        claimish = cites and any(c.lower().lstrip("[ ").startswith("claim") for c in cites)
        targets = {stat.get(round(n, 2)) for n in nums if round(n, 2) in stat}
        if claimish and nums and len(targets) == 1 and None not in targets \
                and all(round(n, 2) in stat or abs(n) < 32 or (n.is_integer() and 1900 <= n <= 2100)
                        for n in nums):                       # small ints and years: dates, not values
            cite = targets.pop()
            new = CITE_ANY.sub("", sent).rstrip()
            new = (new[:-1].rstrip() + f" {cite}.") if new.endswith(".") else f"{new} {cite}"
            new = re.sub(r"\s{2,}", " ", new)
            fixes.append({"fix": "stat_citation", "before": sent, "after": new})
            out.append(new)
        else:
            out.append(sent)
    return "\n".join(out), fixes


def _period(question: str, fallback: dt.date) -> tuple[dt.date, dt.date]:
    days = []
    for d, m, y in DATE_DMY.findall(question):
        days.append((int(y or fallback.year), MONTHS[m.lower()], int(d)))
    for m, d, y in DATE_MDY.findall(question):
        days.append((int(y or fallback.year), MONTHS[m.lower()], int(d)))
    for y, m, d in DATE_ISO.findall(question):
        days.append((int(y), int(m), int(d)))
    good = []
    for y, m, d in days:
        try:
            good.append(dt.date(y, m, d))
        except ValueError:
            pass
    return (min(good), max(good)) if good else (fallback, fallback)


def _extreme(conn, predicate: str, start: dt.date, end: dt.date, high: bool):
    t0 = dt.datetime.combine(start, dt.time(), dt.timezone.utc)
    t1 = dt.datetime.combine(end, dt.time(), dt.timezone.utc) + dt.timedelta(days=1)
    return conn.execute(f"""
        WITH latest AS (SELECT DISTINCT ON (happened_at) id, value_num, unit, happened_at FROM approved_claims
                        WHERE predicate = %s AND value_num IS NOT NULL AND happened_at >= %s AND happened_at < %s
                        ORDER BY happened_at, learned_at DESC, id DESC)
        SELECT id, value_num, unit, happened_at FROM latest
        ORDER BY value_num {'DESC' if high else 'ASC'}, happened_at LIMIT 1""", (predicate, t0, t1)).fetchone()


def check_extremes(conn, text: str, question: str, seen) -> tuple[str, list[str], list[dict]]:
    """Returns (text, dropped lines for the 'removed' list, fixes). Adds corrected claims to seen."""
    out, dropped, fixes = [], [], []
    for sent in citations.sentences(text):
        hi, lo = bool(HIGH.search(sent)), bool(LOW.search(sent))
        ids = [int(i) for k, i in citations.CITE.findall(sent) if k.lower() == "claim" and int(i) in seen.claims]
        if not (hi or lo) or not ids or ORDINAL.search(sent):
            out.append(sent)
            continue
        rows = conn.execute("""SELECT id, predicate, value_num, happened_at FROM approved_claims WHERE id = ANY(%s)""",
                            (ids,)).fetchall()
        if not rows or any(r[2] is None for r in rows):
            out.append(sent)
            continue
        pred = rows[0][1]
        start, end = _period(question, rows[0][3].astimezone(dt.timezone.utc).date())
        top = _extreme(conn, pred, start, end, True)
        bot = _extreme(conn, pred, start, end, False)
        allowed = ({float(top[1])} if hi and top else set()) | ({float(bot[1])} if lo and bot else set())
        # One cited value: it must be the extreme. Several ("peaked at X ... and a deficit of Y"): at least one of
        # them must be; the others are other facts of the same sentence.
        if any(any(abs(float(r[2]) - a) < 0.01 for a in allowed) for r in rows if r[1] == pred):
            out.append(sent)
            continue
        period = f"{start:%d %b %Y}" + (f" to {end:%d %b %Y}" if end != start else "")
        if hi != lo and len(rows) == 1:            # one direction, one value: correct it from the database
            t = top if hi else bot
            word = "highest" if hi else "lowest"
            new = (f"The {word} {pred.replace('_', ' ')} from {period} (UTC) was {float(t[1]):g} {t[2] or ''} "
                   f"at {t[3]:%H:%M} UTC on {t[3]:%d %b %Y} [claim:{t[0]}].").replace("  ", " ")
            seen.claims.add(int(t[0]))
            seen.values.add(float(t[1]))
            seen.context.setdefault(f"claim:{t[0]}", []).append(
                f"{'MAXIMUM' if hi else 'MINIMUM'} {pred} from {period} (UTC days): {float(t[1]):g} {t[2] or ''} at "
                f"{t[3]:%Y-%m-%d %H:%M} UTC, recomputed by code over every approved value in the period")
            out.append(new)
            reason = (f"code: {float(rows[0][2]):g} is not the {word} {pred} from {period}; the true {word} is "
                      f"{float(t[1]):g} (corrected)")
            dropped.append(f"{sent}   <- {reason}")
            fixes.append({"fix": "extreme_corrected", "before": sent, "after": new, "reason": reason})
        else:
            reason = f"code: a cited value is not the {'highest' if hi else ''}{'/' if hi and lo else ''}" \
                     f"{'lowest' if lo else ''} {pred} from {period}"
            dropped.append(f"{sent}   <- {reason}")
            fixes.append({"fix": "extreme_removed", "before": sent, "reason": reason})
    return "\n".join(out), dropped, fixes


UNUSUAL = re.compile(r"\b(?:unusual\w*|anomal\w*|abnormal\w*|extreme\w*|volatil\w*|calm|special|odd|strange|"
                     r"normal|typical|out of the ordinary)\b", re.I)
WANTS = {"low_anomaly": ("min",), "high_anomaly": ("max",)}
FLAG_WORDS = {"low_anomaly": "unusually low", "high_anomaly": "unusually high", "volatile": "volatile",
              "calm": "calm", "long": "long (system short of energy)", "short": "short (system long)"}


def _has(text: str, value: float) -> bool:
    body = CITE_ANY.sub("", text)
    return any(abs(n - value) < 0.006 for n in map(_f, NUM.findall(body)) if n is not None)


def _num(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def add_flagged_extremes(text: str, question: str, seen, idk: str | None = None) -> tuple[str, list[dict], dict]:
    """Returns (text, fixes, ids used by the added sentences). Only for questions about an unusual day."""
    days = getattr(seen, "flagged_days", []) or []
    if not days or not UNUSUAL.search(question):
        return text, [], {"claim": set()}
    start, end = _period(question, dt.date.fromisoformat(days[0]["day"]))
    asked = [d for d in days if start <= dt.date.fromisoformat(d["day"]) <= end]
    if not asked and len(days) == 1:
        asked = days
    base = "" if (idk and text.strip() == idk) else text
    added, fixes, used = [], [], {"claim": set()}
    for d in asked:
        wants = set()
        for f in d["flags"]:
            wants |= set(WANTS.get(f, ("min", "max")))
        missing = [k for k in ("min", "max") if k in wants and not _has(base, float(d[k]))]
        if not missing:
            continue
        unit = f" {d['unit']}" if d.get("unit") else ""
        parts = []
        for k in missing:
            at = d.get(f"{k}_at")
            when = f" at {str(at)[11:16]} UTC" if at and len(str(at)) >= 16 else ""      # ISO text from the tool
            parts.append(f"{'lowest' if k == 'min' else 'highest'} value {_num(float(d[k]))}{unit}{when} "
                         f"[claim:{d[f'{k}_claim_id']}]")
            used["claim"].add(int(d[f"{k}_claim_id"]))
        day = dt.date.fromisoformat(d["day"])
        labels = ", ".join(dict.fromkeys(FLAG_WORDS.get(f, f) for f in d["flags"]))
        sent = (f"The Markets agent flagged {day.day} {day:%B %Y} ({d['series'].replace('_', ' ')}) as {labels}; "
                + " and ".join(parts) + ".")
        added.append(sent)
        fixes.append({"fix": "flagged_extreme", "day": d["day"], "series": d["series"], "added": sent})
    if not added:
        return text, [], {"claim": set()}
    return ("\n".join([s for s in [base.strip()] if s] + added)), fixes, used
