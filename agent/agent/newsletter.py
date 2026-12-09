"""Newsletter agent: a newsletter built from the user's own prompts, one section per prompt, sent by email.

A user writes sections in plain words ("Tell me about CREG decisions on tariffs", "New outages in Belgium and how
long they last"). For each issue, every section's prompt goes through the Ask agent for the issue's period:
the same tools on approved data only, the code's citation check and the verifier (agent/__main__.py answer()).
What a check removes stays visible in the issue; a section with nothing new says so instead of padding.
The issue is stored (newsletter_issues, migration 51) and sent on the newsletter's channel (common/channels.py:
email with an HTML body; Mailpit by default, real SMTP when configured).

  agent newsletter list --as ana                 a user's newsletters and their last issue
  agent newsletter run <id> [--send]             write an issue now (and send it)
  agent newsletter send <issue id>               send a written issue (again)
  agent newsletter due [--dry-run]               write and send every scheduled issue that is due (run_daily step)

Cost: one Ask run per section, about $0.0005 to $0.002 each with the default models; the daily budget
(LLM_DAILY_BUDGET_USD) stops it like any other question.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html as h
import json
import math
import os
import re
import sys
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from common import channels

from . import citations

UTC = dt.timezone.utc
BRUSSELS = ZoneInfo("Europe/Brussels")
PERIOD_DAYS = {"daily": 1, "weekly": 7, "manual": 7}
NOTHING = "Nothing new from approved sources on this in this period."
MARK = {"supported": "✓", "partly": "◐", "not_verified": "⚠"}
APP_URL = os.environ.get("APP_URL", "").rstrip("/")


# ------------------------------------------------------------------ data
def _one(conn, sql: str, args=()) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, args).fetchone()


def _all(conn, sql: str, args=()) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, args).fetchall()


def load(conn, nid: int) -> dict:
    nl = _one(conn, "SELECT * FROM newsletters WHERE id = %s", (nid,))
    if not nl:
        raise LookupError(f"no newsletter {nid}")
    nl["sections"] = _all(conn, """SELECT id, position, title, prompt FROM newsletter_sections
                                   WHERE newsletter_id = %s ORDER BY position, id""", (nid,))
    return nl


def period(conn, nl: dict, now: dt.datetime, trigger: str = "manual") -> tuple[dt.datetime, dt.datetime]:
    """One cadence back to now. A scheduled issue starts where the last scheduled one ended (if that is recent),
    so nothing falls between two issues; a manual one (a preview) always covers the whole cadence."""
    days = PERIOD_DAYS[nl["cadence"]]
    start = now - dt.timedelta(days=days)
    if trigger == "schedule":
        last = _one(conn, """SELECT max(period_to) AS t FROM newsletter_issues
                             WHERE newsletter_id = %s AND trigger = 'schedule'""", (nl["id"],))
        if last and last["t"] and now - dt.timedelta(days=2 * days) < last["t"] < now:
            start = last["t"]
    return start, now


# ------------------------------------------------------------------ one section = alerts picked by code + one checked Ask run
# Words of a prompt that say nothing about its subject ("tell me about new ...").
FILLER = set("""tell notify let know keep posted update updates inform show give send want would like please about
regarding concerning when whenever any anything everything something new news latest recent recently happen happens
happened happening this that these those week weeks day days month today yesterday the and for with from into what
which who whom how why where are was were been being have has had will can could should must also more most other
only all each per their there here them they our your you its it's not but than then just very much many some""".split())
# Not for a newsletter: the system's own health, and calm / volatile days (hundreds a week, nobody acts on them).
SKIP_RULES = ["source_health", "market_regime"]
# What an alert is about, without the "Same day, as context only (not a cause): ..." note markets alerts carry.
ABOUT = """concat_ws(' ', c.title, split_part(c.summary, ' Same day, as context only', 1), c.subject, c.publisher,
                       replace(c.rule, '_', ' '))"""


def question_for(prompt: str, start: dt.datetime, end: dt.datetime) -> str:
    """The user's prompt, limited to the issue's period (the tools take dates; the model reads them here)."""
    p = re.sub(r"\s+", " ", prompt).strip().rstrip(".!?:;")
    return (f"{p}. Only what happened or was published from {start:%Y-%m-%d} to {end:%Y-%m-%d} (UTC days). "
            f"Answer in at most 4 short sentences, the most important first.")


def keywords(prompt: str) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9-]{2,}", prompt)]
    return list(dict.fromkeys(w.replace("-", "") for w in words if w not in FILLER))[:16]


def word_counts(conn, words: list[str], start: dt.datetime, end: dt.datetime) -> tuple[int, list[int]]:
    """How many of the period's alerts contain each word (the period's own vocabulary decides what is common)."""
    cols = ", ".join("count(*) FILTER (WHERE v @@ to_tsquery('english', %s))" for _ in words)
    row = conn.execute(f"""SELECT count(*), {cols} FROM (
                             SELECT to_tsvector('english', {ABOUT}) AS v FROM approved_changes c
                             WHERE c.detected_at >= %s AND c.detected_at < %s AND c.rule <> ALL(%s)) x""",
                       (*words, start, end, SKIP_RULES)).fetchone()
    return row[0], list(row[1:])


def distinctive(conn, words: list[str], start: dt.datetime, end: dt.datetime,
                share: float = 0.25) -> dict[str, float]:
    """word -> weight (rarer = heavier, log(total / count)). Words no alert contains are dropped; words that more
    than `share` of the alerts contain ("belgium", "price") are dropped too, unless nothing else is left."""
    if not words:
        return {}
    total, counts = word_counts(conn, words, start, end)
    found = {w: n for w, n in zip(words, counts) if n}
    rare = {w: n for w, n in found.items() if n / total <= share}
    use = rare or found
    return {w: math.log((total + 1) / n) for w, n in use.items()}


def matching_alerts(conn, prompt: str, start: dt.datetime, end: dt.datetime, limit: int = 5) -> list[dict]:
    """Alerts of the period (approved sources only, latest version) about what the prompt names. Each alert scores
    the weights of the prompt's words it contains; with three or more words in play it must contain at least two,
    so one shared word ("Elia" as publisher) is not enough. No model: the alert texts were written and checked
    by the agents."""
    weights = distinctive(conn, keywords(prompt), start, end)
    if not weights:
        return []
    words = list(weights)
    need = 2 if len(words) >= 3 else 1
    hit = " + ".join("(v @@ to_tsquery('english', %s))::int" for _ in words)
    score = " + ".join(f"(v @@ to_tsquery('english', %s))::int * {weights[w]:.4f}" for w in words)
    rows = _all(conn, f"""
        WITH m AS (
          SELECT c.id, c.rule, c.severity, c.title, c.summary, c.publisher, c.happened_from, c.source_ids,
                 c.baseline->>'link' AS link, to_tsvector('english', {ABOUT}) AS v
          FROM approved_changes c
          WHERE c.detected_at >= %s AND c.detected_at < %s AND c.rule <> ALL(%s)
            AND NOT EXISTS (SELECT 1 FROM approved_changes n WHERE n.supersedes = c.id)
            AND c.summary NOT LIKE 'Withdrawn:%%'),
        s AS (SELECT m.*, {hit} AS hits, {score} AS score FROM m)
        SELECT s.id, s.rule, s.severity, s.title, s.summary, s.happened_from, s.link, s.hits, s.score,
               (SELECT json_agg(json_build_object('id', x.id, 'publisher', x.publisher, 'title', x.title, 'url', x.url))
                FROM approved_sources x WHERE x.id = ANY(s.source_ids)) AS sources
        FROM s WHERE s.hits >= %s
        ORDER BY s.score * CASE s.severity WHEN 'major' THEN 1.5 WHEN 'notable' THEN 1.2 ELSE 1 END DESC,
                 s.happened_from DESC
        LIMIT %s""", (start, end, SKIP_RULES, *words, *words, need, limit))
    return [{"change_id": r["id"], "rule": r["rule"], "severity": r["severity"],
             "text": _first_sentences((r["summary"] or r["title"] or "").split(" Same day, as context only")[0], 2),
             "title": r["title"], "when": str(r["happened_from"]), "matched": r["hits"],
             "links": [{"label": x["publisher"] or "source", "url": x["url"], "title": x["title"]}
                       for x in (r["sources"] or [])[:3] if x.get("url")] +
                      ([{"label": "Grid Intel", "url": r["link"], "title": None}] if r["link"] else [])}
            for r in rows]


def _first_sentences(text: str, n: int) -> str:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip())
    out = " ".join(parts[:n])
    return out if len(out) <= 400 else out[:397].rsplit(" ", 1)[0] + "..."


_NOISE = re.compile(r",?\s*\(?\b(?:with )?citations?\b:?\s*\)?", re.I)


def tidy(sentences: list[dict]) -> list[dict]:
    """Small models write list markers, "with citation" and the same sentence twice: clean that, keep one of each."""
    out, seen = [], set()
    for s in sentences:
        text = _NOISE.sub(" ", s["text"]).strip().lstrip("-•* ").strip()
        key = re.sub(r"\W+", " ", citations.CITE.sub("", text)).strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({**s, "text": text})
    return out


def section(conn, sec: dict, start: dt.datetime, end: dt.datetime) -> dict:
    from .__main__ import answer
    alerts = matching_alerts(conn, sec["prompt"], start, end)
    q = question_for(sec["prompt"], start, end)
    r = answer(conn, q)
    cited = tidy([s for s in r["sentences"] if s["citations"]])
    return {"title": sec["title"], "prompt": sec["prompt"], "question": q, "run_id": r["run_id"],
            "empty": not cited and not alerts, "sentences": cited, "alerts": alerts, "removed": r["removed"],
            "sources": r["sources"], "verified": r["verified"], "cost_usd": round(float(r["cost_usd"]), 6),
            "tools": r["route"]["tools"]}


# ------------------------------------------------------------------ rendering
def plain(sentence: dict) -> str:
    """The sentence without its [claim:12] tags (they become links)."""
    t = citations.CITE.sub("", sentence["text"])
    t = re.sub(r"\[\s*\]|\(\s*\)", "", t)
    return re.sub(r"\s+([.,;:])", r"\1", re.sub(r"\s{2,}", " ", t)).strip().lstrip("-• ")


def _mark(sentence: dict) -> str:
    v = sentence.get("verification")
    return MARK.get(v["verdict"], "⚠") if v else "⚠"


def render_html(nl: dict, issue: dict) -> str:
    esc = h.escape
    f, t = issue["period_from"], issue["period_to"]
    parts = [f"""<!DOCTYPE html><html><body style="margin:0;background:#f4f5f7;font-family:Segoe UI,Arial,sans-serif;color:#1f2328">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="max-width:640px;background:#ffffff;border-radius:10px;border:1px solid #e3e5e8">
<tr><td style="padding:28px 32px 8px">
<div style="font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:#6a737d">Market Radar newsletter</div>
<h1 style="margin:6px 0 4px;font-size:24px;line-height:1.25">{esc(nl['title'])}</h1>
<div style="font-size:13px;color:#6a737d">{f:%d %b %Y} to {t:%d %b %Y}</div>"""]
    if nl.get("intro"):
        parts.append(f'<p style="font-size:15px;line-height:1.55;margin:16px 0 0">{esc(nl["intro"])}</p>')
    parts.append("</td></tr>")
    for s in issue["sections"]:
        parts.append(f"""<tr><td style="padding:20px 32px 4px;border-top:1px solid #eef0f2">
<h2 style="margin:0 0 2px;font-size:18px">{esc(s['title'])}</h2>
<div style="font-size:12px;color:#8a939c;margin-bottom:10px">You asked: {esc(s['prompt'])}</div>""")
        if s["empty"]:
            parts.append(f'<p style="font-size:14px;color:#6a737d;margin:0 0 12px">{NOTHING}</p>')
        if s["sentences"]:
            parts.append('<div style="font-size:12px;font-weight:600;color:#6a737d;margin:4px 0 6px">IN SHORT</div>')
            parts.append('<ul style="padding-left:18px;margin:0 0 12px">')
            for sen in s["sentences"]:
                links = " ".join(
                    f'<a href="{esc(c["url"])}" style="color:#0969da;text-decoration:none;font-size:12px">'
                    f'[{esc(c["publisher"] or c["label"])}]</a>' if c.get("url") else
                    f'<span style="color:#6a737d;font-size:12px">[{esc(c["publisher"] or c["label"])}]</span>'
                    for c in sen["citations"])
                parts.append(f'<li style="font-size:15px;line-height:1.55;margin:0 0 8px">{esc(plain(sen))} {links} '
                             f'<span title="checked" style="color:#1a7f37;font-size:12px">{_mark(sen)}</span></li>')
            parts.append("</ul>")
        if s.get("alerts"):
            parts.append('<div style="font-size:12px;font-weight:600;color:#6a737d;margin:4px 0 6px">NEW THIS PERIOD</div>')
            parts.append('<ul style="padding-left:18px;margin:0 0 12px">')
            for a in s["alerts"]:
                colour = {"major": "#cf222e", "notable": "#9a6700"}.get(a["severity"], "#6a737d")
                links = " ".join(f'<a href="{esc(l["url"])}" style="color:#0969da;text-decoration:none;font-size:12px">'
                                 f'[{esc(l["label"])}]</a>' for l in a["links"])
                parts.append(f'<li style="font-size:14px;line-height:1.5;margin:0 0 8px">'
                             f'<span style="color:{colour};font-size:11px;font-weight:600;text-transform:uppercase">'
                             f'{esc(a["severity"])}</span> {esc(a["text"])} {links}</li>')
            parts.append("</ul>")
        if s["removed"]:
            parts.append(f'<div style="font-size:12px;color:#8a939c;margin:0 0 12px">{len(s["removed"])} sentence'
                         f'{"s" if len(s["removed"]) != 1 else ""} removed by the checks.</div>')
        parts.append("</td></tr>")
    link = f'{APP_URL}/newsletters/issues/{issue["id"]}' if APP_URL and issue.get("id") else ""
    parts.append(f"""<tr><td style="padding:16px 32px 24px;border-top:1px solid #eef0f2;font-size:12px;color:#6a737d;line-height:1.5">
Every sentence cites an approved source; ✓ means a second model checked that the source says it.
Written from your prompts by the Market Radar newsletter agent.{f' <a href="{esc(link)}" style="color:#0969da">Open this issue in the app</a>.' if link else ''}
</td></tr></table></td></tr></table></body></html>""")
    return "".join(parts)


def message(nl: dict, issue: dict) -> channels.Message:
    """The same issue for the plain-text part, Teams and the log: section headings, then each sentence."""
    items = []
    for s in issue["sections"]:
        items.append(channels.Item(f"== {s['title']} =="))
        if s["empty"]:
            items.append(channels.Item(NOTHING))
        for sen in s["sentences"]:
            items.append(channels.Item(plain(sen), _mark(sen),
                                       [(c["publisher"] or c["label"], c["url"]) for c in sen["citations"] if c.get("url")]))
        for a in s.get("alerts") or []:
            items.append(channels.Item(f"[{a['severity']}] {a['text']}", "",
                                       [(l["label"], l["url"]) for l in a["links"]]))
    f, t = issue["period_from"], issue["period_to"]
    return channels.Message(kind="newsletter", title=issue["title"], items=items,
                            facts=[("Period", f"{f:%d %b %Y} to {t:%d %b %Y}")],
                            footer="Every sentence cites an approved source; ✓ = checked by a second model.")


# ------------------------------------------------------------------ issues
def build(conn, nid: int, *, trigger: str = "manual", send: bool = False, now: dt.datetime | None = None,
          log=print) -> dict:
    """Write one issue: every section through the Ask agent, then store it (and send it)."""
    nl = load(conn, nid)
    if not nl["sections"]:
        raise ValueError("this newsletter has no sections yet: add at least one prompt")
    start, end = period(conn, nl, now or dt.datetime.now(UTC), trigger)
    sections = []
    for sec in nl["sections"]:
        log(f"  section {sec['position']}: {sec['title']}")
        s = section(conn, sec, start, end)
        log(f"    {len(s['alerts'])} alerts, {len(s['sentences'])} sentences kept, {len(s['removed'])} removed, "
            f"${s['cost_usd']:.5f}"
            + ("  (nothing new)" if s["empty"] else ""))
        sections.append(s)
    issue = {"newsletter_id": nid, "owner": nl["owner"], "period_from": start, "period_to": end,
             "title": f"{nl['title']} · {end.astimezone(BRUSSELS):%d %b %Y}", "sections": sections,
             "cost_usd": round(sum(s["cost_usd"] for s in sections), 6), "trigger": trigger}
    issue["text_body"] = channels.as_text(message(nl, issue))
    issue["html"] = render_html(nl, issue)        # without the app link until the id exists
    issue["id"] = conn.execute("""INSERT INTO newsletter_issues (newsletter_id, owner, period_from, period_to, trigger,
                                      title, sections, html, text_body, cost_usd)
                                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                               (nid, nl["owner"], start, end, trigger, issue["title"],
                                Jsonb(json.loads(json.dumps(sections, default=str))), issue["html"],
                                issue["text_body"], issue["cost_usd"])).fetchone()[0]
    if APP_URL:
        issue["html"] = render_html(nl, issue)
        conn.execute("UPDATE newsletter_issues SET html = %s WHERE id = %s", (issue["html"], issue["id"]))
    if send:
        issue["delivery"] = deliver(conn, issue["id"])
    return issue


def deliver(conn, issue_id: int) -> dict:
    row = _one(conn, "SELECT * FROM newsletter_issues WHERE id = %s", (issue_id,))
    if not row:
        raise LookupError(f"no issue {issue_id}")
    nl = load(conn, row["newsletter_id"])
    msg = message(nl, {**row, "sections": row["sections"]})
    d = channels.send(conn, row["owner"], nl["channel"], msg, html=row["html"], email_to=nl["email"],
                      newsletter_issue_id=issue_id)
    conn.execute("UPDATE newsletter_issues SET delivery = %s, sent_at = CASE WHEN %s THEN now() ELSE sent_at END "
                 "WHERE id = %s", (Jsonb(d), d["status"] in ("sent", "stub"), issue_id))
    return d


def due_list(conn, now: dt.datetime) -> list[dict]:
    """Active scheduled newsletters whose send time today (Brussels) has passed and that have no scheduled issue
    since then. Weekly ones only on their weekday."""
    out = []
    local = now.astimezone(BRUSSELS)
    for nl in _all(conn, "SELECT * FROM newsletters WHERE active AND cadence IN ('daily', 'weekly') ORDER BY id"):
        if nl["cadence"] == "weekly" and local.isoweekday() != nl["weekday"]:
            continue
        at = dt.datetime.combine(local.date(), dt.time(nl["send_hour"]), BRUSSELS).astimezone(UTC)
        if now < at:
            continue
        done = _one(conn, """SELECT 1 FROM newsletter_issues WHERE newsletter_id = %s AND trigger = 'schedule'
                             AND created_at >= %s""", (nl["id"], at))
        if not done:
            out.append(nl)
    return out


def run_due(conn, dry_run: bool = False, now: dt.datetime | None = None) -> int:
    from .__main__ import Refused
    now = now or dt.datetime.now(UTC)
    due = due_list(conn, now)
    print(f"{len(due)} newsletter{'s' if len(due) != 1 else ''} due")
    for nl in due:
        print(f"[{nl['id']}] {nl['title']} ({nl['owner']}, {nl['cadence']}, {nl['channel']})")
        if dry_run:
            continue
        try:
            issue = build(conn, nl["id"], trigger="schedule", send=True, now=now)
            print(f"  issue {issue['id']}: ${issue['cost_usd']:.5f}, delivery {issue['delivery']['status']} "
                  f"({issue['delivery']['detail']})")
        except Refused as e:
            print(f"  STOPPED: {e}")
            return e.code
        except Exception as e:  # one bad newsletter never stops the others
            print(f"  FAILED: {type(e).__name__}: {e}")
    return 0


# ------------------------------------------------------------------ command line
def main(argv: list[str]) -> int:
    a = argparse.ArgumentParser(prog="agent newsletter")
    sub = a.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list")
    s.add_argument("--as", dest="by", required=True)
    s = sub.add_parser("run")
    s.add_argument("id", type=int)
    s.add_argument("--send", action="store_true")
    s = sub.add_parser("send")
    s.add_argument("issue", type=int)
    s = sub.add_parser("due")
    s.add_argument("--dry-run", action="store_true")
    args = a.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if args.cmd == "list":
            for nl in _all(conn, """SELECT n.*, (SELECT count(*) FROM newsletter_sections s WHERE s.newsletter_id = n.id) AS n,
                                           (SELECT max(created_at) FROM newsletter_issues i WHERE i.newsletter_id = n.id) AS last
                                    FROM newsletters n WHERE owner = %s ORDER BY id""", (args.by.lower(),)):
                print(f"[{nl['id']}] {nl['title']}: {nl['n']} sections, {nl['cadence']} at {nl['send_hour']}:00 "
                      f"via {nl['channel']}, last issue {nl['last'] or 'never'}")
            return 0
        if args.cmd == "send":
            print(json.dumps(deliver(conn, args.issue)))
            return 0
        if args.cmd == "due":
            return run_due(conn, args.dry_run)
        from .__main__ import Refused
        try:
            issue = build(conn, args.id, send=args.send)
        except Refused as e:
            print(e)
            return e.code
        print(f"issue {issue['id']}: {issue['title']}, ${issue['cost_usd']:.5f}"
              + (f", delivery {issue['delivery']['status']} ({issue['delivery']['detail']})" if args.send else ""))
        print(issue["text_body"])
        return 0
