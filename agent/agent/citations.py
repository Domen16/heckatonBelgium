"""Don't trust, verify: checks the model's citations against what the tools really returned.

Citations: [claim:ID] (a data fact), [source:ID] (a whole fetch, for averages), [doc:ID] (a document chunk).
A sentence is DROPPED when:
  - it cites an id that no tool returned in this run
  - it states a number but cites nothing valid
  - it cites a claim but does not state that claim's value          (catches swapped ids)
  - it cites only a source and states a decimal no tool returned     (averages)
  - it cites only documents and states a number that is not in those chunks or their dates
  - (require_quotes) it cites a document without a "quote" that really appears in that document
The SOURCES list is built from the database by code, not by the model.
"""
from __future__ import annotations

import re
from urllib.parse import unquote_plus

CITE = re.compile(r"(claim|source|doc)\s*:\s*(\d+)", re.I)
SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
NUM = re.compile(r"-?\d[\d,.]*\d|\d")
DATES = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ][\d:.+Z-]*)?|\b\d{1,2}:\d{2}(?::\d{2})?\b")
BAD_CITE = re.compile(r"\[\s*(?:claim|source|doc)\s*:(?!\s*\d+\s*\])", re.I)  # e.g. [doc:ACER-1]
QUOTE = re.compile(r'["“”]([^"“”]{8,}?)["“”]')
NOISE = re.compile(r"\[(?:avg_|min_|max_)?cite\]|(?<=[\].])\s*cite\b", re.I)  # echoed field names


def _float(tok: str) -> float | None:
    try:
        return float(tok.replace(",", ""))
    except ValueError:
        return None


def _digits(tok: str) -> str:
    """'1.038,25' and '1,038.25' -> '103825'; '08' -> '8'. Format-agnostic number identity."""
    return re.sub(r"\D", "", tok).lstrip("0") or "0"


def sentences(answer: str) -> list[str]:
    """Split into sentences, re-attaching citation-only fragments ('... value. [claim:1]')."""
    out: list[str] = []
    for frag in (s.strip() for s in SPLIT.split(NOISE.sub("", answer))):
        if not frag:
            continue
        if out and not re.sub(r"[\[\]().,;:\-\s]", "", CITE.sub("", frag)):
            out[-1] = f"{out[-1]} {frag}"
        else:
            out.append(frag)
    return out


def _norm(t: str) -> str:
    t = t.replace("’", "'").replace("‘", "'").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]+", " ", t)).strip()


def _lookups(conn, seen):
    claim_vals, doc_nums, doc_text = {}, {}, {}
    with conn.cursor() as cur:
        if seen.claims:
            cur.execute("SELECT id, value_num FROM approved_claims WHERE id = ANY(%s)", (list(seen.claims),))
            claim_vals = {i: float(v) for i, v in cur if v is not None}
        if seen.chunks:
            cur.execute("""SELECT c.id, c.text || ' ' || coalesce(s.title, '') || ' ' ||
                                  coalesce(to_char(s.published_at, 'YYYY-MM-DD DD Month YYYY'), '')
                           FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id WHERE c.id = ANY(%s)""",
                        (list(seen.chunks),))
            for i, txt in cur:
                doc_nums[i] = {_digits(t) for t in NUM.findall(txt)}
                doc_text[i] = _norm(txt)
    conn.rollback()
    return claim_vals, doc_nums, doc_text


def join_chunks(texts) -> str:
    """A document's chunks back as one text. Chunks overlap by up to ~150 characters (collector/chunking.py: the next
    chunk starts with the tail of the one before), so a plain join repeats every seam and a quote copied across a seam
    would carry the repeat. Each chunk loses the longest start that the text so far already ends with."""
    out = ""
    for t in texts or []:
        t = t or ""
        k = next((k for k in range(min(len(out), len(t), 400), 19, -1) if out.endswith(t[:k])), 0)
        out = (out + ("" if k else "\n") + t[k:]) if out else t
    return out


def _lend_citations(sents: list[str], asked: set) -> list[str]:
    """The model sometimes puts the citation in the NEXT sentence:
         "The highest price was 780.8 EUR/MWh at 14:15."  "The value is cited from the data [claim:617]."
    Then the first sentence has a number but no citation and was dropped. Here a sentence with new numbers and
    no citation borrows the citations of the sentence right after it. This is safe: the usual checks still run,
    so a borrowed claim whose value is not in the sentence still gets it dropped."""
    out = list(sents)
    for n in range(len(out) - 1):
        nums = [t for t in NUM.findall(out[n]) if _digits(t) not in asked]
        nxt = CITE.findall(out[n + 1])
        if nums and not CITE.search(out[n]) and nxt:
            tags = " ".join(f"[{k.lower()}:{i}]" for k, i in dict.fromkeys(nxt))
            out[n] = re.sub(r"[.!?]?\s*$", f" {tags}.", out[n], count=1)
    return out


def check(conn, answer: str, seen, require_quotes: bool = False, question: str = ""):
    """Returns (kept text, dropped sentences with reasons, Seen-like dict of ids actually used).

    Numbers the user wrote in the question (e.g. '3 December 2026', '07:45') are not new facts,
    so repeating them needs no citation ("I have no data for 10 December 2026" is fine)."""
    claim_vals, doc_nums, doc_text = _lookups(conn, seen)
    asked = {_digits(t) for t in NUM.findall(question)}
    pool = {"claim": seen.claims, "source": seen.sources, "doc": seen.chunks}
    kept, dropped = [], []
    used = {"claim": set(), "source": set(), "doc": set()}

    for sent in _lend_citations(sentences(answer), asked):
        cites = [(k.lower(), int(i)) for k, i in CITE.findall(sent)]
        valid = [(k, i) for k, i in cites if i in pool[k]]
        kinds = {k for k, _ in valid}
        body = CITE.sub("", sent)
        all_nums = NUM.findall(body)
        value_nums = [f for f in map(_float, NUM.findall(DATES.sub("", body))) if f is not None]

        reason = None
        if BAD_CITE.search(sent):
            reason = "invented citation (not an id any tool returned)"
        elif len(valid) < len(cites):
            reason = "cites an id no tool returned"
        elif not valid and [t for t in all_nums if _digits(t) not in asked]:
            reason = "states a number without a citation"
        elif "claim" in kinds:
            for k, i in valid:
                if k == "claim" and value_nums and i in claim_vals \
                        and not any(abs(n - claim_vals[i]) < 0.01 for n in value_nums):
                    reason = f"claim:{i} holds {claim_vals[i]:g}, which the sentence does not state"
                    break
        elif "doc" in kinds:
            docs = [i for k, i in valid if k == "doc"]
            known = set().union(*(doc_nums.get(i, set()) for i in docs))
            missing = [t for t in all_nums if _digits(t) not in known]
            quotes = [_norm(q) for q in QUOTE.findall(body)]
            if missing:
                reason = f"{missing[0]} does not appear in the cited document"
            elif require_quotes and not quotes:
                reason = "cites a document without an exact quote from it"
            elif any(not any(q in doc_text.get(i, "") for i in docs) for q in quotes):
                reason = "the quoted words do not appear in the cited document"
        elif "source" in kinds:
            for t in NUM.findall(DATES.sub("", body)):
                f = _float(t)
                if "." in t and f is not None and not any(abs(f - v) < 0.01 for v in seen.values):
                    reason = f"{t} was not returned by any tool"
                    break

        if reason:
            dropped.append(f"{sent}   <- {reason}")
            continue
        kept.append(sent)
        for k, i in valid:
            used[k].add(i)
    return "\n".join(kept), dropped, used


def sources_footer(conn, used: dict) -> str:
    lines, source_ids = [], set(used["source"])
    with conn.cursor() as cur:
        if used["claim"]:
            cur.execute("""SELECT id, predicate, object_value, happened_at, published_at, learned_at, source_id
                           FROM approved_claims WHERE id = ANY(%s) ORDER BY id""", (list(used["claim"]),))
            for cid, pred, val, hap, pub, lea, sid in cur:
                source_ids.add(sid)
                pub_s = f"{pub:%Y-%m-%d %H:%M}Z" if pub else "?"
                lines.append(f"  claim:{cid}  {pred} = {val}  happened {hap:%Y-%m-%d %H:%M}Z  "
                             f"published {pub_s}  learned {lea:%Y-%m-%d %H:%M}Z  -> source:{sid}")
        if used["doc"]:
            cur.execute("""SELECT c.id, s.publisher, s.title, s.published_at, c.learned_at, s.url
                           FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id
                           WHERE c.id = ANY(%s) ORDER BY c.id""", (list(used["doc"]),))
            for cid, pub, title, published, learned, url in cur:
                pd = f"{published:%Y-%m-%d}" if published else "?"
                lines.append(f"  doc:{cid}  {pub}: \"{title}\"  published {pd}  learned {learned:%Y-%m-%d}  {url}")
        if source_ids:
            cur.execute("SELECT id, publisher, url, fetched_at FROM approved_sources WHERE id = ANY(%s) ORDER BY id",
                        (list(source_ids),))
            for sid, pub, url, fetched in cur:
                lines.append(f"  source:{sid}  {pub}  fetched {fetched:%Y-%m-%d %H:%M}Z  {unquote_plus(url)}")
    conn.rollback()
    return "\n".join(lines)
