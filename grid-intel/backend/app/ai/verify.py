"""Verifier: checks the writer's sentences against the facts and news they cite. Plain code.

A sentence is kept only if
- it cites at least one source, and every cited id exists;
- every number in it appears in one of the facts or news items it cites (after normalising
  thousands separators and sign glyphs; small rounding is tolerated).
Interpretations must also cite what they rest on. Everything dropped is reported.
"""
from __future__ import annotations

import re

from .analysts import numbers_in

CITE = re.compile(r"\[(F\d+|N\d+)\]")


def _close(a: str, pool: set[str]) -> bool:
    if a in pool:
        return True
    if ":" in a:
        return False
    try:
        x = float(a)
    except ValueError:
        return False
    for b in pool:
        if ":" in b:
            continue
        try:
            y = float(b)
        except ValueError:
            continue
        # Signs are compared loosely: "short by 1,440 MW" is how a sentence states a value of −1,440 MW.
        x, y = abs(x), abs(y)
        if x == y or (y >= 10 and abs(x - y) <= max(1.0, y * 0.005)) or abs(x - y) < 0.051:
            return True
    return False


def check_sentence(s: dict, facts: dict[str, dict], news: dict[str, dict]) -> list[str]:
    problems = []
    cites = [c for c in s.get("cites", []) if isinstance(c, str)]
    cites += [c for c in CITE.findall(s.get("text", "")) if c not in cites]
    if not cites:
        problems.append("no source cited")
    unknown = [c for c in cites if c not in facts and c not in news]
    if unknown:
        problems.append("cites unknown " + ", ".join(unknown))
    pool: set[str] = set()
    for c in cites:
        if c in facts:
            pool.update(facts[c]["numbers"])
        elif c in news:
            n = news[c]
            pool.update(numbers_in(f"{n.get('title', '')} {n.get('summary') or ''} {n.get('date', '')}"))
    text = CITE.sub("", s.get("text", ""))
    missing = [x for x in numbers_in(text) if not _close(x, pool)]
    if missing:
        problems.append("numbers not in cited sources: " + ", ".join(missing))
    return problems


def check(narrative: dict, facts: list[dict], news: list[dict]) -> tuple[dict, dict]:
    """Returns (narrative with unsupported sentences removed, check report)."""
    fmap = {f["id"]: f for f in facts}
    nmap = {n["ref"]: {**n, "date": str(n.get("published_at") or "")[:10]} for n in news}
    report = {"sentences": 0, "kept": 0, "dropped": [], "citations": 0, "cited_ids": []}
    cleaned = dict(narrative)
    cited: set[str] = set()
    for section in ("summary", "drivers"):
        kept = []
        for s in narrative.get(section) or []:
            report["sentences"] += 1
            problems = check_sentence(s, fmap, nmap)
            if problems:
                report["dropped"].append({"section": section, "text": s.get("text"), "problems": problems})
                continue
            ids = sorted(set(s.get("cites", [])) | set(CITE.findall(s.get("text", ""))))
            cited.update(ids)
            report["citations"] += len(ids)
            kept.append({**s, "cites": ids})
        cleaned[section] = kept
        report["kept"] += len(kept)
    headline_problems = [p for p in check_sentence({"text": narrative.get("headline", ""), "cites": list(fmap)[:1] + list(fmap)}, fmap, nmap)
                         if p.startswith("numbers")]
    if headline_problems:
        report["dropped"].append({"section": "headline", "text": narrative.get("headline"), "problems": headline_problems})
        cleaned["headline"] = None
    report["cited_ids"] = sorted(cited)
    report["ok"] = not report["dropped"]
    return cleaned, report
