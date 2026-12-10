"""The agent loop.

  python -m agent ask "question"     answer one question
  python -m agent usage              spend so far
  python -m agent digest --as USER [--watch ID] [--period daily|weekly|all]   one-page briefing (brief.py)
  python -m agent digests --as USER  list stored briefings
  python -m agent due [--force]      pipeline step: a digest for every watch that is due
  python -m agent companies classify|list|show NAME   company profiles (companies only, never people)
  python -m agent positions extract|show|brief NAME   company positions + pre-meeting briefing
  python -m agent strategy run|show [--estimate]      Strategic Impact: business impact, risks, opportunities
  python -m agent topics classify|events|run|timeline|upcoming|list   the Topics agent
  python -m agent technology classify|signals|run|list|overview       the Technology agent
  python -m agent geopolitics classify|signals|run|list|overview      the Geopolitical agent
  python -m agent financials extract|run|list|dry-run                 the Financial agent
  python -m agent gridmix [DAY] [--days N]                            the Grid mix agent (generation, demand)
  python -m agent news rank|brief|run|list                            the News agent (top stories for Elia)
  python -m agent newsletter list|run|send|due                         the Newsletter agent (sections from prompts, email)
  python -m agent chat --channel whatsapp --from +32470000001 "question"   as if asked in a chat app

Loop: question + tool list -> model -> (tool calls -> SQL -> results -> model)* -> answer.
Guards: at most LLM_MAX_STEPS model calls (the last one may not call tools),
LLM_MAX_TOKENS output per call, 20 rows per tool, and a daily $ budget.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import uuid
from decimal import Decimal

import psycopg

from . import charts, citations, evidence, fixes, llm, router, tools, verify

SYSTEM = """You answer questions about the Belgian electricity market and its neighbours using ONLY the tools.
Data: Elia quarter-hour imbalance data (dataset ods134), and Grid Intel market data (gi_* metrics: day-ahead prices
BE/NL/FR/DE-LU, load, wind, solar, generation, flows, outages, FCR) for the last 15 days. All data times UTC.
"Day-ahead price" is gi_be_price_da (or the neighbour's), NEVER imbalance_price. Call a tool once per metric.
Dates without a year are in the current year (see "Today is" below): "3 December" is 2026-12-03 in December 2026.
Times inside documents: copy them as written; never add "UTC" (documents often use Belgian local time).
Documents: CREG publications and ACER news, searchable with search_documents (cite them as [doc:ID]).
- For "who fined / decided / consults on what" or "what is connected to X", use graph_lookup (verified facts
  with quotes; cite each as its [doc:ID]). Use the quote's own numbers, never round or add to them.
- For "why" or "what changed" questions, search documents. Only use a document if it is clearly about the
  same topic and period. If none explains it, say exactly: "No document in the database explains this."
  Never guess causes (weather, outages, etc.) that no document states.
Rules:
- Call tools to get facts. Never use outside knowledge for numbers or dates.
- If the question has several parts (e.g. a number AND what a regulator said), call a tool for EACH part
  before answering. Only cite ids that a tool returned; never make up an id.
- End EVERY sentence that states a value with its citation, copied from the tool row, before the period.
  Each row holds ready-made citations such as [claim:617] or [source:3] (for a value, a minimum, a maximum
  or an average). Write only the bracketed citation itself, nothing else.
  Example: "The highest price was 780.8 EUR/MWh at 14:15 UTC [claim:617]."
  Only cite a claim in a sentence that states that claim's own value.
- For an average, cite only its avg_cite (the source), never the min or max claim.
- For the value at one specific time, use value_at.
- Never answer with a promise ("let me fetch"): call the tool first, then answer.
- You never need to look up sources or URLs: code adds the source list. After search_documents, answer.
- One fact per sentence.
- For "what is coming up", deadlines, consultations or dates of effect on a topic, use topic_timeline (cite each
  event as its [doc:ID] and give its date as written in the quote).
- For percentiles, medians, spread, or whether a day was unusual / volatile, use market_stats (cite min/max with
  min_cite / max_cite, and mean, spread and percentiles with stats_cite). News of the same
  day is context only: never say it caused a price move.
- For what a company wants, proposes, supports or opposes, use company_positions (cite [doc:ID]; if own_source is
  false, say "according to <publisher>").
- If the user asks to see, plot, chart, compare or show a trend or distribution, call make_chart (one call), then
  describe the chart in 1-3 sentences citing the min_cite / max_cite / avg_cite it returns.
- For which outages are or were active (units, MW unavailable, planned or forced), use outages_active (cite each
  outage with its [source:ID]; give MW, start and end as in the row). Never say an outage caused a price move.
- For technology developments (storage, hydrogen, offshore wind / HVDC, solar, EVs, heat pumps, grid technology,
  nuclear: projects, capacities, costs, targets, pilots), use technology_signals (cite each as its [doc:ID]; copy
  value, unit and date as in the row; say which publisher reported it).
- For geopolitics that reaches energy (gas supply and LNG, Russia, sanctions, tariffs, export controls, critical
  raw materials and dependence on China, sabotage of subsea cables, cyber attacks, wars, EU security of supply),
  use geopolitical_signals (cite each as its [doc:ID]; copy value, unit and date as in the row; say which publisher
  reported it; "why it matters" is a fixed note per theme, not a fact about the event; never name people).
- For Belgium's generation mix, demand, load forecast error or residual load, use generation_mix (cite each day as
  its [source:ID]; copy numbers exactly; generation minus load is an estimate, never a measured flow).
- For company financials (revenue, EBITDA, net profit, capex, investment programme, RAB, net debt, dividend,
  capital increase, bonds, ratings, guidance), use company_financials (cite each as its [doc:ID]; copy value, unit
  and period exactly as in the row; say whether it is reported or guidance).
- For why a market series changed unusually, or whether news shows in the data, use gridintel_analyses (cite each
  conclusion as its [claim:ID]; say "Grid Intel's agents conclude", keep their confidence, and never present their
  explanation as a measured fact).
- If the tools do not contain the answer, say so. Be brief: at most 4 sentences."""


def spent_today(conn) -> Decimal:
    with conn.cursor() as cur:
        cur.execute("SELECT coalesce(sum(cost_usd), 0) FROM llm_usage WHERE at >= date_trunc('day', now())")
        return cur.fetchone()[0]


def log(conn, run_id, step, question, u: llm.Usage):
    with conn.transaction():
        conn.execute("""INSERT INTO llm_usage (run_id, model, step, question, tokens_in, tokens_out, cost_usd)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                     (run_id, llm.MODEL, step, question, u.tokens_in, u.tokens_out, u.cost))


class Refused(Exception):
    """A guard stopped the run (no API key, budget reached). .code is the CLI exit code."""
    def __init__(self, msg: str, code: int):
        super().__init__(msg)
        self.code = code


def answer(conn, question: str, verbose: bool = False, verify_on: bool | None = None,
           history: list[dict] | None = None, persona: str | None = None) -> dict:
    """Runs the agent loop once. Returns the checked answer as data (used by the CLI and the API).

    Two checks after the model answers: citations.check (code: numbers belong to their citations),
    then verify.judge (second model: the meaning follows from the cited items). VERIFY=off skips the second.
    history: earlier turns of a saved conversation ({"question", "answer"}, oldest first). The question is
    then first rewritten into a standalone one (agent/followup.py); everything after is unchanged."""
    t0 = time.monotonic()
    if not os.environ.get("OPENAI_API_KEY") and llm.MODEL.startswith("openai/"):
        raise Refused("OPENAI_API_KEY is not set. Add the line OPENAI_API_KEY=... to market-radar\\.env", 2)
    today = spent_today(conn)
    if today >= llm.DAILY_BUDGET:
        raise Refused(f"Daily budget reached: ${today:.4f} of ${llm.DAILY_BUDGET}. Raise LLM_DAILY_BUDGET_USD in .env.", 3)

    run_id = uuid.uuid4()
    typed, rewrite = question, llm.Usage(0, 0)
    if history:
        from . import followup
        question, rewrite = followup.standalone(history, question)
        log(conn, run_id, 0, f"follow-up: {typed}"[:200], rewrite)
        if verbose:
            print(f"  follow-up asked as: {question}")
    # Routing: the answer model only sees the 2-3 tools this question needs (plus search_documents).
    rt = router.route(conn, question, log, run_id)
    from . import briefs
    if "outlook" in rt["intents"] or briefs.by_question(question, conn):
        # Looking ahead (risks, how to prepare, what is missing), a change being considered (impact brief) or a
        # client meeting to prepare (meeting brief): facts + labelled interpretation (outlook.py, briefs.py),
        # shaped for the asker's persona.
        from . import outlook
        return outlook.answer(conn, question, typed, run_id, rt, rewrite, t0, verbose, verify_on, persona)
    schemas = [sc for sc in tools.SCHEMAS + [charts.SCHEMA] if sc["function"]["name"] in rt["tools"]]
    system = (SYSTEM + f" Today is {dt.date.today():%Y-%m-%d} (UTC).\n" + tools.METRICS_TEXT
              + "".join(f"\nNOTE: {n}" for n in rt["notes"])
              + f"\nTools for this question: {', '.join(rt['tools'])}.")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": question}]
    seen = tools.Seen()
    total = rewrite
    reply, steps = "", []
    made: list[dict] = []          # charts drawn in this run (blocks for the app)

    for step in range(1, llm.MAX_STEPS + 1):
        last = step == llm.MAX_STEPS
        if last and (seen.claims or seen.sources or seen.chunks):
            # With tools switched off, small models say "I don't have access to the data": point them at it.
            messages.append({"role": "user", "content": "Answer now, using only the tool results above (you do "
                                                        "have them). Cite each number as the results show. If they "
                                                        "do not answer the question, say you don't know; never "
                                                        "state a cause the results do not state."})
        msg, u = llm.chat(messages, schemas, force_answer=last)
        log(conn, run_id, step, question, u)
        total = llm.Usage(total.tokens_in + u.tokens_in, total.tokens_out + u.tokens_out)
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        steps.append({"step": step, "tokens_in": u.tokens_in, "tokens_out": u.tokens_out,
                      "tool_calls": [{"name": c["function"]["name"], "arguments": c["function"]["arguments"]}
                                     for c in calls]})
        if verbose:
            print(f"  step {step}: {u.tokens_in} in / {u.tokens_out} out"
                  + (f"  -> {', '.join(c['function']['name'] + c['function']['arguments'] for c in calls)}" if calls else "  -> answer"))
        if not calls and step == 1 and not last:
            # Small models sometimes answer "I don't have tool access" without trying: nudge once.
            messages.append({"role": "user", "content": "Call one of the tools first, then answer from what it "
                                                        "returns."})
            continue
        if not calls:
            reply = msg["content"]
            break
        for c in calls:
            if c["function"]["name"] == "make_chart":
                result, shown, ch = charts.run(conn, c["function"]["arguments"], run_id, question)
                if ch and len(made) < 2:
                    made.append(ch)
            else:
                result, shown = tools.run(conn, c["function"]["name"], c["function"]["arguments"])
            seen |= shown
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": result})

    if not (seen.claims or seen.sources or seen.chunks):
        # Nothing came back from any tool: say so in one fixed sentence, whatever the model wrote.
        reply = ("I found no data from an approved source for this question. "
                 "Either it is not collected yet, or its source is not approved.")
    reply = re.sub(r",?\s*\bcited as\b:?\s*", " ", reply or "")       # small models echo the field name
    # ... and "[avg_cite: [source:221]]": keep the citations, drop the field names and the empty brackets
    reply = re.sub(r"\b\w+_cite:\s*", "", reply)
    reply = re.sub(r"\[\s*((?:\[[a-z]+:\d+\][\s,]*)+)\]",
                   lambda m: " ".join(re.findall(r"\[[a-z]+:\d+\]", m.group(1))), reply)
    reply = re.sub(r"\s*\[[\s,]*\]", "", reply)
    # Code fixes before the checks: stats numbers get their stats-row citation; "highest/lowest" must be true.
    reply, fx = fixes.repair_stat_citations(reply, seen)
    reply, x_dropped, fx2 = fixes.check_extremes(conn, reply, question, seen)
    fx += fx2
    text, dropped, used = citations.check(conn, reply, seen, question=question)
    dropped = x_dropped + dropped

    verified, vcost, vlat, vmap, vmodel = "off", 0.0, 0.0, None, None
    if (verify.enabled() if verify_on is None else verify_on) and text and (seen.claims or seen.sources or seen.chunks):
        v = verify.judge(conn, citations.sentences(text), seen, kind="ask", ref=str(run_id), question=question)
        vcost, vlat = v["cost_usd"], v["latency_s"]
        if v["error"]:
            verified = f"not verified ({v['error']})"         # text kept, but marked
        else:
            verified = f"yes, by {v['model']}"
            vmap, vmodel = {x["sentence"]: x for x in v["verdicts"]}, v["model"]
            dropped += [f"{sent}   <- {why}" for sent, why in v["removed"]]
            text = "\n".join(v["kept"])
            kept_cites = {(k.lower(), int(i)) for k, i in citations.CITE.findall(text)}
            used = {k: {i for i in ids if (k, i) in kept_cites} for k, ids in used.items()}
            if not text:
                text = verify.IDK
        if verbose:
            print(f"  verifier: {verified}, removed {len(v['removed'])}, ${vcost:.6f}, {vlat:.1f}s")
    # Code check: an answer about an unusual day keeps the extreme the Markets agent flagged (after the verifier).
    text, fx3, add_used = fixes.add_flagged_extremes(text, question, seen, idk=verify.IDK)
    if fx3:
        fx += fx3
        used.setdefault("claim", set()).update(add_used["claim"])
    footer = citations.sources_footer(conn, used)
    text = text or "(no traceable answer: nothing the model said could be tied to a claim or source)"
    # One structure per sentence: text + clickable sources + both checks; removed sentences stay visible.
    sents = evidence.build(conn, citations.sentences(text), vmap, vmodel)
    with conn.transaction():
        conn.execute("""INSERT INTO ask_routes (run_id, question, intents, tools, method, evidence, fixes)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                     (run_id, question, rt["intents"], rt["tools"], rt["method"],
                      json.dumps({**rt["evidence"], "notes": rt["notes"]}), json.dumps(fx, default=str)))
    result = {"question": typed, "asked_as": question, "run_id": str(run_id),
              "route": {k: rt[k] for k in ("intents", "tools", "method", "notes")}, "fixes": fx,
              "answer": text,
              "answer_markdown": "\n".join(evidence.render(s) for s in sents),
              "sentences": sents, "removed": evidence.removed(dropped),
              "verified": verified, "verifier_cost_usd": vcost, "verifier_latency_s": vlat,
              "latency_s": round(time.monotonic() - t0, 2),
              "dropped": dropped, "sources": footer.splitlines() if footer else [],
              "used": {k: sorted(v) for k, v in used.items()}, "steps": steps,
              "tokens_in": total.tokens_in, "tokens_out": total.tokens_out, "cost_usd": float(total.cost) + vcost,
              "spent_today_usd": float(spent_today(conn)), "daily_budget_usd": float(llm.DAILY_BUDGET),
              "model": llm.MODEL}
    # Blocks (additive): charts first, then the checked text, then a small table per chart.
    result["chart_ids"] = [ch["id"] for ch in made]
    result["blocks"] = ([{"type": "chart", **{k: ch[k] for k in ("id", "spec", "data", "markers", "sources",
                                                                 "summary")}} for ch in made]
                        + [{"type": "text", "markdown": result["answer_markdown"], "sentences": sents,
                            "removed": result["removed"]}]
                        + [charts.table_block(ch) for ch in made])
    conn.rollback()
    return result


def ask(conn, question: str) -> int:
    try:
        r = answer(conn, question, verbose=True)
    except Refused as e:
        print(e)
        return e.code
    print("\nANSWER")
    print(r["answer_markdown"])
    if r["removed"]:
        print(f"\nREMOVED (failed a check): {len(r['removed'])} sentence(s)")
        for s in r["removed"]:
            print(f"  - [{s['removed_by']}] {s['text']}   <- {s['reason']}")
    if r["sources"]:
        print("\nSOURCES\n" + "\n".join(r["sources"]))
    print(f"\nCOST  {r['tokens_in']} tokens in / {r['tokens_out']} out  = ${r['cost_usd']:.6f}"
          f"   (today ${r['spent_today_usd']:.6f} of ${r['daily_budget_usd']} budget, model {r['model']})"
          f"\nVERIFIED {r['verified']}  (verifier ${r['verifier_cost_usd']:.6f}, {r['verifier_latency_s']:.1f}s; "
          f"whole answer {r['latency_s']:.1f}s)")
    return 0


def usage(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("""SELECT at::date, model, count(DISTINCT run_id), sum(tokens_in), sum(tokens_out), sum(cost_usd)
                       FROM llm_usage GROUP BY 1, 2 ORDER BY 1""")
        print("day         model                 questions  tokens_in  tokens_out  cost_usd")
        for d, m, q, ti, to, c in cur:
            print(f"{d}  {m:20s}  {q:9d}  {ti:9d}  {to:10d}  ${c:.6f}")
        cur.execute("SELECT coalesce(sum(cost_usd),0) FROM llm_usage")
        print(f"all time: ${cur.fetchone()[0]:.6f}")
    return 0


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("ask", "usage", "digest", "digests", "due", "eval", "traps", "graph",
                                                   "resolve", "chat", "companies", "positions", "topics",
                                                   "technology", "geopolitics", "financials", "gridmix", "news", "strategy",
                                                   "report", "newsletter"):
        print(__doc__)
        return 2
    if sys.argv[1] == "resolve":
        from . import resolver
        return resolver.main(sys.argv[2:])
    if sys.argv[1] == "graph":
        from . import graph
        return graph.main(sys.argv[2:])
    if sys.argv[1] == "topics":                   # the Topics agent: topics per document, dated events
        from . import topics
        return topics.main(sys.argv[2:])
    if sys.argv[1] == "news":                     # the News agent: stories ranked for Elia, checked briefs
        from . import news
        return news.main(sys.argv[2:])
    if sys.argv[1] == "gridmix":                  # the Grid mix agent: generation per fuel and demand ($0)
        from . import gridmix
        return gridmix.main(sys.argv[2:])
    if sys.argv[1] == "financials":               # the Financial agent: company financial facts
        from . import financials
        return financials.main(sys.argv[2:])
    if sys.argv[1] == "geopolitics":              # the Geopolitical agent: themes per document, signals
        from . import geopolitics
        return geopolitics.main(sys.argv[2:])
    if sys.argv[1] == "technology":               # the Technology agent: technologies per document, signals
        from . import technology
        return technology.main(sys.argv[2:])
    if sys.argv[1] == "newsletter":               # the Newsletter agent: sections from the user's prompts, by email
        from . import newsletter
        return newsletter.main(sys.argv[2:])
    if sys.argv[1] == "report":                   # the Reporting & Recommendation agent: editions, register ($0)
        from . import report
        return report.main(sys.argv[2:])
    if sys.argv[1] == "strategy":                 # Strategic Impact Intelligence (business impact, risks)
        from . import strategy
        return strategy.main(sys.argv[2:])
    if sys.argv[1] == "positions":                # company positions + pre-meeting briefings
        from . import positions
        return positions.main(sys.argv[2:])
    if sys.argv[1] == "companies":                # company profiles from the verified graph
        from . import companies
        return companies.main(sys.argv[2:])
    if sys.argv[1] == "chat":                     # a question as if it came from Teams / WhatsApp
        from . import chat
        return chat.main(sys.argv[2:])
    if sys.argv[1] == "due":                      # pipeline step: digests for every watch that is due
        from . import brief
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
            return brief.run_due(conn, "--force" in sys.argv)
    if sys.argv[1] == "traps":
        from .evals import traps
        model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else None
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
            return traps.run(conn, model)
    if sys.argv[1] == "eval":
        from .evals import run as ev
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
            if "--history" in sys.argv:
                return ev.history(conn)
            only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
            return ev.run(conn, only, verify_on="--no-verify" not in sys.argv)
    if sys.argv[1] in ("digest", "digests"):
        import argparse
        from . import brief
        a = argparse.ArgumentParser(prog=f"agent {sys.argv[1]}")
        a.add_argument("--as", dest="by", required=True)
        a.add_argument("--watch", type=int)
        a.add_argument("--period", choices=list(brief.PERIOD))
        args = a.parse_args(sys.argv[2:])
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
            if sys.argv[1] == "digests":
                return brief.list_digests(conn, args.by.lower())
            return brief.digest(conn, args.by.lower(), args.watch, args.period)
    # autocommit: every usage row is saved the moment it is written. (Without it, the
    # rollback a tool does after its read-only query also undid the previous usage row.)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if sys.argv[1] == "usage":
            return usage(conn)
        return ask(conn, " ".join(sys.argv[2:]))


if __name__ == "__main__":
    sys.exit(main())
