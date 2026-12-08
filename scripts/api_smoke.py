"""Walks through the main API flows over HTTP. Standard library only.

  python scripts/api_smoke.py            (API must be running: docker compose up -d api)
  python scripts/api_smoke.py --llm      (also calls /digests and /ask: about $0.0005)

The source it proposes is a clearly labelled test entry; it ends DISABLED (nothing is ever deleted).
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8000"


def call(method: str, path: str, token: str | None = None, body: dict | None = None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def step(label: str, status: int, data, expect: int) -> bool:
    ok = status == expect
    detail = data.get("detail") if isinstance(data, dict) and "detail" in data else ""
    print(f"{'PASS' if ok else 'FAIL'}  {status}  {label}" + (f"  -> {detail}" if detail else ""))
    return ok


def main() -> int:
    llm = "--llm" in sys.argv
    results = []
    tok = {u: call("POST", "/login", body={"username": u})[1]["token"] for u in ("ana", "bram", "chloe")}

    s, d = call("GET", "/me")
    results.append(step("no token -> 401", s, d, 401))
    s, d = call("GET", "/me", tok["bram"])
    results.append(step(f"bram /me: role {d.get('role')}, permissions {d.get('permissions')}", s, d, 200))

    src = {"name": "API smoke test source (will be disabled)", "publisher": "Test", "type": "rss",
           "start_url": "https://example.org/feed.xml", "allowed_domains": ["example.org"],
           "reason": "API smoke test"}
    s, d = call("POST", "/sources", tok["chloe"], src)
    results.append(step("chloe (viewer) proposes -> refused by the database", s, d, 403))
    existing = [x for x in call("GET", "/sources", tok["bram"])[1] if x["name"] == src["name"]]
    if existing:      # re-runs reuse the same test source: bram puts it back to 'proposed'
        sid = existing[0]["id"]
        s, d = call("POST", f"/sources/{sid}/reopen", tok["bram"], {"reason": "API smoke test re-run"})
        results.append(step(f"bram re-proposes test source {sid}", s, d, 200))
    else:
        s, d = call("POST", "/sources", tok["bram"], src)
        results.append(step(f"bram proposes -> source {d.get('id')}", s, d, 201))
        sid = d.get("id")
    s, d = call("POST", f"/sources/{sid}/approve", tok["bram"], {"reason": "my own"})
    results.append(step("bram approves -> refused (needs approver)", s, d, 403))
    s, d = call("POST", f"/sources/{sid}/approve", tok["ana"], {"reason": "API smoke test: four-eyes demo"})
    results.append(step("ana approves -> ok", s, d, 200))
    s, d = call("POST", f"/sources/{sid}/disable", tok["ana"], {"reason": "API smoke test finished"})
    results.append(step("ana disables the test source -> ok", s, d, 200))
    s, d = call("GET", f"/sources/{sid}", tok["chloe"])
    results.append(step("history: " + " | ".join(f"{h['new_status']} by {h['actor']}" for h in d.get("history", [])),
                        s, d, 200))

    s, d = call("GET", "/feed", tok["ana"])
    results.append(step(f"ana's feed: {len(d)} items, first: {d[0]['summary'][:70] if d else '-'}", s, d, 200))
    s, d = call("GET", "/feed", tok["bram"])
    results.append(step(f"bram's feed: {len(d)} items, first: {d[0]['summary'][:70] if d else '-'}", s, d, 200))
    s, d = call("POST", "/watches", tok["bram"], {"name": "TenneT", "publishers": ["TenneT"]})
    results.append(step("bram watches an unapproved source -> refused", s, d, 422))
    s, d = call("GET", "/digests/1", tok["bram"])
    results.append(step("bram reads ana's digest -> not found for him", s, d, 404))
    s, d = call("GET", "/changes?severity=major", tok["chloe"])
    results.append(step(f"major changes: {len(d)}", s, d, 200))

    # knowledge graph + resolver (reads only; the queue is left for a person to decide)
    s, d = call("GET", "/graph/entities?search=CREG", tok["chloe"])
    results.append(step(f"graph: search CREG -> {[(x['name'], x['lines']) for x in d][:2]}", s, d, 200))
    s, d = call("GET", "/graph/neighbourhood?entity=E-Control&depth=2", tok["chloe"])
    results.append(step(f"graph: around E-Control, depth 2 -> {len(d.get('nodes', []))} bubbles, "
                        f"{len(d.get('edges', []))} lines", s, d, 200))
    bsp = call("GET", "/graph/entities?search=BSP", tok["chloe"])[1]
    s, d = call("GET", f"/graph/entity/{bsp[0]['id']}" if bsp else "/graph/entity/0", tok["chloe"])
    results.append(step(f"graph: 'BSP' resolves to '{d.get('name')}', other names {d.get('aliases')}", s, d, 200))
    s, d = call("GET", "/graph/resolver/queue", tok["chloe"])
    results.append(step(f"resolver queue: {len(d)} open", s, d, 200))
    if d:
        s, d2 = call("POST", f"/graph/resolver/queue/{d[0]['id']}/accept", tok["bram"], {"reason": "smoke test"})
        results.append(step("bram (proposer) accepts a merge -> refused", s, d2, 403))

    # channels (no LLM): what is linked, a test message on the log channel, the delivery list, the chat door
    s, d = call("GET", "/me/channels", tok["ana"])
    results.append(step(f"ana's channels: {[x['channel'] for x in d.get('linked', [])]}, teams={d.get('teams_webhook')}",
                        s, d, 200))
    s, d = call("POST", "/channels/test", tok["ana"], {"channel": "log"})
    results.append(step(f"test message on the log channel: {d.get('status')}", s, d, 200))
    s, d = call("GET", "/deliveries?limit=5", tok["ana"])
    results.append(step(f"ana's deliveries: {len(d)} shown, newest {d[0]['channel'] + ' ' + d[0]['status'] if d else '-'}",
                        s, d, 200))
    s, d = call("POST", "/chat/incoming", None, {"channel": "whatsapp", "sender": "+32470000001", "text": "hi"})
    results.append(step("chat door without the shared secret -> refused", s, d, 503 if s == 503 else 401))

    # role packs
    s, d = call("GET", "/role-packs", tok["chloe"])
    results.append(step(f"role packs: {[p['key'] for p in d] if isinstance(d, list) else d}", s, d, 200))
    s, d = call("GET", "/me/pack", tok["ana"])
    results.append(step(f"ana's pack {d.get('key')}: {len(d.get('starter_questions', []))} starter questions", s, d, 200))
    s, d = call("POST", "/users/onboard", tok["bram"], {"username": "zz-test", "pack": "exec"})
    results.append(step("bram (not an admin) onboards a user -> refused", s, d, 403))

    # companies
    s, d = call("GET", "/companies", tok["chloe"])
    results.append(step(f"companies: {len(d)} tracked, e.g. {[c['name'] for c in d[:4]] if isinstance(d, list) else d}",
                        s, d, 200))
    ec = next((c for c in d if c["name"] == "E-Control"), None) if isinstance(d, list) else None
    if ec:
        s, p = call("GET", f"/companies/{ec['id']}", tok["chloe"])
        results.append(step(f"E-Control profile: {len(p.get('lines', []))} facts, {len(p.get('alerts', []))} alerts",
                            s, p, 200))
    s, p = call("GET", "/companies/999999", tok["chloe"])
    results.append(step("a bubble that is not a company -> 404", s, p, 404))
    s, d = call("POST", "/companies", tok["chloe"], {"name": "Smoke Test Energy NV"})
    results.append(step("chloe (viewer) adds a company -> refused", s, d, 403))
    s, d = call("GET", "/companies", tok["ana"])
    sm = next((c for c in d if c["name"] == "smartEn"), None) if isinstance(d, list) else None
    if sm:
        s, d = call("GET", f"/companies/{sm['id']}/sources", tok["ana"])
        results.append(step(f"smartEn sources: {[(x['kind'], x['status']) for x in d] if isinstance(d, list) else d}",
                            s, d, 200))
        s, d = call("GET", f"/companies/{sm['id']}/positions", tok["ana"])
        results.append(step(f"smartEn verified positions: {len(d) if isinstance(d, list) else d}", s, d, 200))
        s, d = call("POST", f"/companies/{sm['id']}/sources", tok["chloe"],
                    {"url": "https://smarten.eu/news/feed/", "kind": "news"})
        results.append(step("chloe (viewer) adds a company page -> refused", s, d, 403))
    s, d = call("GET", "/meeting-briefs", tok["ana"])
    results.append(step(f"ana's meeting briefs: {len(d) if isinstance(d, list) else d}", s, d, 200))
    s, d = call("GET", "/changes?rule=graph_fact&limit=1", tok["ana"])
    if isinstance(d, list) and d:
        s, c = call("GET", f"/changes/{d[0]['id']}", tok["ana"])
        results.append(step(f"change {c.get('id')} detail: {len(c.get('sources', []))} sources, "
                            f"bubbles {[e['name'] for e in c.get('entities', [])][:3]}", s, c, 200))

    # Topics agent
    s, d = call("GET", "/topics", tok["chloe"])
    results.append(step(f"topics: {[(t['key'], t['documents']) for t in d][:6] if isinstance(d, list) else d}",
                        s, d, 200))
    s, d = call("GET", "/topics/upcoming?days=30", tok["chloe"])
    results.append(step(f"upcoming (30 days): {[(e['topic_key'], e['event_date']) for e in d] if isinstance(d, list) else d}",
                        s, d, 200))
    s, d = call("GET", "/topics/flexibility/timeline", tok["chloe"])
    ok = isinstance(d, list) and all(e.get("quote") and e.get("url") and e.get("event_date") for e in d)
    results.append(step(f"flexibility timeline: {len(d) if isinstance(d, list) else d} events, each with quote+url+date",
                        s if ok else 0, d, 200))
    s, d = call("GET", "/topics/congestion/documents", tok["chloe"])
    results.append(step(f"congestion documents: {len(d) if isinstance(d, list) else d}", s, d, 200))
    s, d = call("GET", "/topics/nope/timeline", tok["chloe"])
    results.append(step("unknown topic -> 404", s, d, 404))
    s, d = call("POST", "/watches", tok["ana"], {"name": "bad topic", "topic_keys": ["nope"]})
    results.append(step("watch with an unknown topic key -> refused", s, d, 422))

    # Companies agent
    s, d = call("GET", "/companies", tok["chloe"])
    eu = next((c for c in d if c["name"] == "Eustream"), None) if isinstance(d, list) else None
    if eu:
        s, d = call("GET", f"/companies/{eu['id']}/positions?group=topic", tok["chloe"])
        results.append(step(f"Eustream positions by topic: {[(g['topic_key'], g['count'], g['latest_stance']) for g in d] if isinstance(d, list) else d}",
                            s, d, 200))
        s, d = call("GET", f"/companies/{eu['id']}/positions", tok["chloe"])
        ok = isinstance(d, list) and all(p.get("quote") and p.get("url") and p.get("topic_key") for p in d)
        results.append(step(f"Eustream flat positions (unchanged shape + topic_key): {len(d) if isinstance(d, list) else d}",
                            s if ok else 0, d, 200))
        s, d = call("GET", f"/companies/{eu['id']}/timeline", tok["chloe"])
        results.append(step(f"Eustream timeline: {[(i['date'], i['type']) for i in d] if isinstance(d, list) else d}",
                            s, d, 200))
    s, d = call("GET", "/companies/999999/timeline", tok["chloe"])
    results.append(step("timeline of an unknown company -> 404", s, d, 404))
    s, d = call("POST", "/companies", tok["ana"], {"name": "Fluxys Belgium SA"})
    results.append(step(f"add 'Fluxys Belgium SA' -> linked by the resolver to {(d.get('linked_to') or {}).get('name')}",
                        s if (d.get("linked_to") or {}).get("name") == "Fluxys Belgium" else 0, d, 201))

    # Markets agent
    s, d = call("GET", "/markets", tok["chloe"])
    results.append(step(f"markets: {[(m['key'], m['status']) for m in d][:4] if isinstance(d, list) else d} ...",
                        s if isinstance(d, list) and any(m["status"] == "waiting_for_token" for m in d) else 0, d, 200))
    s, d = call("GET", "/markets/imbalance_price/stats?from=2026-12-04&to=2026-12-04", tok["chloe"])
    day = (d.get("days") or [{}])[0] if isinstance(d, dict) else {}
    ok = day.get("p50") is not None and day.get("min") <= day.get("p05") <= day.get("p50") <= day.get("p95") <= day.get("max")
    results.append(step(f"imbalance 4 Dec: min {day.get('min')}, median {day.get('p50')}, p95 {day.get('p95')}, "
                        f"flags {[f['flag'] for f in day.get('flags', [])]}", s if ok else 0, d, 200))
    s, d = call("GET", "/markets/entsoe_be_day_ahead_price/stats", tok["chloe"])
    results.append(step(f"ENTSO-E slot: {d.get('status')}", s if d.get("status") == "waiting_for_token" else 0, d, 200))
    s, d = call("GET", "/markets/nope/stats", tok["chloe"])
    results.append(step("unknown series -> 404", s, d, 404))
    s, d = call("GET", "/changes?rule=market_anomaly&limit=3", tok["chloe"])
    results.append(step(f"market_anomaly alerts: {len(d) if isinstance(d, list) else d}", s, d, 200))
    s, d = call("GET", "/markets/wb_natural_gas_europe/stats", tok["chloe"])
    results.append(step(f"World Bank gas Europe: {d.get('status')} ({d.get('frequency')})",
                        s if d.get("frequency") == "month" else 0, d, 200))

    # Showcase: 4 categories + summary, one card format
    s, d = call("GET", "/intel/categories", tok["chloe"])
    results.append(step(f"intel tabs: {[(c['key'], c['count']) for c in d] if isinstance(d, list) else d}",
                        s if isinstance(d, list) and {"market", "regulatory", "companies", "infrastructure",
                                                      "outages", "geopolitics", "summary"} <= {c["key"] for c in d}
                        and d[-1]["key"] == "summary" else 0, d, 200))
    for cat in [c["key"] for c in d] if isinstance(d, list) else ["summary"]:   # every tab the API lists
        s, d = call("GET", f"/intel/cards?category={cat}&limit=5", tok["chloe"])
        c0 = (d.get("cards") or [{}])[0] if isinstance(d, dict) else {}
        ok = isinstance(d, dict) and all(c.get("status") in ("verified", "estimate", "unconfirmed") and c.get("ask_prompt")
                                          for c in d.get("cards", []))
        results.append(step(f"{cat} cards: {d.get('count') if isinstance(d, dict) else d}; first: {c0.get('title', '-')[:60]}",
                            s if ok else 0, d, 200))
    s, d = call("GET", "/intel/cards?mine=true", tok["ana"])
    results.append(step(f"ana's cards (mine): {d.get('count')} with filter {d.get('filter')}", s, d, 200))
    s, d = call("GET", "/intel/cards?category=nope", tok["ana"])
    results.append(step("unknown category -> 422", s, d, 422))

    # Reporting & Recommendation agent (read-only here; editions are built by the agent)
    s, d = call("GET", "/reports", tok["chloe"])
    results.append(step(f"report editions: {len(d.get('reports', [])) if isinstance(d, dict) else d}", s, d, 200))
    s, d = call("GET", "/recommendations", tok["chloe"])
    results.append(step(f"recommendations: {d.get('by_status') if isinstance(d, dict) else d}", s, d, 200))
    s, d = call("POST", "/recommendations/1/status", tok["chloe"], {"status": "dismissed"})
    results.append(step("dismiss without a reason -> 422", s, d, 422 if s != 404 else 404))

    # Outages agent
    s, d = call("GET", "/outages?zone=BE&active=true&unplanned=true", tok["chloe"])
    fs = {f["key"]: f["status"] for f in d.get("feeds", [])} if isinstance(d, dict) else {}
    results.append(step(f"outages BE active forced: {d.get('count') if isinstance(d, dict) else d}; feeds {fs}",
                        s if fs.get("entsoe_unavailability") == "waiting_for_token" else 0, d, 200))
    s, d = call("GET", "/outages?at=not-a-time&active=true", tok["chloe"])
    results.append(step("bad time -> 422", s, d, 422))

    if llm:
        s, d = call("POST", "/digests", tok["ana"], {})
        results.append(step(f"ana's digest {d.get('id')}: {d.get('cost_usd')} USD, removed {len(d.get('dropped', []))}",
                            s, d, 201))
        if s == 201:
            print("\n" + d["markdown"].split("## Sources")[0])
        s, d = call("POST", "/ask", tok["chloe"],
                    {"question": "What was the highest imbalance price on 3 December 2026, and when?"})
        results.append(step(f"chloe asks: {d.get('answer', '')[:100]}  ({d.get('cost_usd')} USD)", s, d, 200))
    s, d = call("GET", "/usage", tok["chloe"])
    results.append(step(f"usage today: {d.get('today_usd')} of {d.get('daily_budget_usd')} USD", s, d, 200))

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
