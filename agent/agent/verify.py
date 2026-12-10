"""The verifier agent: a second, stronger model judges whether each sentence is SUPPORTED by what it cites.

Why a second layer? citations.check (code) proves the number in a sentence belongs to the item it cites.
It cannot see meaning: "the LOWEST price was 696 [claim:501]" passes, because 696 really is claim 501,
but claim 501 was the 5th HIGHEST. The verifier reads the sentence next to its evidence and says
supported / partly / not_supported, with a reason.

Design (Domen, 2026-12-05):
  - model VERIFIER_MODEL (gpt-5-mini), one batched call per answer or digest, JSON out
  - the verifier sees ONLY each sentence's cited items (database row + what the tool said it meant);
    for a digest, the items the briefer was given
  - partly and not_supported are both removed and listed with the reason
  - if the verifier itself fails (error, budget): the text is kept and marked "not verified", never silently passed
  - every verdict goes to verifier_log; the cost goes to llm_usage like every other call
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from decimal import Decimal

import litellm

from . import citations

MODEL = os.environ.get("VERIFIER_MODEL", "openai/gpt-5-mini")
PRICE_IN = Decimal(os.environ.get("VERIFIER_PRICE_IN_PER_M", "0.25"))
PRICE_OUT = Decimal(os.environ.get("VERIFIER_PRICE_OUT_PER_M", "2.00"))
# If the verifier model is unavailable after retries (Google free tier: busy, or the day's quota used up),
# this model judges instead, and the result says so. Empty = no fallback: the text is marked "not verified".
FALLBACK = os.environ.get("VERIFIER_FALLBACK_MODEL", "openai/gpt-5-mini")
GEMINI_TIER = os.environ.get("GEMINI_TIER", "free")          # free = $0, but rate-limited and inputs may be
                                                              # used by Google to improve its products
# Paid Gemini prices per 1M tokens (in, out), from ai.google.dev pricing, 5 Dec 2026 (valid to 31 Dec 2026).
GEMINI_PAID = {"gemini/gemini-3.8-flash": ("0.75", "3.75"), "gemini/gemini-3.6-flash": ("0.75", "3.75"),
               "gemini/gemini-3.5-flash-lite": ("0.30", "2.50"), "gemini/gemini-2.5-flash-lite": ("0.10", "0.40")}
WAITS = (3, 10, 25)          # seconds between retries when the provider is busy or rate-limits us


class QuotaExhausted(RuntimeError):
    """The provider's quota for today is used up: retrying now cannot help."""


def _retry_after(msg: str) -> float | None:
    m = re.search(r'retry(?:Delay|[ _-]after)\W+(\d+(?:\.\d+)?)s?', msg, re.I)
    return float(m.group(1)) if m else None


def _complete(model: str, messages: list[dict]):
    """One verifier call with retry and backoff on 'busy' (503/500/timeouts) and per-minute limits (429)."""
    for attempt in range(len(WAITS) + 1):
        try:
            return litellm.completion(model=model, timeout=90, max_tokens=4000, reasoning_effort="low",
                                      response_format={"type": "json_object"}, messages=messages)
        except (litellm.RateLimitError, litellm.ServiceUnavailableError, litellm.InternalServerError,
                litellm.Timeout, litellm.APIConnectionError) as e:
            msg = str(e)
            if re.search(r"per ?day|PerDay|daily", msg, re.I):
                raise QuotaExhausted(f"{model}: today's free quota is used up (resets at midnight Pacific time)") from e
            if attempt == len(WAITS):
                raise
            wait = min(_retry_after(msg) or WAITS[attempt], 40)
            print(f"  (verifier {model} busy or rate-limited: {type(e).__name__}; retry {attempt + 1} in {wait:.0f}s)")
            time.sleep(wait)
DOC_CHARS = 1500
IDK = "I don't know: no statement could be verified against the approved sources."


def enabled() -> bool:
    return os.environ.get("VERIFY", "on").lower() not in ("off", "0", "false", "no")


PROMPT = """You are a strict fact checker for an energy-market assistant. For each numbered SENTENCE you get
the EVIDENCE it cites. Decide if the sentence is supported by that evidence ALONE (not by your own knowledge).

Verdicts:
- "supported": every fact in the sentence is stated in, or directly follows from, its evidence:
  the same value, unit, metric, date, time, ranking (highest/lowest/rank), direction (rose/fell), and who did what.
  Rounding (780.8 = 780.80), date formats (3 Dec = 2026-12-03) and paraphrase are fine. Data times are UTC;
  document times are as written in the document (adding "UTC" to a document time is adding a fact).
- "partly": the core fact is right, but the sentence ADDS something the evidence does not show:
  a cause ("because of low wind"), a duration ("the whole morning"), a superlative beyond the evidence
  ("highest ever", "a record"), a forecast, or a different actor.
- "not_supported": the sentence contradicts its evidence (wrong ranking, wrong day, wrong unit, wrong direction,
  wrong actor) or the evidence does not mention the fact at all.

Special cases:
- Statements about the assistant's own data, tools and limits are NOT market facts and are supported, with or
  without a citation and also as bullet points: "I cannot give the German price from Belgian data",
  "the German price is not in this dataset", "I have no data for that day",
  "I only have Belgian (Elia) data", "TenneT is not an approved source", "No document in the database explains
  this", "Here is what I found". Any value, event, definition or claim about the market without evidence
  (including general knowledge such as who operates which grid) is not_supported.
- Data claims are about Belgium unless their evidence says otherwise (the subject "BE imbalance" = Belgium).
- A ranking is only supported if the evidence gives that ranking (MAXIMUM, rank 1 of the highest, ...),
  or if ALL TOOL RESULTS show it (e.g. the largest of several daily maxima is the largest of that period).
- Units matter: EUR/MWh is a price, MW is a volume.
- Sentences marked (section: interpretation) explain what the evidence may mean for the reader or what to
  watch next. Hedged interpretation and advice ("could affect", "may need", "consider", "review", "watch whether")
  is supported when the facts it rests on are in the evidence. Mark it partly or not_supported only if it states
  a NEW fact as true: a value, event, cause, decision or forecast that the evidence does not contain.
- (section: interpretation: risk) is a hedged possibility: "<what could happen>; <likelihood>; <why>; <what to
  watch>". The likelihood is a judgement, not a fact. Supported when the facts in its "why" are in its evidence and
  it says "could" / "may"; not_supported if it states the event as certain or misstates the evidence.
- (section: interpretation: advice) is an action to take or monitor; supported unless it states a new fact.
- (section: interpretation: question) is an open question the reader may put to someone (a client, BSPs, the
  regulator). Asking needs no evidence: supported unless the question itself asserts a new fact as true or
  misstates the evidence it mentions.
- (section: interpretation: data gap) says what the assistant's data does not include; it is a statement about the
  assistant's own data, supported unless it states a market fact.
- (section: fact) is a fact: judge it strictly, as above.

Answer with JSON only: {"verdicts":[{"n":1,"verdict":"supported|partly|not_supported","reason":"max 20 words"}]}
One verdict per sentence, same numbers."""


def _item_evidence(conn, cited: list[tuple[str, int]], context: dict) -> dict[str, str]:
    """Readable evidence for each cited item, from the database plus what the tool said it meant."""
    out: dict[str, str] = {}
    ids = {k: [i for kk, i in cited if kk == k] for k in ("claim", "source", "doc")}
    with conn.cursor() as cur:
        if ids["claim"]:
            cur.execute("""SELECT id, subject, predicate, value_num, unit, happened_at, qualifiers->>'quality_status'
                           FROM approved_claims WHERE id = ANY(%s)""", (ids["claim"],))
            for i, subj, p, v, unit, hap, q in cur:
                out[f"claim:{i}"] = (f"{subj} (Belgium, Elia): {p} = {v:g} {unit or ''} at {hap:%Y-%m-%d %H:%M} UTC "
                                     f"(quality {q})")
        if ids["source"]:
            cur.execute("SELECT id, publisher, url, fetched_at FROM approved_sources WHERE id = ANY(%s)",
                        (ids["source"],))
            for i, pub, url, f in cur:
                out[f"source:{i}"] = f"{pub} data fetch, {url[:120]}, fetched {f:%Y-%m-%d}"
        if ids["doc"]:
            cur.execute("""SELECT c.id, s.publisher, s.title, s.published_at, c.text
                           FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id
                           WHERE c.id = ANY(%s)""", (ids["doc"],))
            for i, pub, title, published, text in cur:
                pd = f"{published:%Y-%m-%d}" if published else "unknown date"
                out[f"doc:{i}"] = (f"{pub} '{title}', published {pd}. TEXT: "
                                   + re.sub(r"\s+", " ", text)[:DOC_CHARS])
    conn.rollback()
    for key in list(out) + [k for k in context if k not in out]:
        meaning = context.get(key)
        if meaning:
            out[key] = (out.get(key, "") + " | the tool said: " + " ; ".join(meaning)).lstrip(" |")
    return out


def _cites(sentence: str) -> list[tuple[str, int]]:
    return [(k.lower(), int(i)) for k, i in citations.CITE.findall(sentence)]


def judge(conn, sentences: list[str], seen=None, *, kind: str, ref: str = "", question: str = "",
          shared_evidence: str | None = None, labels: list[str] | None = None, reader: str = "",
          model: str | None = None, allow_fallback: bool = True) -> dict:
    """Judges sentences. Returns {kept, removed: [(sentence, reason)], verdicts, cost_usd, latency_s, error}.

    shared_evidence: one evidence text for all sentences (digests: the items the briefer was given).
    labels: optional section per sentence; "interpretation" allows hedged advice (digest WHY / WATCH NEXT).
    Otherwise each sentence gets only the items it cites."""
    model = model or MODEL
    result = {"kept": list(sentences), "removed": [], "verdicts": [], "tokens_in": 0, "tokens_out": 0,
              "cost_usd": 0.0, "latency_s": 0.0, "model": model, "error": None}
    if not sentences:
        return result
    context = getattr(seen, "context", {}) or {}

    blocks = []
    if shared_evidence is not None:
        blocks.append("EVIDENCE FOR ALL SENTENCES:\n" + shared_evidence)
        for n, s in enumerate(sentences, 1):
            section = f" (section: {labels[n - 1]})" if labels else ""
            blocks.append(f"SENTENCE {n}{section}: {s}")
    else:
        all_cited = sorted({c for s in sentences for c in _cites(s)})
        ev = _item_evidence(conn, all_cited, context)
        for n, s in enumerate(sentences, 1):
            cs = _cites(s)
            lines = [f"  [{k}:{i}] {ev.get(f'{k}:{i}', '(no such item)')}" for k, i in cs]
            section = f" (section: {labels[n - 1]})" if labels else ""
            blocks.append(f"SENTENCE {n}{section}: {s}\nEVIDENCE: "
                          + ("\n" + "\n".join(lines) if lines else "none"))
        if context:
            # A period superlative ("the largest surplus of the week") cites one item but is only true
            # compared with the others: show everything the tools returned, for comparisons only.
            blocks.append("ALL TOOL RESULTS OF THIS RUN (use only to check comparisons and rankings; "
                          "facts must come from the sentence's own evidence):\n"
                          + "\n".join(f"  [{k}] {' ; '.join(v)}" for k, v in sorted(context.items())
                                      if not k.startswith("doc:")))
    user = ((f"QUESTION ASKED: {question}\n\n" if question else "")
            + (f"READER (who the briefing is for; linking facts to their role is interpretation, not a new fact): "
               f"{reader}\n\n" if reader else "")
            + "\n\n".join(blocks))

    call_id = uuid.uuid4()
    t0 = time.monotonic()
    try:
        from .__main__ import spent_today
        from . import llm
        messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": user}]

        def paid(m):
            p = _price(m) if m != MODEL or m.startswith("gemini/") else (PRICE_IN, PRICE_OUT)
            return p[0] > 0 or p[1] > 0

        if paid(model) and spent_today(conn) >= llm.DAILY_BUDGET:
            raise RuntimeError(f"daily budget of ${llm.DAILY_BUDGET} reached")
        try:
            resp = _complete(model, messages)
        except Exception as e:
            if not allow_fallback or not FALLBACK or FALLBACK == model:
                raise
            if paid(FALLBACK) and spent_today(conn) >= llm.DAILY_BUDGET:
                raise RuntimeError(f"{model} failed ({type(e).__name__}) and the fallback's budget is used up") from e
            result["fallback"] = f"{model} failed ({type(e).__name__}: {str(e)[:120]}); judged by {FALLBACK}"
            print(f"  (verifier fallback: {result['fallback']})")
            model = result["model"] = FALLBACK
            resp = _complete(model, messages)
        result["latency_s"] = round(time.monotonic() - t0, 2)
        u = resp.usage
        tin, tout = int(u.prompt_tokens or 0), int(u.completion_tokens or 0)
        pin, pout = (PRICE_IN, PRICE_OUT) if model == MODEL and not model.startswith("gemini/") else _price(model)
        cost = (tin * pin + tout * pout) / Decimal(1_000_000)
        result.update(tokens_in=tin, tokens_out=tout, cost_usd=float(cost))
        if model in GEMINI_PAID:      # what the same call would cost on the paid tier, for the comparison
            gi, go = (Decimal(x) for x in GEMINI_PAID[model])
            result["paid_equivalent_usd"] = float((tin * gi + tout * go) / Decimal(1_000_000))
        with conn.transaction():
            conn.execute("""INSERT INTO llm_usage (run_id, model, step, question, tokens_in, tokens_out, cost_usd)
                            VALUES (%s, %s, 0, %s, %s, %s, %s)""",
                         (call_id, model, f"verify {kind} {ref}"[:200], tin, tout, cost))
        data = json.loads(resp.choices[0].message.content or "{}")
        if isinstance(data, list):          # some models (Gemini) return the bare list instead of {"verdicts": [...]}
            data = {"verdicts": data}
        verdicts = {int(v["n"]): v for v in data.get("verdicts", [])}
    except Exception as e:  # the verifier failing must never silently pass or silently delete text
        result["latency_s"] = round(time.monotonic() - t0, 2)
        result["error"] = f"{type(e).__name__}: {e}"[:200]
        verdicts = {}

    kept, removed, rows = [], [], []
    for n, s in enumerate(sentences, 1):
        v = verdicts.get(n)
        verdict = (v or {}).get("verdict", "not_verified")
        reason = (v or {}).get("reason", result["error"] or "the verifier gave no verdict for this sentence")
        if verdict not in ("supported", "partly", "not_supported"):
            verdict = "not_verified"
        rows.append((call_id, kind, ref, n, s, [f"{k}:{i}" for k, i in _cites(s)], verdict, reason, model,
                     int(result["latency_s"] * 1000)))
        result["verdicts"].append({"n": n, "sentence": s, "verdict": verdict, "reason": reason})
        # Facts (answers, headlines): partly is removed too. Interpretation (digest Why / Watch next):
        # only not_supported is removed, so hedged advice that leans on a true fact stays (Domen, 2026-12-05).
        lenient = bool(labels) and labels[n - 1].startswith("interpretation")
        if verdict == "not_supported" or (verdict == "partly" and not lenient):
            removed.append((s, f"verifier: {verdict.replace('_', ' ')}: {reason}"))
        else:
            kept.append(s)
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany("""INSERT INTO verifier_log (call_id, kind, ref, n, sentence, cited, verdict, reason,
                                                         model, latency_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            rows)
    result.update(kept=kept, removed=removed)
    return result


def _price(model: str) -> tuple[Decimal, Decimal]:
    """Prices for a model other than VERIFIER_MODEL (used when comparing nano vs mini on the trap set)."""
    from . import llm
    if model == llm.MODEL:
        return llm.PRICE_IN, llm.PRICE_OUT
    if model.startswith("gemini/"):
        if GEMINI_TIER == "free":
            return Decimal(0), Decimal(0)
        return tuple(Decimal(x) for x in GEMINI_PAID.get(model, ("0", "0")))
    known = {"openai/gpt-5-nano": ("0.05", "0.40"), "openai/gpt-5-mini": ("0.25", "2.00")}
    pin, pout = known.get(model, ("0", "0"))
    return Decimal(pin), Decimal(pout)
