"""The persona registry (common/personas.json): load and validate. No database, no model.

One file says, per persona: role, department, responsibilities, default metrics, products, data sources, intel
categories (with weights for the relevance engine), dashboard widgets, suggested questions, alert preferences and
briefing templates. The API serves it (GET /personas), onboarding stores a user's choice (user_profiles, migration
53), the workspace renders its widgets and agent/agent/relevance.py ranks events with it. Nothing else in the code
knows a persona by name.

Personalisation is NOT access control: a persona never grants or removes a permission. Permissions stay
app_users.role + user_can().

    python -m common.personas            validate the file and print a summary (exit 1 on errors)
"""
from __future__ import annotations

import json
import os
import sys
from functools import lru_cache

PATH = os.path.join(os.path.dirname(__file__), "personas.json")

AVAILABILITY = ("published", "not_connected", "requires_authorized_integration")
KINDS = ("operational", "functional")
# the intel-card categories of agent/agent/cards.py (summary excluded: it repeats the others)
CARD_CATEGORIES = ("market", "gridmix", "news", "regulatory", "companies", "financial", "infrastructure",
                   "technology", "geopolitics", "outages")
BRIEFING_SECTIONS = ("metrics", "alerts", "anomalies", "outages", "intel", "data_quality", "unavailable",
                     "consultations", "technology", "companies", "strategy")
FREQUENCIES = ("shift", "daily", "weekly", "off")
REQUIRED = ("key", "name", "short", "kind", "priority", "department", "summary", "responsibilities", "markets",
            "countries", "products", "topics", "technologies", "data_sources", "intel_categories", "default_metrics",
            "unavailable_metrics", "widgets", "suggested_questions", "alerts", "briefings", "recency_half_life_hours")


class RegistryError(ValueError):
    pass


def validate(reg: dict) -> list[str]:
    """Every problem in the registry, as plain sentences (empty list = valid)."""
    errs: list[str] = []
    metrics = reg.get("metrics") or {}
    widgets = reg.get("widgets") or {}
    opts = reg.get("options") or {}
    keys_of = {k: {o["key"] for o in opts.get(k, [])} for k in ("markets", "countries", "products", "frequencies")}
    if keys_of["frequencies"] != set(FREQUENCIES):
        errs.append(f"options.frequencies must be exactly {FREQUENCIES}")

    for mid, m in metrics.items():
        if m.get("availability") not in AVAILABILITY:
            errs.append(f"metric {mid}: availability must be one of {AVAILABILITY}")
        if m.get("availability") == "published" and not m.get("series"):
            errs.append(f"metric {mid}: a published metric needs the market-radar series key it reads")
        if m.get("availability") == "requires_authorized_integration" and m.get("series"):
            errs.append(f"metric {mid}: an internal metric must not point at a series (it has no data here)")
        if not m.get("label"):
            errs.append(f"metric {mid}: label missing")

    seen = set()
    for p in reg.get("personas") or []:
        k = p.get("key", "?")
        missing = [f for f in REQUIRED if f not in p]
        if missing:
            errs.append(f"persona {k}: missing {', '.join(missing)}")
            continue
        if k in seen:
            errs.append(f"persona {k}: duplicate key")
        seen.add(k)
        if p["kind"] not in KINDS:
            errs.append(f"persona {k}: kind must be one of {KINDS}")
        for field in ("markets", "countries", "products"):
            bad = set(p[field]) - keys_of[field]
            if bad:
                errs.append(f"persona {k}: unknown {field} {sorted(bad)}")
        bad = set(p["intel_categories"]) - set(CARD_CATEGORIES)
        if bad:
            errs.append(f"persona {k}: unknown intel categories {sorted(bad)}")
        if any(not isinstance(w, (int, float)) or not 0 <= w <= 1 for w in p["intel_categories"].values()):
            errs.append(f"persona {k}: intel category weights must be numbers from 0 to 1")
        for mid in p["default_metrics"]:
            if mid not in metrics:
                errs.append(f"persona {k}: default metric {mid} is not in the metric catalogue")
            elif metrics[mid]["availability"] != "published":
                errs.append(f"persona {k}: default metric {mid} is not published (list it under unavailable_metrics)")
        for mid in p["unavailable_metrics"]:
            if mid not in metrics:
                errs.append(f"persona {k}: unavailable metric {mid} is not in the metric catalogue")
            elif metrics[mid]["availability"] == "published":
                errs.append(f"persona {k}: {mid} is published, so it is not 'unavailable'")
        ask = p.get("ask")                  # optional: how Ask shapes Outlook-mode answers (agent/agent/briefs.py)
        if ask is not None and (ask.get("brief") not in ("outlook", "impact", "meeting") or not ask.get("role")):
            errs.append(f"persona {k}: ask needs brief (outlook | impact | meeting) and role")
        if not p["widgets"]:
            errs.append(f"persona {k}: needs at least one widget")
        for i, w in enumerate(p["widgets"]):
            if w.get("type") not in widgets:
                errs.append(f"persona {k}: widget {i} has unknown type {w.get('type')!r}")
                continue
            for mid in (w.get("params") or {}).get("metrics", []):
                if metrics.get(mid, {}).get("availability") != "published":
                    errs.append(f"persona {k}: widget {i} shows {mid}, which is not a published metric")
        if not p["suggested_questions"]:
            errs.append(f"persona {k}: needs suggested questions")
        a = p["alerts"]
        if a.get("min_severity") not in ("info", "notable", "major") or a.get("timing") not in ("instant", "daily", "weekly"):
            errs.append(f"persona {k}: alerts need min_severity info|notable|major and timing instant|daily|weekly")
        if not p["briefings"]:
            errs.append(f"persona {k}: needs at least one briefing template")
        for b in p["briefings"]:
            bad = set(b.get("sections", [])) - set(BRIEFING_SECTIONS)
            if bad or not b.get("key") or not b.get("title") or not isinstance(b.get("hours"), int) or b["hours"] <= 0:
                errs.append(f"persona {k}: briefing {b.get('key')!r} needs key, title, hours > 0 and known sections")
        if not isinstance(p["recency_half_life_hours"], (int, float)) or p["recency_half_life_hours"] <= 0:
            errs.append(f"persona {k}: recency_half_life_hours must be > 0")
    if not seen:
        errs.append("no personas")
    return errs


@lru_cache(maxsize=1)
def registry() -> dict:
    """The validated registry (cached for the life of the process). Raises RegistryError when invalid."""
    with open(PATH, encoding="utf-8") as f:
        reg = json.load(f)
    errs = validate(reg)
    if errs:
        raise RegistryError("personas.json is invalid: " + "; ".join(errs))
    reg["personas"].sort(key=lambda p: p["priority"])
    return reg


def persona(key: str | None) -> dict | None:
    return next((p for p in registry()["personas"] if p["key"] == key), None) if key else None


def metric(mid: str) -> dict | None:
    m = registry()["metrics"].get(mid)
    return {"id": mid, **m} if m else None


def option_keys(kind: str) -> set[str]:
    return {o["key"] for o in registry()["options"][kind]}


def main() -> int:
    with open(PATH, encoding="utf-8") as f:
        reg = json.load(f)
    errs = validate(reg)
    for e in errs:
        print("ERROR ", e)
    for p in sorted(reg.get("personas", []), key=lambda p: p.get("priority", 99)):
        print(f"{p.get('priority')}. {p.get('name')} ({p.get('kind')}): {len(p.get('widgets', []))} widgets, "
              f"{len(p.get('default_metrics', []))} metrics, {len(p.get('unavailable_metrics', []))} unavailable")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
