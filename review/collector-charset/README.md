# Collector: decode pages by their own charset (for team review)

**Status:** proposed, not applied. It changes shared fetch code (`collector/collector/web.py`), which every source uses, so it is kept out of the working tree until someone reviews it.

## Problem

`www.ores.be` serves UTF-8 pages with `Content-Type: text/html` and no `charset`. In that case `requests` falls back to ISO-8859-1 (the old RFC 2616 rule), and every collector reads `response.text`. The stored text becomes:

    AssemblÃ©e gÃ©nÃ©rale dâ€™ORES   (should be: Assemblée générale d’ORES)

The page itself declares `<meta charset="utf-8">`. Checked live on 2026-12-10: header `text/html`, requests encoding `ISO-8859-1`, apparent encoding `utf-8`, meta charset `utf-8`.

## Fix (one function, called once at the end of `web.get`)

`fix_encoding(r)` changes only text responses (`text/*`) whose header names no charset:

1. A charset in the HTTP header stays authoritative (untouched).
2. Otherwise the page's own `<meta charset>` or `http-equiv` charset (first 4 KB) is used, if Python knows the codec.
3. Otherwise the bytes are detected (`apparent_encoding`).

Non-text replies (JSON, RSS/XML, PDF) keep `requests`' own handling. `post_json` is unchanged (JSON APIs).

## Apply and test

    git apply review/collector-charset/0001-collector-decode-by-page-charset.patch
    docker compose run --rm --no-deps -T --entrypoint python collector -m collector.selftest_charset

## Results (2026-12-10, on a patched copy; the working tree was not changed)

| Check | Result |
|---|---|
| `selftest_charset`, patched | **10/10 passed** |
| `selftest_charset`, unpatched `web.py` | 6/10: the 4 charset cases fail, which shows the test catches the bug |
| Other collector selftests, patched vs unpatched | identical: companies 10/10, datasets 14/14, gridintel_agents 19/19, capacity OK, outages PASS; detect, health (5/10), markets, revision and ted fail the same way **without** the patch (they expect sources from the shared team database, or hit Elia's robots.txt) |
| ORES news (`company import --only ORES --dry-run`), patched | **passes**: "Assemblée générale d’ORES…", 4,210 chars; "Panne de gaz à Mons…", 2,687 chars |
| ORES news, unpatched | rejected by the importer's garbled-text check (300 garbled characters) |

After merging, run `collector company import /app/common/market_party_sources.json --as <you>`. The ORES news entry is then proposed like the others. It still needs approval by someone else.

## Related finding, not fixed here: what the collector does when robots.txt itself fails

`web._robots_ok` runs `rp.parse(r.text.splitlines() if r.ok else [])`, so **any** non-2xx answer for robots.txt
(401, 403, 404 and also 5xx) means "allow everything".

What the standard says (RFC 9309, section 2.3.1). *Corrected: an earlier note here said that the standard
treats 401/403 as "disallow"; that was wrong.*

| robots.txt answer | RFC 9309 | collector today | recommended platform policy |
|---|---|---|---|
| 2xx | obey the rules | obey | obey |
| 4xx "unavailable", **including 401 and 403** | crawler **MAY** access everything | allow | **401/403: disallow everything** (stricter than the RFC); 404/410: allow |
| 5xx / network "unreachable" | **assume complete disallow** | **allow** (does not follow the RFC) | disallow; retry later |

So the collector follows the RFC on 401/403. It breaks the RFC on 5xx: a robots.txt that is temporarily down
lets everything through.

The stricter 401/403 rule is a policy choice, not a standards requirement. A site that refuses its own robots.txt
is signalling it does not want automated readers. Python's own `RobotFileParser.read()` already behaves this way.
The rule also matches this project's "the site's wishes" step in `web.get`.

Seen live: `www.flexcity.veolia.com/robots.txt` returns 403, and onboarding printed "robots.txt: allowed".
That is correct under the RFC. No harm was done: the pages return 403 too, so nothing was fetched.

Suggested change, for team review only, because it can stop sources that run today:

```python
r = _sess().get(host + "/robots.txt", timeout=20)
if r.status_code in (401, 403) or r.status_code >= 500:
    rp.disallow_all = True          # 401/403: platform policy; 5xx: RFC 9309 2.3.1.4
else:
    rp.parse(r.text.splitlines() if r.ok else [])
```

A 5xx result should not be cached for the whole process. Otherwise a short outage blocks the host until the next run.
