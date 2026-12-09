"""Read-only smoke test of the persona endpoints against a RUNNING API. Writes nothing (the PUT checks use invalid input
that the API must refuse before touching the database). $0.

    python scripts/persona_smoke.py [http://localhost:8000]

Uses the demo accounts mia (Market Engineer), chloe (Market Analyst) and bram (Stakeholder Manager), seeded by migration 53.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
results = []


def call(method, path, token=None, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def check(name, ok, got=None):
    ok = bool(ok)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {str(got)[:300]}"))


def login(u):
    return call("POST", "/login", body={"username": u})[1]["token"]


s, _ = call("GET", "/me/workspace")
check("no token -> 401", s == 401, s)
mia, chloe, bram = login("mia"), login("chloe"), login("bram")

s, d = call("GET", "/personas", mia)
check("GET /personas lists seven personas", s == 200 and len(d["personas"]) == 7, s)
s, d = call("GET", "/personas/market_engineer", mia)
check("GET /personas/{key} resolves metrics and unavailable ones",
      s == 200 and d["metrics"] and any(m["availability"] == "requires_authorized_integration" for m in d["unavailable"]), s)
check("unknown persona -> 404", call("GET", "/personas/ceo", mia)[0] == 404)
s, d = call("GET", "/profile/options", mia)
check("GET /profile/options has topics, technologies and companies", s == 200 and d["topics"] and d["technologies"] and d["companies"], s)

for tok, key in ((mia, "market_engineer"), (chloe, "market_analyst"), (bram, "stakeholder_manager")):
    s, d = call("GET", "/me/workspace", tok)
    check(f"{key}: workspace with widgets from the registry", s == 200 and d["persona"]["key"] == key and d["widgets"], (s, d))

s, d = call("GET", "/workspace/metrics?ids=imbalance_price,frequency_realtime", mia)
vals = {m["id"]: m for m in d.get("metrics", [])} if s == 200 else {}
check("metrics: a published metric has a value and freshness", vals.get("imbalance_price", {}).get("freshness") is not None, d)
check("metrics: an internal metric has NO value", vals.get("frequency_realtime", {}).get("value") is None
      and vals.get("frequency_realtime", {}).get("availability") == "requires_authorized_integration", d)
check("metrics: unknown id -> 404", call("GET", "/workspace/metrics?ids=nope", mia)[0] == 404)
s, d = call("GET", "/workspace/anomalies?series=imbalance_price,system_imbalance&days=60", mia)
check("anomalies: each flag carries a 'similar' list", s == 200 and all("similar" in a for a in d["anomalies"]), s)

s, d = call("GET", "/me/intel?limit=10", bram)
check("intel: ranked cards each say why", s == 200 and d["cards"] and all(c["relevance"]["why"] and c["relevance"]["reasons"] for c in d["cards"]), s)
check("intel: best first", s == 200 and all(a["relevance"]["score"] >= b["relevance"]["score"]
                                            for a, b in zip(d["cards"][:4], d["cards"][1:4])))
s, d = call("POST", "/me/briefing", mia, {"template": "shift"})
check("briefing: the shift template builds sections and Markdown", s == 200 and d["sections"] and d["markdown"].startswith("# Shift briefing"), s)
check("briefing: a template of another persona -> 404", call("POST", "/me/briefing", mia, {"template": "meeting_prep"})[0] == 404)

check("PUT /me/profile refuses an unknown persona (nothing written)",
      call("PUT", "/me/profile", mia, {"persona": "ceo", "briefing_frequency": "daily"})[0] == 404)
check("PUT /me/profile refuses an unknown country (nothing written)",
      call("PUT", "/me/profile", mia, {"persona": "market_engineer", "countries": ["XX"]})[0] == 422)
check("PUT /me/profile/widgets refuses an internal metric as data (nothing written)",
      call("PUT", "/me/profile/widgets", mia, {"widgets": [{"type": "metrics", "params": {"metrics": ["line_loadings"]}}]})[0] == 422)
s, d = call("GET", "/me", mia)
check("the persona does not change permissions (mia stays a viewer)", s == 200 and d["role"] == "viewer", d)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
