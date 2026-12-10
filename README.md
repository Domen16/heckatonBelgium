# market-radar

Elia AI hackathon, Challenge 1 (Market Intelligence). Built in blocks, one layer at a time.

## Status (2026-12-05)

| Part | State |
|---|---|
| Memory: Postgres + pgvector, append-only claims with 3 dates | done |
| Collectors: Elia ods134 (custom), CREG (`page_listing`), ACER (`rss`) | done; all run only through the registry |
| Source registry: approval workflow, audit log, domain fence, run log | done (command line only) |
| Q&A agent: OpenAI via LiteLLM, SQL tools, document search, code-checked citations, cost guards | done (command line only) |
| Onboarding agent v1: checks a new URL (RSS or JSON API) and drafts a *proposed* source, never approves | done (command line only); EC Energy news drafted as source 12 |
| Change detector + personal watches + feed (no LLM, $0) | done (command line only); email/Teams stubbed to `delivery_log` |
| Briefer: one-page digest per watch (gpt-5-nano writes, code picks evidence and verifies) | done (command line only); about $0.00015 per digest |
| REST API (FastAPI) for the frontend team: auth, registry, onboarding, changes, watches, feed, digests, Q&A, usage | done; http://localhost:8000/docs |
| Eval set: 18 questions scored by code, error rate per run (`agent eval`) | done; 3 runs on 5 Dec: 53/54 (one safe "no data" miss, no wrong facts) |
| Knowledge graph (backend): entities + verified relations from CREG/ACER documents and alerts, API for a viewer | done, no viewer page yet; 100 bubbles, 170 verified lines, $0.048 to build; 6/6 graph questions |
| Resolver agent: alias matching (normalised, acronym, bracket, FR/NL names), merge log with undo, review queue for approvers, value flagging | done; 1 certain merge, 6 values flagged, 4 pairs waiting for review |
| Daily pipeline + wiring: collect → graph → resolve → detect (incl. graph-fact alerts) → digests; aliases in watches and search; `graph_lookup` tool for Q&A | done; `scripts\run_daily.ps1`; example run $0.004; eval 25/27 (graph 6/6, graph Q&A 3/3) |
| Delivery channels: one messenger for feed, log, email (stub), Teams (real, Workflow webhook + Adaptive Card), WhatsApp (simulated); two-way chat with identity check | done on branch `claude/notify-channels`; Teams tested against a local mock (`scripts/mock_teams.py`); needs a real Workflow URL in `.env` |
| Verifier agent: gpt-5-mini checks that each sentence's MEANING follows from what it cites (`verify.py`, `agent traps`) | done; on in ask, digests and API. Trap set, 5 runs: 55/56 wrong sentences caught (code alone: 0), 2/58 false alarms. Adds about $0.0005 and 2.7 s per answer, and $0.0017 and 8 s per digest |
| Web app (Next.js, `web/`, Compose service `web`): Feed, Ask, Digests, Watches, Sources (approvals + onboarding), Knowledge graph viewer; demo login ready for Entra ID; phone + light/dark | all 6 screens done (2026-12-05); http://localhost:3000. See `web/README.md` |
| Four data agents (Sources, Topics, Companies, Markets), one memory, same checks | Sources done (daily self-check, $0); Topics done (topics per document, verified dated events, deadline alerts); Companies done (positions with topic + quote, stance-change alerts, company timeline); Markets done (series registry, daily stats + percentiles, anomaly / regime flags with same-day context, $0) |
| Ask routing: code picks 2-3 tools per question; code checks highest/lowest claims and stats citations | done; eval 32-36/40 over 5 runs (was 30/40); traps 12/12 caught |
| Showcase: 4 categories + a summary, one card format (`GET /intel/cards`, `GET /intel/categories`) | done (2026-12-06); Market, Regulation, Companies, Infrastructure, Summary; cards are built by code from checked data, $0 |
| New sources, PROPOSED (wait for Domen): World Bank Pink Sheet (id 40, monthly gas / LNG / coal / oil prices), TED procurement (id 42, Elia group + grid equipment in BE/DE) | built and dry-run tested; nothing is collected until approved |
| "What this may mean for Elia" line | done; one gpt-5-nano call per digest (and `POST /intel/estimate`), always labelled estimate, cites its cards, code-checked; about $0.0001 |
| Outages agent (REMIT unavailability): `outage_events` (every message version), `GET /outages`, Outages tab, alerts, Ask tool, market context, company timeline | built (2026-12-06), $0; Elia source 46 PROPOSED (waits for Domen); ENTSO-E slot waits for the token; Nord Pool UMM and EEX not used (terms) |
| Technology agent: storage, hydrogen, offshore wind / HVDC, solar, electrification, grid tech, nuclear; verified signals (milestone, capacity, cost, policy, innovation), Technology tab, `tech_signal` alerts, Ask tool, `GET /technology*` | built (2026-12-07); first run: 95 documents, 69 verified signals, about $0.0005 per document; self-test 47/47 |
| Financial agent: company results, guidance, capex and investment programmes, RAB, net debt, dividends, capital increases, bonds, ratings, deals; Financial tab, `financial_fact` alerts, Ask tool `company_financials`, `GET /financials`; collector reads a release's PDF (`follow_pdf`) | built (2026-12-07); waits for the Elia Group investor newsroom (source 72, proposed). Dry run on 2 real Elia releases: 5 facts verified, 0 wrong facts passed; self-test 31/31 |
| Grid mix agent: Belgium's generation per fuel and demand from ENTSO-E; per day energy and share per fuel, renewable / low-carbon / fossil shares, load peak, day-ahead forecast error, residual load; `grid_mix` alerts, Generation & demand cards, Ask tool `generation_mix`, `GET /grid-mix` | built (2026-12-07); waits for source 76 (proposed). Dry run: 458 values per day; self-test 36/36 on 3 real days, every number checked against an independent computation; $0 |
| News agent: the week's articles grouped into stories (local embeddings), ranked for Elia by readable rules, one checked headline + sentence per top-10 story; Top news cards, `news_story` alerts, Ask tool `news_stories`, `GET /news` | built (2026-12-07); first run: 78 articles → 75 stories, 8 of the top 10 with a verified brief; about $0.0007 per story; self-test 31/31 |
| Open decisions | approve source 12 (EC Energy news), and whether to add `ec.europa.eu` / `climate.ec.europa.eu` to its domains; approve sources 40 (World Bank), 42 (TED), 46 (Elia outages), 30 (regelleistung.net) and 32 (smartEn) |
| Not built yet | admin API, secrets vault, `api_json`/`sitemap` collectors (onboarding can draft `api_json` configs, but nothing runs them yet), onboarding of plain web pages (v2) |

Authentication decision (Domen, 2026-12-05):
- Production: the company's Active Directory / SSO (Microsoft Entra ID). Users and roles (viewer, proposer, approver, admin) come from AD groups.
- Demo: one admin token in `.env`. Role checks sit in one place in the code, so Entra ID can replace the token later without touching the endpoints.

### Collecting and checking, fast (2026-12-10)

Collection is split into four groups (`source_registry.collect_group`, migration 55): **market**, **regulation**, **companies**, **news**.

```powershell
docker compose run --rm collector collect due              # what the daily pipeline runs: sources whose schedule is due
docker compose run --rm collector collect news --force     # one group now, due or not (also: market, regulation, companies)
docker compose run --rm collector collect 7 57             # these sources
docker compose run --rm collector collect due --force --full   # everything, re-reading stored pages (weekly safety net)
powershell -ExecutionPolicy Bypass -File scripts\validate.ps1  # all checks, $0: source configs, source health, agent code checks
powershell -ExecutionPolicy Bypass -File scripts\validate.ps1 -Paid   # + the verifier trap set (~$0.02)
```

- Up to 6 websites are collected at once. Each site still gets one request at a time, spaced as before, and each source's log lines stay together.
- Pages a source already stored are not downloaded again. A news feed went from 30-45 s to 1 s.
- Manual sources run only when asked for, and weekly ones once a week.
- `collector validate` (`collector/validate.py`) checks that a source's config has what its collector needs. It runs at approval (the API and `registry approve` refuse an invalid config), before each collect, and in the Sources agent's health check.
- The agents' shared code checks (numbers, units, dates, quotes) live in `agent/agent/checks.py`; `agent.selftest_all` runs every agent's self-test.
- The verifier (`agent/agent/verify.py`) is the paid step after those checks.

Windows blocks running .ps1 files by default, so the script commands below use `-ExecutionPolicy Bypass`, which applies to that one command only.

## Block 1: memory (Postgres + pgvector)

```powershell
Copy-Item .env.example .env      # then set a password
docker compose up -d --wait
powershell -ExecutionPolicy Bypass -File scripts\smoke_test.ps1
```

- `docker-compose.yml` starts one Postgres 17 container with pgvector, on host port 5433.
- `db/init/01_schema.sql` runs once, when the data volume is first created. It sets up:
  - `sources`: each fetched document, deduplicated by `content_hash`.
  - `claims`: one fact per row with three dates (`happened_at`, `published_at`, `learned_at`). Rows can only be added: a trigger blocks UPDATE, DELETE and TRUNCATE, so a correction goes in as a new row.
  - `chunks`: text slices with a `vector(1024)` embedding and an HNSW index for cosine search.
  - `claims_as_of(ts)`: the latest value of each (subject, predicate), using only what had happened and what we had learned by `ts`.
- New migrations (`02_*.sql` onwards) can be applied to a running database with `powershell -ExecutionPolicy Bypass -File scripts\migrate.ps1`.
- To start over completely, rebuild from scratch: `docker compose down -v` (this deletes the data), then `up` again.

## Block 2: Elia Open Data collector

```powershell
docker compose build collector                   # once, or after editing requirements.txt
docker compose run --rm collector collect 5           # through the registry (see "Source registry")
powershell -ExecutionPolicy Bypass -File scripts\show_elia.ps1   # what landed
```

- Dataset `ods134` (imbalance prices per quarter-hour) from `opendata.elia.be`, no API key needed.
- Each fetch covers one UTC day of one dataset and becomes one `sources` row (the raw JSON plus its sha256). Each quarter-hour becomes 4 claims: imbalance price, system imbalance, and the marginal up and down prices. Elia's quality status goes in `claims.qualifiers`.
- `published_at` is the dataset's `data_processed` time, and `learned_at` is when the collector ran.
- Re-running is safe:
  - If the data is the same (same hash), nothing is written.
  - If Elia revised it, a new claim is written only where the value or the quality status changed.
  - `python -m collector.selftest_revision` checks the revision path and rolls back afterwards.
- Code: `collector/collector/elia.py` fetches from the API and maps records to claims, `store.py` writes to the database, and `__main__.py` is the command line.

## Block 3: Q&A agent (OpenAI through LiteLLM)

One-time setup: add `OPENAI_API_KEY=sk-...` as a new line in `.env`, then:

```powershell
docker compose build agent
docker compose run --rm agent ask "What was the highest imbalance price on Dec 3 and when?"
docker compose run --rm agent usage      # spend per day
```

- Model: `LLM_MODEL=openai/gpt-5-nano` in `.env`, at $0.05 in and $0.40 out per 1M tokens (checked 2026-12-05). To switch provider, change that line and the two price lines.
- Loop: the question goes to the model, the model picks a tool, the tool runs a fixed SQL query and returns rows, and the model answers. Tools: `latest_values`, `daily_stats`, `top_values`, `get_sources`.
- Citations are checked by code:
  - The model cites `[claim:ID]` or `[source:ID]`.
  - A sentence is dropped if it cites an id no tool returned, if it states a number without a citation, or if a cited claim's value isn't in the sentence. A sentence that cites only a source (for averages) is dropped if it states a decimal number that no tool returned.
  - The SOURCES list is built from the database, not by the model.
- Cost guards: at most `LLM_MAX_TOKENS` output tokens per call, at most `LLM_MAX_STEPS` calls per question, at most 20 rows per tool result, and a daily budget of `LLM_DAILY_BUDGET_USD`. Every call is logged in the `llm_usage` table.
- Offline test, no model call and $0: `docker compose run --rm --entrypoint python agent -m agent.selftest_offline`

## Block 4: documents (CREG and ACER) with free local search

```powershell
docker compose build collector agent                     # after requirements changed
docker compose run --rm collector collect all           # every approved source; others are refused
docker compose run --rm agent ask "What has CREG published recently about balancing?"
```

- Sources:
  - CREG English publications listing: title, summary, approval date, PDF link.
  - ACER news RSS: full article text.
  - Elia's website returns 403 to bots, so it's skipped. entsoe.eu dropped connections.
- Polite fetching (`collector/collector/web.py`): robots.txt is checked for every URL, there are at least 1.5 s between requests, and a generic User-Agent is used.
- Each document becomes one `sources` row with `title`, `published_at`, `kind` and a text hash. An unchanged hash is skipped without re-embedding. The first time a URL is seen, a `published_document` claim is also added.
- Chunking: about 1,000 characters on sentence boundaries, with 150 characters of overlap (`chunking.py`).
- Embeddings: `intfloat/multilingual-e5-large`, run locally on the CPU via fastembed. It has 1,024 dimensions, a 2.2 GB one-time download (kept in the `models` volume) and costs $0. The shared code is in `common/embeddings.py`.
- Search (`search_documents` tool): vector (HNSW) and full-text (GIN) rankings merged with Reciprocal Rank Fusion. It returns at most 5 chunks of 700 characters each.
- Citations: `[doc:ID]`. Any number in a sentence citing a document must appear in that chunk or its dates. The check is format-agnostic, so `1.038,25` matches `1,038.25`.
- Limitation: the checker verifies ids and numbers, not meaning. A paraphrase can still overstate what a document says.

## Source registry: only approved sources are collected

```powershell
Get-Content -Raw -Encoding UTF8 scripts\seed_registry.sql | docker compose exec -T db psql -U radar -d market_radar -q   # once: CREG, ACER, Elia as proposed
docker compose run --rm collector registry list
docker compose run --rm collector registry show 6
docker compose run --rm collector registry approve 6 --by "Your Name" --reason "why it is okay"
docker compose run --rm collector collect 6           # or: collect all
```

- `db/init/05_source_registry.sql` creates three tables:
  - `source_registry`: one row per source, with type, start URL, status, JSON config, allowed domains, schedule, legal notes, owner and limits.
  - `source_approval_log`: append-only. Records who changed what, when and why, with a snapshot of what was approved.
  - `collector_runs`: one row per run (ok, error or refused).
- The rules live in database triggers, so they hold for every program and every person:
  - Every change needs `app.actor` (who). This is a typed name; there are no logins yet.
  - New sources always start as `proposed`. Sources are never deleted.
  - Allowed status moves: proposed → approved or rejected, approved → disabled or proposed, disabled → approved or proposed, rejected → proposed.
  - If an approved source's type, URL, config, domains, schedule or limits change, it drops back to `proposed`.
- `collect` is the only way data comes in. It refuses anything that isn't approved. `web.get` refuses every host outside the source's `allowed_domains`, including after redirects, and respects robots.txt unless the approved config has a `robots_exempt_reason`.
- Generic collector types (`docs.py`): `rss` and `page_listing`, configured by the row's JSON. `custom` adapters cover what doesn't fit; Elia ods134 is one. `api_json` and `sitemap` aren't built yet.
## Platform: roles, approvals, approved-only agent

- `06_users_roles.sql`:
  - Roles: `viewer`, `proposer`, `approver`, `admin`. `role_permissions` is the single map of who may do what, and `user_can(user, permission)` is the one question every rule asks.
  - Demo users: `ana` (approver, aFRR product owner), `bram` (proposer, BSP account manager), `chloe` (viewer, market analyst), `admin`, and `claude-setup` (the setup script, proposer only).
  - Demo identity isn't verified (`--as ana`). In production, AD/Entra groups map to roles through `roles.auth_group`.
- `07_role_checks.sql`: the registry trigger checks roles.
  - Proposing or editing needs `propose`.
  - Approving, rejecting or disabling needs `approve`.
  - Four-eyes: whoever last put a source into `proposed` can't approve it.
- `08_agent_access.sql`:
  - The views `approved_sources`, `approved_claims` and `approved_chunks` show only data whose registry entry is approved right now.
  - The agent logs in as `market_agent`, which may read only those views and write `llm_usage`. Run `scripts\set_agent_password.ps1` once, after the migration, to create its password in `.env`.

```powershell
docker compose run --rm collector registry approve 7 --as ana --reason "official RSS feed"
docker compose run --rm collector registry approve 7 --as bram --reason "x"     # refused: proposer
```

### Approval policy (Domen, 2026-12-05)

- The source families named in the Elia Hackathon 2026 Challenge 1 brief are pre-approved by Domen:
  - Elia Open Data
  - ENTSO-E Transparency Platform
  - public auction results (e.g. regelleistung.net)
  - CREG, ACER, ENTSO-E, Elia and other TSOs
  - European Commission / EUR-Lex
  - market news and press releases
  Brief rules still apply: public data only, no paywalls, no personal profiles.
- Each concrete source still gets its own registry row and is approved in the registry. Elia (5), CREG (6) and ACER (7) were approved as `domen` on 5 Dec. Anything outside the brief follows the normal path: proposed, then approved by an approver (four-eyes).
- robots.txt is respected for every source, except where an approved config holds a `robots_exempt_reason`. Elia Open Data (`/api/` is disallowed for generic bots) has one: "official documented public API under the Elia Open Data Licence; source named by Elia in the hackathon brief".
- Documents are versioned by URL. When their text changes, a new version is stored and the old one kept, and search uses only the current version (`09_current_document_versions.sql`).

## Onboarding agent v1: a new source, checked before anyone approves it

`10_onboarding.sql` adds `source_registry.onboarding_report` (advice for the approver; not part of what gets approved).

`python -m collector onboard <url> --as <user> --publisher NAME [--dry-run] [--source ID] [--robots-exempt-reason "..."]`

v1 is plain code with no LLM. In order, it:
1. checks that the user has the `onboard` permission (viewers are refused)
2. fences itself to the URL's own domain
3. reads robots.txt and stops if the URL is disallowed, unless a person gives an exemption reason (which is written into the draft config)
4. lists terms / licence links (home page, or the first article if the home page is only a language picker) for the human to read
5. detects the type: `rss`, `api_json`, `atom`, `sitemap` or `html`
6. drafts a config:
   - RSS: kind, encoded links, which content selector gives the article text
   - JSON: where the records are, the time field, dimension fields, numeric value fields and paging
7. previews what the collector would store, by running the real collector code on 2 items, and lists warnings (links leaving the domain, odd dates, unknown units)
8. writes ONLY a `proposed` registry row, or prints it with `--dry-run`. An approver must still approve it (four-eyes).

```powershell
docker compose run --rm collector onboard https://energy.ec.europa.eu/node/2/rss_en --publisher "European Commission" --as bram
docker compose run --rm collector registry show 12
docker compose run --rm collector registry approve 12 --as ana --reason "EC energy news, named in the brief"
```

Fix found on the way: the RSS collector counted skipped (off-domain) items towards `max_items`. It now counts only stored items.

## Change detector + personal watches (the "agent setter")

Find once, filter per person. Migration: `11_watches.sql`. Code: `collector/detect.py`, `collector/watch.py`.

```
approved_* views --(detect: shared rules, once for everyone)--> changes --(each person's watches)--> notifications (feed)
```

- `change_rules`: 8 rules, with thresholds as JSON that admins can tune:
  - `price_spike`: above the 7-day 99th percentile, or above 500 for major. Flags less than `merge_gap_minutes: 60` apart form one event.
  - `negative_price`: below 0, or -500 or lower for major.
  - `daily_move`: more than 30% against the previous day.
  - `imbalance_extreme`: beyond +/-300 MW.
  - `new_document`: from the last 30 days. A watch word in the title (`match_in: "title"`) makes it notable.
  - `document_version`: says "only PDF links changed" when that's all that changed.
  - `revision`: Elia changed an already-published value. Major.
  - `validation`: a quality status changed.
- `changes`: append-only, including TRUNCATE. `dedup_key` makes `detect` idempotent. Each change cites claim ids and source ids.
- `watches`: owner, topics, publishers (approved only), regions, products, rules, personal overrides (`price_above`, `price_below`, `imbalance_above`), min severity, channel (feed/email/teams) and timing. `watch_templates` holds `afrr-po`, `bsp-am` and `analyst`.
- `notifications`: one row per (watch, change). `delivery_log` records what email/Teams WOULD send (stub).
- Thresholds aren't applied retroactively: a changed rule only judges new changes.

```powershell
docker compose run --rm collector detect                     # finds changes + delivers to watches
docker compose run --rm collector watch templates
docker compose run --rm collector watch create --as ana --from-template afrr-po --name "My aFRR watch"
docker compose run --rm collector watch create --as bram --from-template bsp-am --name "BSP client alerts" --channel email --timing daily
docker compose run --rm collector feed --as ana
docker compose run --rm collector feed --as bram
docker compose run --rm --entrypoint python collector -m collector.selftest_detect   # revision + validation, rolled back
```

## Briefer: one-page digest per watch

Migration: `12_digests.sql`. Code: `agent/brief.py`. It runs as the restricted `market_agent` login.

- `approved_changes`: changes whose cited sources are all approved right now. Disable a source and its changes disappear from digests too.
- Code picks the watch's notifications for the period (daily or weekly), ranks them (severity, then profile match, then most recent) and takes at most 5. For each one it fetches the evidence with a ready-made citation: the peak claim, the averages, or the document's text chunk.
- gpt-5-nano only writes: Headlines (one sentence per item, with number, date and citation), Why this matters for you (no numbers), Watch next (no predictions, no numbers).
- Verification (`citations.py`): all the existing rules, plus a document citation needs an exact quote that appears in that document (`require_quotes`). Item lines the model copied are removed too. The Sources list is built by code.
- It's stored in `digests` (markdown, items used, removed sentences, tokens, cost). Email/Teams watches get a stub row in `delivery_log`.

```powershell
docker compose run --rm agent digest --as ana
docker compose run --rm agent digest --as bram
docker compose run --rm agent digests --as ana
```

Lessons from tuning, with the checker as the safety net:
- With a document example in the prompt but no document items, the model invented 5 document headlines (even "Bloomberg"). The checker dropped all 5 (ids no tool returned). Now the document instructions are only included when a document item exists.
- With placeholder examples, the model copied the item lines verbatim. Now it gets a concrete example sentence, and code removes copied item lines.

## Evaluation: the error rate

`agent/agent/evals/questions.json` holds 18 questions with answers checked against the database:
- 8 data questions
- 4 document questions (CREG, ACER)
- 4 "should say I don't know" (a date not collected, TenneT not approved, a cause no document explains, ENTSO-E not connected)
- 2 role checks (ana's digest must hold the 780.8 spike and leave out the -1000 price; bram's must hold the -1000)

Code scores each answer, with no LLM judging:
- expected numbers, times and names must be in the CHECKED answer (format-agnostic, minus signs must match)
- a valid citation of the right kind must be present
- "don't know" questions must refuse and must not name forbidden causes
Results go to `eval_runs` / `eval_results` (migration `14_evals.sql`).

```powershell
docker compose run --rm agent eval                 # all 18, about $0.004
docker compose run --rm agent eval --only idk      # a subset by id prefix
docker compose run --rm agent eval --history       # error rate per run
```

What the first run (15/18) found, and what was fixed:
1. **A wrong fact that passed the citation checker.** Asked for the LOWEST price, the model said 696 EUR/MWh. The tool `top_values` had silently defaulted to the HIGHEST five, and 696 really is in claim 501, so the citation was valid. Fix: `order` is now required and every row says "1 of the lowest". Lesson: citation checks catch wrong numbers, not wrong words like "lowest", which is why the eval set exists.
2. No tool for one exact quarter-hour, so the model wrote "???". Fix: a new `value_at` tool.
3. A correct refusal ("I don't have an explanation for 3 December 2026") was dropped because its date counted as an uncited number. Fix: numbers the user wrote in the question need no citation.
4. A correct average was cited together with the day's minimum claim, so the checker dropped the sentence. This is kept on purpose: a wrong citation next to a right number is still wrong. The prompt now says to cite only the source for averages.

Result after the fixes: 3 full runs, 53/54 passed (1.9% error rate). The one miss was a safe "I found no data" on the 3 Dec average, with no wrong facts in any run. The model is non-deterministic, so the rate is reported over several runs, not one.

## Verifier agent: a second model checks the MEANING (Domen, 2026-12-05)

The citation checker (code) proves that the number in a sentence belongs to the item it cites. It cannot see meaning: "the LOWEST price was 696 [claim:501]" passes, because 696 really is claim 501, but claim 501 is the 5th HIGHEST. The verifier closes that gap.

How it works (`agent/agent/verify.py`):
1. The tools record what each item MEANS, not only its number: claim 617 = "MAXIMUM imbalance price on UTC day 2026-12-03: 780.8 EUR/MWh at 14:15, the highest of 96 quarter-hours" (`Seen.context` in `tools.py`).
2. After the code check, every remaining sentence goes to the verifier model (`VERIFIER_MODEL`, gpt-5-mini) in ONE batched call. The model sees only each sentence's cited items: the database row, what the tool said it meant, and, for comparisons only, the other tool results of that run. For a digest, it sees the items the briefer was given plus who the reader is.
3. Verdict per sentence: `supported`, `partly` (core right, adds a cause, duration, "ever", time zone, ...) or `not_supported` (wrong ranking, day, unit, direction or actor).
4. `partly` and `not_supported` are both removed and listed with the reason. If nothing is left, the answer is the standard "I don't know: no statement could be verified against the approved sources."
5. If the verifier itself fails (error or daily budget reached), the text is kept but marked "not verified". It is never silently passed and never silently deleted.
6. Every verdict goes to `verifier_log` (migration `16_verifier.sql`, append-only). The cost goes to `llm_usage` under the verifier's model and counts against the same daily cap.

Settings in `.env`:
- `VERIFIER_MODEL=openai/gpt-5-mini`
- `VERIFIER_PRICE_IN_PER_M=0.25` and `VERIFIER_PRICE_OUT_PER_M=2.00`: standard tier, checked 2026-12-05 on developers.openai.com/api/docs/pricing
- `VERIFY=on`: set it to `off` to switch the verifier off

The API service gets the same settings, and `/ask` and `/digests` return `verified`, `verifier_cost_usd` and `verifier_latency_s`.

```powershell
docker compose run --rm agent traps                               # trap set, verifier = gpt-5-mini
docker compose run --rm agent traps --model openai/gpt-5-nano     # same set, cheaper model
docker compose run --rm agent eval --no-verify                    # eval without the verifier, to compare
```

### Trap set (`agent/agent/evals/traps.json`)

The set has 12 wrong sentences and 13 right ones. Each runs the real tools first, so the evidence is genuine. The traps:
- a wrong ranking
- the wrong day
- the wrong direction (fell vs rose)
- an invented cause ("low wind")
- the wrong unit (EUR/MWh vs MW)
- the wrong actor (CREG vs E-Control)
- an invented duration
- "highest ever"
- "UTC" added to a CREG time
- uncited general knowledge

The right sentences include honest limit statements ("I only have Belgian data").

| Run (5 Dec) | Code alone | gpt-5-mini caught | mini false alarms | gpt-5-nano caught | nano false alarms |
|---|---|---|---|---|---|
| first 20 sentences (mini: 2 runs) | 0/10 | 10/10, 10/10 | 0/10, 0/10 | 10/10 | 0/10 |
| 24 sentences | 0/12 | 12/12 | 0/12 | 11/12 (missed the UTC trap) | 0/12 |
| 25 sentences, 3 more runs | 0/12 | 11/12, 12/12, 12/12 | 0/13, 2/13, 0/13 | – | – |

What this says:
- Code alone catches **none** of these traps, and the verifier catches almost all of them. Over 5 mini runs: 55 of 56 wrong sentences caught, and 2 false alarms out of 58 right ones. The 2 were pedantic: "manipulating the electricity market" when the text says "the balancing energy market", and a limit statement.
- The verifier is itself a model, so it varies from run to run. It is a second safety net, not a guarantee.
- Nano was as good on the simple traps but missed the subtle one, so mini stays.

### Eval set with vs without the verifier (3 runs each, after fixes)

| | Passed | Per answer | Per digest |
|---|---|---|---|
| without verifier | 54/54 | 2.5 s, about $0.00023 | 1.8 s, about $0.00015 |
| with verifier | 47/54 | 5.2 s (+2.7 s), verifier +$0.00054 | 9.6 s (+7.8 s), verifier +$0.0017 |

Why "with" scores lower:
- **5 of the 7 failures are not the verifier's doing.** In those answers the model put the citation in the NEXT sentence ("...was 780.8 at 14:15." then "The value is cited from the data [claim:617]."), so the code checker removed the fact. This is random behaviour of the answering model, and it also happened in an earlier batch without the verifier.
- **1 is a real catch.** The verifier removed a wrong digest headline for Bram ("-1000 EUR/MWh ... with a period of zero value around 04:45-05:00"). The scorer counts that as a fail because the -1000 is then missing.
- **1 is a false alarm.** Honest "I can't give the German price from Belgian data" sentences were removed. Fixed afterwards: statements about the assistant's own limits are always allowed. Trap R13 now covers this.

The eval questions are "clean", so it barely shows what the verifier is for: the wrong-meaning sentences in the trap set.

What building it found and fixed:
- **A real error, found by the verifier.** The answer prompt said "all times UTC", so the model also stamped UTC on CREG document times, which are most likely Belgian local time. The prompt now says to copy document times as written.
- **Repeatable answers.** Several quarter-hours on 3 Dec tie at 50 EUR/MWh, and `daily_stats` returned a different one each run. Ties now go to the earliest time.
- **Fewer false alarms.**
  - The verifier now gets the claim's area ("BE imbalance = Belgium").
  - Digest sentences are labelled headline or interpretation.
  - It is told who the reader is, so "could affect aFRR bidding" for Ana counts as interpretation, not as a new fact.
- **A scorer bug.** The standard "I don't know: ..." answer now counts as a refusal.

### Second round (Domen, 2026-12-05: go with both recommendations)

What changed:
1. **Digest advice is judged more gently.** In the "Why this matters" and "Watch next" sections, only `not_supported` is removed. Headlines and answers stay strict: `partly` is removed too.
2. **A citation one sentence late now counts.** When a sentence states a number with no citation and the next sentence has one, the first sentence borrows it (`citations._lend_citations`). The normal checks still run, so "999 EUR/MWh [claim:617]" is still dropped.
3. **A step-wasting bug is fixed.** After a document search, the model often called `get_sources` with chunk ids. That used up its 4 steps, so it sometimes answered "I don't have access right now". The tool description and the prompt now say the source list is added by code.

Result: 3 eval runs with the verifier gave **51/54** (17, 16, 18), up from 47/54. There were no wrong facts. The remaining misses are the answering model sometimes giving up ("I don't have access right now") on document questions. On the trap set, mini caught 11/12 with 0/13 false alarms; it missed the subtle UTC trap again, which it catches in about 3 of 5 runs.

### Gemini (free tier) tried as verifier (Domen, 2026-12-05: stay with gpt-5-mini)

The verifier stays **gpt-5-mini**. Gemini is an option you can turn on with a setting:
- `VERIFIER_MODEL=gemini/gemini-3.5-flash-lite` in `.env` (needs `GEMINI_API_KEY`).
- `VERIFIER_FALLBACK_MODEL` (default `openai/gpt-5-mini`) judges when the main verifier is busy or out of quota. The result says so.
- Calls to "busy" (503) or rate-limited (429) providers retry 3 times with a pause. A used-up daily quota is reported in plain words and not retried.

Trap set results, 5 Dec, one run each:

| Verifier | Wrong caught | False alarms | Per check | Cost |
|---|---|---|---|---|
| gpt-5-mini (5 runs) | 55/56 | 2/58 | about 3 s | about $0.0005 |
| gemini-3.5-flash-lite (free) | 11/12 | 1/13 | 3.1 s average, 41 s worst (rate-limit waits) | $0 (paid tier: about $0.0005) |
| gemini-3.8-flash (free) | 7/7 before its quota ran out | 0/1 | 40–175 s | $0, but only **20 requests per day** |

Before using the free tier:
- Google may use free-tier inputs to improve its products. That is fine for public data like ours, but not for company data; use the paid tier or an enterprise/EU contract for production.
- Free limits are small and Google doesn't publish them per model; check https://aistudio.google.com/rate-limit.
- Daily quotas reset at midnight Pacific time.

## Knowledge graph: who did what to which market (Domen, 2026-12-05; backend only, no viewer yet)

Bubbles are **entities**: regulators, TSOs, organisations, products, regulations, documents and events (our alerts). Lines are **relations**: publishes, decides_on, approves, consults_on, fines, applies_to, concerns, about_product and mentions.

Every line is a claim like any other fact here. It keeps:
- the document part it came from
- an **exact quote**
- the three dates (happened, published, learned)
- the **verifier's verdict**

It is append-only (migration `18_graph.sql`). Only verified lines from approved sources are visible (`approved_relations`), seen through the resolver's merges (`graph_lines`).

How a line is made (`agent/agent/graph.py`):
1. **Code lines ($0):**
   - publisher → publishes → document
   - document → about_product → aFRR, mFRR, … when the text names the product (the quote is that sentence)
   - every data alert becomes an event: Elia → publishes → event → about_product → imbalance
2. **Extractor** (gpt-5-nano, JSON): reads one document part and proposes named entities and up to 6 lines, each with an exact quote. Descriptions ("reporting energy data") and values ("€150,000") are refused as bubbles.
3. **Code check:** the quote must really be in the text. This is free and stops invented quotes.
4. **Verifier** (gpt-5-mini): one call per document part judges every line against the text. Only `supported` lines are shown, and the rest stay in the audit (`GET /graph/rejected`).

```powershell
docker compose run --rm agent graph build            # code lines, then the extractor on parts not done yet
docker compose run --rm agent graph summary          # counts, top bubbles, example lines with sources
docker compose run --rm agent graph show E-Control   # one bubble with all its lines
docker compose run --rm agent eval --only graph      # 6 graph questions, scored by code, $0
```

First build (5 Dec), over 102 CREG and ACER document parts, cost $0.048:
- The extractor proposed 385 lines. 301 were refused because they named a description, not a thing.
- Of the rest, 14 had a quote that is not in the text, the verifier rejected 25, and 44 were verified.
- Visible now: 170 lines between 100 bubbles.
- Example: E-Control → fines → managing director of a balancing service provider, quoting "E-Control, has fined the managing director of a balancing service provider (BSP) €150,000" [ACER, published 13 Nov 2026, link].

## Knowledge graph ontology, entity wiki, graph quality (2026-12-08)

Typed entities (25 types: companies, TSOs, regulators, countries and regions in EN/FR/NL/DE, commodities,
technologies, projects, regulations, documents, events …) with canonical ids (`country:BE`, `org:elia`,
`regulation:2019/943`), 14 relation types with a verification status (confirmed / verified / inferred) and sources on
every line, a wiki page per entity (`GET /kg/entity/{id}`, `/wiki/{id}`), subgraph exploration with filters
(`GET /kg/subgraph`, Knowledge Graph → Explore) and deterministic quality runs (`GET /kg/quality`, Knowledge Graph →
Quality). Merges and retyping still need an approver. Full description, commands, the review list and limits:
[docs/knowledge-graph.md](docs/knowledge-graph.md).

## Resolver agent: one thing, one bubble (Domen, 2026-12-05)

`agent/agent/resolver.py`, migration `19_resolver.sql`. It compares every pair of visible bubbles.

**Certain matches: the agent merges them itself, logged as `resolver-agent`:**
- `normalised`: the same name after dropping case, accents, punctuation, "the" and legal forms (SA, NV, BV, GmbH, Ltd, …)
- `acronym`: the initials of the other name ("BSP" = "balancing service provider")
- `bracket`: "inside information platforms (IIPs)" = "IIPs"

**Uncertain matches go to a review queue:**
- `spelling`: names that are 80–97% alike
- `words`: one name's words are all inside the other's
- `kind`: the same words, but the extractor gave the two names different kinds

The LLM (gpt-5-nano) adds a suggestion (same, different or unsure) with a reason. **It never merges anything.** Only a user with the `approve` permission can accept or reject a queued pair. The database enforces this, and the agent can't make review merges itself.

**Values are not things.** The resolver flags names that are amounts, dates or counts ("€150,000", "0.49 GW", "July 2027", "8 countries") as `not_an_entity`, and they leave the graph.

**Nothing is overwritten.**
- A merge is a row in `entity_merges` that records who, what, why, the method and the score.
- Undo adds a new `undo` row; the merge row stays.
- Decisions, suggestions and flags are rows too.
- The graph reads every bubble through `canonical_entity()`, so a merged name resolves to its bubble, and future text with that name lands there directly. All of the merged bubble's names become aliases.
- **Multilingual names** are kept as aliases: CREG (EN/FR/NL), ACER (EN/FR/NL), European Commission (FR/NL), and the aFRR, FCR and imbalance products in French and Dutch.

```powershell
docker compose run --rm agent resolve run [--dry-run]                   # flag values, merge certain, queue the rest
docker compose run --rm agent resolve review list
docker compose run --rm agent resolve review accept 1 --as ana --reason "same report series"
docker compose run --rm agent resolve review reject 2 --as ana --reason "a person is not the company"
docker compose run --rm agent resolve undo 3 --as ana --reason "..."
docker compose run --rm agent resolve log
docker compose run --rm --entrypoint python agent -m agent.selftest_resolver   # proves the rules, rolled back
docker compose run --rm agent graph clean [--dry-run]                   # hide people, places, roles, unnamed rules
docker compose run --rm --entrypoint python agent -m agent.selftest_quality    # the bubble rules, no database, $0
```

What may be a bubble (`agent/agent/quality.py`, code only, used by the extractor before a line is stored and by
`graph clean` for bubbles already in the graph): a named organisation, regulator, grid operator, product or rule.
Never a person or job title, a place, a description or role ("market participants"), a web page (privacy, cookies),
an e-mail address, or a "rule" without a title, number or acronym. A publisher is a regulator only if it is one: the
trade press and TED are organisations. `graph clean` writes flags (actor `graph-quality`, liftable, every reason kept)
and puts kind fixes in the review queue, because a merge that is not a certain match needs an approver.

First run (5 Dec):
- 6 value bubbles flagged.
- 1 certain merge: "BSP" → "balancing service provider".
- 4 pairs in the review queue, waiting for an approver, for example "REMIT Quarterly" (regulation) vs "REMIT Quarterlies" (organisation), where the LLM says unsure. Another is "managing director of balancing service provider" vs "balancing service provider", where the LLM says different.
- LLM cost: $0.00008.

The self-test shows:
- bram (proposer) is refused
- ana (approver) can merge, undo and reject
- the agent cannot make a review merge
- nothing can be deleted

## Wiring: one daily pipeline, the agents connected (Domen, 2026-12-05)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_daily.ps1                 # the whole day
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_daily.ps1 -SkipCollect    # no web fetches
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_daily.ps1 -ForceDigests   # digests now, even if done today
```

| Step | What | Cost |
|---|---|---|
| 1 collect | fetch approved sources | free |
| 2 graph | read only NEW document parts into the graph (a part read once is never paid for again) | LLM |
| 3 resolve | merge certain names, flag values, queue unsure pairs | LLM hints only |
| 4 detect | changes once for everyone, including new graph facts; deliver to watches | free |
| 5 digests | a verified briefing for each watch that is due (`agent due`) | LLM |

- Every step's output, exit code and time go to `logs/pipeline-<time>.log` (ignored by git), along with the spend before and after.
- At the daily cap, a paid step stops by itself (exit 3). The pipeline then skips the paid steps, still runs the free ones, and the next run picks up where this one stopped.

**How the resolver now feeds the other agents** (`common/names.py`, one shared `norm()`):
- **Watches** match publishers and topics through the alias list. A watch on the French name of ACER gets ACER alerts. A topic's other names match as whole words.
- **Search** (`search_documents`) adds the other names of things named in the question to its keyword half. "BSP" also searches "balancing service provider", and REMIT also searches "Regulation (EU) No 1227/2011".
- **Graph facts become alerts**: new rule `graph_fact` (migration 20).
  - Each verified fact line ("E-Control fines …", "ACER consults on …") from an approved source published in the last 60 days becomes one change per actor, verb and document. Three lines about one fine are one alert, with the quote that carries the amount.
  - `fines` is major; `applies_to` is info (background); the rest are notable.
  - A watch that follows `new_document` also gets the facts read from those documents, still filtered by its topics, publishers and severity.
  - In digests, a fact is cited by its document part `[doc:ID]`, so it gets the same quote rule, link and verifier as any document.
- **Q&A graph tool** `graph_lookup(entity, predicate?, depth?)` returns verified facts with their quote and a ready `[doc:ID]` citation, so the citation checker and the verifier check every answer built from it. A typed lookup ("fines", about REMIT) looks one step further, because the fine line is E-Control → BSP and REMIT is next to it.

Example run (5 Dec, `-ForceDigests`), $0.004 in total, 2 minutes (mostly fetching):
- collect: 0 new, nothing changed at the sources.
- graph: 0 new parts (102 already read, $0).
- resolve: 0 merges, 4 pairs still waiting for an approver.
- detect: 4 new graph facts.
- digests: 2 built.

The E-Control fine (major) went to Ana's aFRR watch and into her digest as a verified, linked headline. Bram's watch follows only data alerts, so it got nothing. He can add `graph_fact`.

Eval after the wiring: 25/27, with graph 6/6 and graph Q&A 3/3 ("who was fined under REMIT, by whom, how much" → E-Control, €150,000, linked). The 2 misses were "don't know" questions where gpt-5-nano added Belgian numbers to its refusal; asked again, both refused correctly. No wrong facts.

## Newsletter agent: your own newsletter, written from your prompts (Domen, 2026-12-09)

A user builds a newsletter in the web app (**Research → Newsletters**). Each section is a prompt in plain words:
"Notify me about new CREG and ACER consultations", "Tell me about forced outages of Belgian power plants".
They choose daily, weekly (day and hour, Brussels time) or only-on-demand, and email, Teams or the app.

For every issue, each section gets two parts:

- **In short**: the prompt goes through the Ask agent, limited to the issue's period. That means the same tools
  on approved data only, the citation check in code and the verifier. Only cited sentences are kept, and what
  the checks removed stays visible on the issue page.
- **New this period**: the period's alerts that match the prompt, picked by code at no cost. Matching weights
  the prompt's words by how rare they are among the period's alerts. With three or more words, an alert must
  contain two of them. Source health, calm or volatile days and withdrawn alerts are never included.

A section with nothing in the period says so instead of padding. Every issue is stored (`newsletter_issues`)
with its sections, the email HTML, the cost and the delivery result.

```
docker compose run --rm agent newsletter list --as ana      # a user's newsletters
docker compose run --rm agent newsletter run 1 --send       # write an issue now and send it
docker compose run --rm agent newsletter due                # every scheduled issue that is due (run_daily step 5b)
docker compose run --rm --entrypoint python agent -m agent.selftest_newsletter   # 23 checks, $0
```

**Email.** Mail goes to **Mailpit**, a local inbox at http://localhost:8025, so nothing leaves the machine.
For real mail, set `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` (none, starttls or ssl), `SMTP_USER`,
`SMTP_PASSWORD` and `SMTP_FROM` in `.env`.

**Schedule.** `run_daily.ps1` sends what is due once a day. For sends on the hour, also run
`newsletter due` hourly. A newsletter is sent at most once per scheduled time, and the next issue starts
where the last scheduled one ended.

**Cost.** One Ask run per section, about $0.001 to $0.007 each with the default models. The daily budget
stops it like any other question (the API returns 429).

**API.** `GET/POST /newsletters`, `GET/PUT/DELETE /newsletters/{id}` (sections are replaced on PUT),
`POST /newsletters/{id}/issues {send}`, `GET /newsletters/{id}/issues`, `GET /newsletter-issues/{id}`,
`POST /newsletter-issues/{id}/send`. Owners see only their own newsletters.

## Delivery channels: Teams, WhatsApp, email, log (Domen, 2026-12-05)

`common/channels.py` is one shared "messenger": watches (instant alerts), digests and chat answers call `send(person, channel, message)`, and the channel does the rest. Migration `21_channels.sql`.

| Channel | State | What happens |
|---|---|---|
| `feed` | real | the alert is in the app feed (`GET /feed`) |
| `log` | real | what would be sent is written to `delivery_log`; nothing leaves |
| `email` | stub | written to `delivery_log` |
| `teams` | **real** | an Adaptive Card posted to a Teams **Workflow** webhook: title, severity, facts, each item with ✓ and source links, buttons to the sources |
| `whatsapp` | simulated | the exact WhatsApp Cloud API request is built and logged: an approved template (`market_alert`) for alerts we start, free text for replies within 24 h |

- Instant watches are told right away on their channel. Daily and weekly watches get their digest on their channel.
- Each delivery is logged in `delivery_log` with its status (`sent`, `failed`, `simulated`, `stub`, `skipped`) and the card as sent.
- Webhook URLs are secrets. They stay in `.env` and are never logged; the log names the target only (`teams:default`, `teams:ana`).

**Two-way chat** (`agent/agent/chat.py`):
- A question from WhatsApp or Teams goes through the same path as the app: tools on approved data, the citation check and the verifier.
- The sender must be linked to one active user in `user_channels`. An unknown number gets a fixed "ask your admin to link it" reply and no data.
- Every question and reply is logged in `chat_messages`.
- The demo links are fake numbers: Ana on +32470000001, Bram on +32470000002.

```powershell
docker compose run --rm agent chat --channel whatsapp --from "+32 470 00 00 01" "Who was fined under REMIT and how much?"
python scripts/mock_teams.py          # a local stand-in for Teams, then:
docker compose run --rm -e TEAMS_WEBHOOK_URL=http://host.docker.internal:8765/webhook --entrypoint python collector -m collector.selftest_channels
```

API (new, nothing existing changed): `GET /me/channels`, `GET /deliveries`, `POST /channels/test {"channel":"teams"}`, `POST /chat/incoming {"channel","sender","text"}` (header `X-Chat-Secret` = `CHAT_WEBHOOK_SECRET`; this is the door a Teams bot or WhatsApp webhook calls), `GET /chat/messages` (admins).

**To get real Teams alerts (5 minutes):**
1. In Teams, open the channel → `…` → **Workflows**. Pick the template **"Send webhook alerts to a channel"** (its trigger is "When a Teams webhook request is received").
2. Name it "Market Radar", choose the team and channel, and finish. Copy the URL it shows.
3. Put it in `.env` as `TEAMS_WEBHOOK_URL=...` (or `TEAMS_WEBHOOKS=ana=...;bram=...` for one per person). Never paste it in chat or git.
4. Run `docker compose up -d api`, then log in and call `POST /channels/test {"channel":"teams"}`, or set a watch's channel to `teams`.

The old "Office 365 connector" webhooks were retired in May 2026, which is why we use Workflows. Limits: 28 KB per card, about 4 per second.

**Real WhatsApp later** needs:
- a Meta business account, a WhatsApp business number and a permanent token
- the `market_alert` template approved in WhatsApp Manager

It is paid per message. The code change is small: replace "simulated" with one HTTPS call.

## Role starter packs: useful on day one, in any job (Domen, 2026-12-05)

Migration `22_role_packs.sql`. A pack is a job role with:
- default watches
- a digest style: how many headlines, daily or weekly, and how to write them
- 5 starter questions to show on day one
- a default channel

The person can change everything afterwards. Later the pack can come from their AD/Entra group (`auth_group`).

| Pack | Watches | Digest | Channel | Demo user |
|---|---|---|---|---|
| `afrr-po` aFRR product owner | prices + aFRR documents | daily, 5, numbers first | feed | ana |
| `bsp-am` BSP account manager | negative prices, imbalances, revisions | daily, 5 | email | bram |
| `analyst` Market analyst | everything notable | daily, 8, detailed | feed | chloe |
| `reg-affairs` Regulatory affairs | documents, consultations, fines (graph facts) | weekly, 5, quotes first | email | rita |
| `exec` Management | major items only | weekly, 3, plain words | email | marc |
| `trading` Trading desk | price events as they happen, no documents | daily, 5, numbers only | teams (instant) | tom |
| `comms` Communications | major events + who said what | weekly, 4, reusable by a journalist | email | cora |

```powershell
docker compose run --rm collector user packs
docker compose run --rm collector user onboard sam --name "Sam" --pack trading --as admin   # admins only
docker compose run --rm collector user show rita
docker compose run --rm agent digest --as rita
```

API: `GET /role-packs`, `GET /me/pack` (starter questions for the home screen), `POST /users/onboard` (admins).

How onboarding stays safe:
- It is one database function (`onboard_user`) that needs `manage_users`.
- A pack never makes an admin.
- Running it twice adds no duplicate watches.
- Every onboarding is logged in `user_onboarding_log`.

**Digest fix found with Rita's example.** The small writer model often left out the exact quote that a document headline needs, so the checks removed every headline and the page was empty. For a verified graph fact, the code now adds that fact's verified quote when the model gives none. The quote is exact by construction, and the citation check and the verifier still judge the whole sentence. Rita's weekly briefing now has 2 verified headlines: the E-Control fine and ACER's consultation open until 17 December.

## Company tracking: companies only, never people (Domen, 2026-12-05)

Migration `23_companies.sql` and `agent/agent/companies.py`.

The graph's organisation bubbles were a mix: companies, but also countries, groups ("households"), sites ("Doel 3") and a role ("managing director of a balancing service provider"). Each one now gets a type, stored in `org_types` (append-only, with who decided and why):
- **By code where certain:** TSOs are companies, regulators are public bodies, countries are places, and roles are `person_or_role`.
- **By the small model otherwise.** It only suggests, with a reason, and a person can overrule it later (method `review`).

First run: 8 companies (Elia, TenneT, 50Hertz, Eustream, APG, Fluxys Belgium, Fluxys hydrogen SA, AEGIS), 8 public bodies, 22 groups, 6 places, 2 assets, 3 publications, and 1 role flagged. Cost under $0.001.

**Never people.** A person or a role at a company is flagged `person_or_role` and leaves the graph. The event stays, told about the company: "E-Control fines a balancing service provider". The quote is still the source's own words.

- **Profile:** other names, verified facts (quote, link, dates), the documents that mention it, alerts about it, and how many people watch it.
- **Watch this company:** a watch with a `companies` filter gets only changes about those bubbles: graph facts, documents the graph read them in, and data alerts built about them. A company with no facts yet can be watched; its first verified fact becomes an alert.

```powershell
docker compose run --rm agent companies classify          # also step 3b of scripts\run_daily.ps1
docker compose run --rm agent companies list
docker compose run --rm agent companies show "E-Control"
docker compose run --rm collector watch create --as rita --name "Company: E-Control" --company "E-Control Austria"
```

API: `GET /companies`, `GET /companies/{id}`, `POST /companies/{id}/watch`.

Two fixes found on the way:
- **Graph alerts keep a stable key.** It is now the group's first line among all its lines, flagged ones included. Without that, flagging the role raised the E-Control fine a second time instead of correcting it. That one duplicate (change 63) has a correcting row marking it as a duplicate of 64, lowered to info, and is kept for the audit trail.
- **Alert quotes come from all the group's verified lines,** so the fine alert keeps "€150,000".

**regelleistung.net (auction results), proposed as source 30, NOT approved:**
- No documented API or data feed: the data centre is a JavaScript app, and a guessed export address answered HTTP 400.
- The imprint says reusing its content "requires prior written permission from the German TSOs". No open-data licence is named.
- The brief lists the source family, but this licence point needs a person to decide (Domen / Elia) before anything is collected. It also needs a collector for its export files (onboarding v2).
- The onboarding agent now reports an error page (400, 403, …) as a finding instead of crashing.

## Sources agent: daily self-check of every source (Domen, 2026-12-06; 1 of 4 agents)

Four agents (Sources, Topics, Companies, Markets) write into the same memory under the same checks. The **Sources agent** comes first: it owns onboarding and, from now on, the health of every approved source. It is plain code with no model, so it costs $0. It is step 1b of `scripts\run_daily.ps1`; on Mondays it also re-checks the terms.

- **Fresh?** The last successful run is compared with the schedule: hourly 3 h, daily 36 h, weekly 9 days; manual sources have no deadline.
- **Failing?** 2 errors in a row count as failing; 1 error is a warning.
- **Drift?** The live look finds an empty feed, or a listing whose selector finds nothing.
- **Allowed?** robots.txt still allows it (or a recorded exemption). HTTP 401/403 means blocked, and is never worked around. The terms/legal links are compared with last week's.
- **Result:** each source gets a status (ok / stale / failing / blocked) with reasons, stored append-only in `source_checks`.
- **Alerts:** when a status changes, it becomes an alert (rule `source_health`) that goes only to the approvers' "Source health" watch.

```powershell
docker compose run --rm collector health --probe          # --weekly adds robots + terms; --quiet one line each
docker compose run --rm --entrypoint python collector -m collector.selftest_health
```

API: `GET /sources/health`, `GET /sources/{id}/health`, `GET /costs/daily`. Screens: `docs/dashboard-brief-5.md`.

## Ask routing: each question sees only the 2-3 tools it needs (Domen, 2026-12-06)

Migration `30_ask_routes.sql`, `agent/agent/router.py`, `agent/agent/fixes.py`.

- **Router:**
  - Code rules first: keywords, company names and topic names from the database. They pick 1-3 intents from a fixed list (extreme, value at a time, average, stats, chart, topic, company, facts, why, documents).
  - Each intent maps to 2-3 tools, and `search_documents` is always added.
  - The small model is asked only when the rules are unsure: on the eval set, 36 of 40 questions are routed by rules alone.
  - The answer model sees 2.9 tools on average instead of 11.
  - A question about another country gets a note to say "no data" instead of giving Belgian values.
- **Logging:** every answer's route (intents, tools, rules or model, matched words) and any code fixes go to `ask_routes`. `POST /ask` also returns `route` and `fixes` (additive).
- **Code check on highest / lowest:** a sentence that says highest / peak / maximum / lowest / minimum and cites a value must cite the true extreme of that series in the question's period. Code recomputes it from the database; a wrong one is replaced by a code-written sentence citing the true extreme, or removed. This fixes the "286.08 was the highest on 3 Dec" case (the true highest is 780.8).
- **Stats citations:** a mean / median / percentile cited as a claim (or with a made-up id) gets the citation of the stats row that holds it. The number itself is never changed.
- **Nudge:** if the model answers without calling any tool, it is asked once to call one first.
- **Results:**
  - Full eval set, 5 runs after routing: 32, 35, 36, 34, 35 of 40. Before routing: 30 of 40.
  - Every run: data 8/8, don't-know 4/4, charts 4/4, graph 6/6. Market 3/3 in 4 of 5 runs.
  - Trap set: 12/12 wrong sentences caught, 1/13 false alarm.
  - The remaining misses are safe "don't know" answers or the verifier being strict, not wrong facts.

```powershell
docker compose run --rm --entrypoint python agent -m agent.selftest_routing    # 25 checks, $0
```

## Topics agent: topics, dated events and deadlines (Domen, 2026-12-06; 2 of 4 agents)

Migration `27_topics.sql`, `agent/agent/topics.py`. Step 1c of `scripts\run_daily.ps1`.

- **Fixed topic list** (`topics`): balancing (with aFRR, mFRR and FCR under it), REMIT, tariffs, network codes, CRM, congestion, flexibility, and other.
- **Topics per document** (`document_topics`, append-only):
  - Rules come first. A title that names a topic, or text that names it at least 3 times, is enough. Acronyms (aFRR, REMIT, CRM) must match in capitals.
  - Only documents the rules can't place go to gpt-5-nano. It may pick only from the fixed list, and code refuses a pick whose words aren't in the text.
  - First run: 16 documents placed by rules and 36 by the model, for $0.0014.
- **Dated events** (`topic_events`, append-only with corrections):
  - gpt-5-nano reads each CREG / ACER / EC document once and proposes decisions, consultations, deadlines and dates of effect, each with an exact quote.
  - Code checks that the quote is in the document and the date is written in the quote (EN/FR/NL/DE month names or numbers). gpt-5-mini then checks the meaning.
  - A document is never read twice. A document's own publication date is not an event.
  - First run: 52 documents, 61 events proposed, 20 refused because the date was not in the quote, and 7 visible after all checks. Cost $0.023, about $0.00045 per document: $0.00007 to read and $0.00038 to check. That is above the $0.0002 target because of the verifier.
- **Alerts:**
  - `topic_deadline`: a verified deadline in the next 14 days.
  - `topic_decision`: a verified new decision.
  - Watches can follow topics by key (`topic_keys`).
- **Q&A:** the `topic_timeline` tool answers "what is coming up on X" with cited quotes.

```powershell
docker compose run --rm agent topics run                  # classify + events; --no-llm = rules only
docker compose run --rm agent topics upcoming --days 30
docker compose run --rm agent topics timeline flexibility
docker compose run --rm --entrypoint python agent -m agent.selftest_topics   # 19 checks, $0
docker compose run --rm agent eval --only topic                              # 3 questions
```

API: `GET /topics`, `GET /topics/upcoming`, `GET /topics/{key}/timeline`, `GET /topics/{key}/documents`. Screens: `docs/dashboard-brief-6.md`.

## Companies agent: what each company itself wants, with its topic and source (Domen, 2026-12-06; 3 of 4 agents)

Migration `28_companies_agent.sql`, `agent/agent/positions.py`. Step 3c of `scripts\run_daily.ps1` (`positions extract all --mentions`). Companies only, never people.

- **Two kinds of source:**
  - the company's own approved pages (the model reads them and copies the quote; code checks it);
  - approved CREG / ACER / EC documents that name the company. Here **code** picks the sentences where the company is the one acting ("Eustream proposes ...", "than Eustream had proposed"), so the quote is real by construction. The model only labels them. A document part with no such sentence costs $0.
- **Every item has:**
  - a topic from the Topics table;
  - a kind: position, statement, proposal or consultation response;
  - a stance, the exact quote, the source and its dates;
  - own source or "reported by" the publisher.
- **Checks:** gpt-5-mini checks the meaning. Corrections are new rows (`supersedes`). Statements about people are dropped.
- **Resolver link:**
  - The company's names come from the graph (merged bubbles and aliases).
  - Adding a company first asks the resolver whether it already exists under another name ("Fluxys Belgium SA" = "Fluxys Belgium").
- **Alerts:**
  - `position_change` (notable): a company's stance on a topic changed over time. Neutral is not a stance, and one day counts as one moment.
  - `company_statement` (info): a new verified item.
  - Both reach watches on the company and on the topic.
- **Ask:** the `company_positions` tool.
- **First run, 6 Dec:**
  - 9 companies read; 38 items proposed.
  - 19 quotes made up by the model and refused by code (this was before the code-picked sentences), 10 only partly supported, 9 rejected, and 2 verified.
  - The 2 verified ones are both Eustream on network tariffs (ACER, 3 Nov 2026), e.g. "Eustream proposes to use a wide set of European TSO tariffs, including those from Northwestern Europe, as a reference."
  - Cost $0.011.
  - The regulator documents hold few company views. Approving companies' own pages (smartEn, source 32) is what will fill this.

```powershell
docker compose run --rm agent positions extract all --mentions
docker compose run --rm agent positions topics "Eustream"          # grouped by topic, stance changes
docker compose run --rm agent positions timeline "Eustream"
docker compose run --rm --entrypoint python agent -m agent.selftest_companies          # 13 checks, $0
docker compose run --rm --entrypoint python collector -m collector.selftest_companies  # 10 checks, $0
```

API: `GET /companies/{id}/timeline`, `GET /companies/{id}/positions?group=topic` (the flat list is unchanged), `POST /companies` returns `linked_to`. Screens: `docs/dashboard-brief-7.md`.

## Markets agent: series, daily statistics, unusual days (Domen, 2026-12-06; 4 of 4 agents)

Migration `29_markets.sql`, `collector/collector/markets.py`. Step 1d of `scripts\run_daily.ps1`. Plain code with no model, so it costs $0.

- **Series registry** (`market_series`):
  - 4 live from Elia Open Data ods134: imbalance price, system imbalance, and the marginal upward and downward activation prices (aFRR/mFRR).
  - aFRR and mFRR activated volumes are marked `needs_source`: no approved Elia dataset has them yet, and one must be onboarded and approved (four-eyes).
  - 2 ENTSO-E slots (BE day-ahead price, imbalance volume) are `waiting_for_token`.
- **Daily statistics** (`market_daily_stats` view): per UTC day, the count, min, max, mean, spread and p05/p25/p50/p75/p95. They are always computed from the latest approved values, and min and max carry their claim ids.
- **Flags** (`market_flags`, append-only with corrections). Each day is compared with the series' own previous days (up to 14; at least 2):
  - `high_anomaly` / `low_anomaly`: the peak or low is at least 6 robust deviations from the window's median and beyond the window's extreme. Major from 12 deviations.
  - `volatile` / `calm`: the spread is at least 2x / at most 0.5x the usual daily spread.
  - `long` / `short`: system imbalance average beyond ±100 MW.
  - Only complete past days are judged.
- **Context, not cause:** a flag stores the topic events and documents of the same day, each labelled "same day; context only, not a cause". Q&A is told never to call it a cause, and an eval question checks it refuses to.
- **Alerts:** `market_anomaly` and `market_regime`, routed by product and topic like other alerts.
- **Ask:** the `market_stats` tool (percentiles, flags).
- **First run, 6 Dec:**
  - 16 days judged and 15 flags. 7 anomalies, e.g. imbalance price 780.8 EUR/MWh on 3 Dec at 14:15 UTC (15.1 deviations) and −1000 EUR/MWh on 4 Dec at 04:45 UTC (22.4 deviations).
  - 8 regime flags.
  - No same-day news on those days, so no context.

```powershell
docker compose run --rm collector markets list
docker compose run --rm collector markets run              # idempotent; a changed value adds a correction row
docker compose run --rm collector markets stats imbalance_price --days 7
docker compose run --rm --entrypoint python collector -m collector.selftest_markets   # 16 checks, $0
```

API: `GET /markets`, `GET /markets/{series}/stats`. Screens: `docs/dashboard-brief-8.md`.

## Charts in answers (Domen, 2026-12-06: "chart data plus spec, app draws it")

`agent/agent/charts.py`, migration `25_charts.sql`.
- **What the model chooses:** the Q&A agent has a `make_chart` tool. The model only chooses what to draw:
  - 1-2 series (imbalance price, system imbalance, MIP, MDP)
  - the days to show
  - the chart type: line, daily bars, distribution, or day comparison
- **What code does:** fetches the points from `approved_claims`. Every point keeps its claim id, source, published and learned dates. Code also adds markers on the same timeline: alerts (spikes, negative prices, revisions) and documents published in the period.
- **What the model gets back:** a summary (min, max and average, each with its citation). The caption it writes passes the same number check and verifier as every answer.
- **API:** `POST /ask` gains `blocks` (chart, checked text, table) and `chart_ids`; `GET /charts/{id}` returns a stored chart. The app draws the charts (`docs/dashboard-brief-4.md`, Recharts).
- **Evals:** 4 chart questions, all pass. The whole set scores 30/31.

```powershell
docker compose run --rm agent ask "Show me a chart of the imbalance price on 3 December"
```

## Follow a company: its positions, and a briefing before a meeting (Domen, 2026-12-05)

Migration `24_company_positions.sql`, `collector/collector/company.py`, `agent/agent/positions.py`.

1. **Add a company and its own pages.** Each page goes through the onboarding check (domain fence, robots.txt, terms links, type, preview) and lands as a **proposed** source tied to the company. Someone else approves it (four-eyes; the database refuses the proposer).
2. **Collect.** The normal collector fetches approved pages. Their documents keep `registry_id`, so we know which company they belong to.
3. **Positions** (step 3c of `scripts\run_daily.ps1`). The small model proposes: topic, stance (supports / opposes / asks_for / concerned / neutral), one plain statement and an exact quote. Then two checks:
   - The quote must be in the text (code).
   - The verifier must agree the text supports it (gpt-5-mini).
   Statements about a person are dropped: companies only. Only checked positions are visible (`approved_positions`). On a first test, the verifier rejected 2 made-up "Elia positions" from an ACER page that never named Elia.
4. **Pre-meeting briefing** per company + topic, built mostly by code from verified material:
   - who they are, and which of its pages we follow
   - its latest positions on the topic (quote + source)
   - recent fines, decisions and consultations (verified graph lines and alerts)
   - how its view changed. The model writes this; the verifier checks it. If the record is too short, code says so.
   - 3 questions worth asking. Each must cite a source; they are marked as questions, not facts.
   Cost is about $0.001.

```powershell
docker compose run --rm collector company add "smartEn" --country EU --as bram
docker compose run --rm collector company link "smartEn" https://smarten.eu/news/feed/ --kind news --as bram
docker compose run --rm collector registry approve 32 --as domen --reason "..."    # someone other than bram
docker compose run --rm collector collect 32
docker compose run --rm agent positions extract "smartEn"
docker compose run --rm agent positions brief "smartEn" --topic "flexibility" --as ana
```

API: `POST /companies`, `GET|POST /companies/{id}/sources`, `GET /companies/{id}/positions`, `POST /companies/{id}/briefing`, `GET /meeting-briefs[/{id}]`. Screens: `docs/dashboard-brief-3.md`.

**smartEn** (Smart Energy Europe, the EU association of demand-side flexibility companies) is the demo company: its news feed is source 32. It waits for a human approval: I did not approve it myself under a demo user, because then one actor would have done both four-eyes steps.

## Corrections to changes (Domen, 2026-12-05)

Changes stay append-only. When a known event now reads differently (wording, severity, values), `detect` adds a CORRECTING row:
- `supersedes` points to the old row, and `correction_reason` records why (`--reason "..."`)
- the old row stays as history (migration `15_change_corrections.sql`)
- `approved_changes`, which feeds, digests and the API use, shows only the latest version
- the correction takes over the earlier alert in each feed and keeps its read/unread state, so there's no duplicate alert. Email/Teams stubs say "CORRECTION of an earlier alert".

Applied once: the 4 stored price-spike changes said "N quarter-hours above 500 EUR/MWh", but only some were above 500 (the rest were above the 99th percentile). They're corrected to, for example, "26 quarter-hours were flagged … 10 of them above 500".

## For the frontend team: the REST API

**Run it** (Docker Desktop running, in the `market-radar` folder):

```powershell
docker compose up -d api
```

- Base URL: `http://localhost:8000`
- Interactive docs: http://localhost:8000/docs. Click **Authorize** and paste a token.
- OpenAPI spec: http://localhost:8000/openapi.json. Generate TypeScript types with `npx openapi-typescript http://localhost:8000/openapi.json -o src/api.d.ts`.
- CORS allows `localhost:3000`, `5173` and `8080`.
- Code is mounted live. After editing Python, run `docker compose restart api`.

**Login (demo).** There's no password: pick a demo user and get a token valid for 12 hours. Send it on every call.

```
POST /login            {"username": "ana"}        -> {"token": "...", "user": {...}}
GET  /me               Authorization: Bearer <token>  -> role + permissions (use it to show/hide buttons)
GET  /users            (no login) demo users for a login picker
```

Demo users:
- `chloe`: viewer (read, ask)
- `bram`: proposer (+ propose, onboard)
- `ana`: approver (+ approve)
- `admin` / `domen`: admin

In production, the login is replaced by Microsoft Entra ID (the `current_user` function in `api/api/main.py`). Every other endpoint stays the same.

**Endpoints** (full schemas in /docs):

| Area | Calls |
|---|---|
| auth | `POST /login`, `GET /me`, `GET /users`, `GET /health` |
| registry | `GET /sources`, `GET /sources/{id}` (settings, onboarding report, approval history, runs), `POST /sources` (propose), `POST /sources/{id}/approve\|reject\|disable\|reopen` `{"reason"}`, `POST /onboard` `{"url","publisher","dry_run":true}` |
| changes | `GET /changes?severity=major&rule=price_spike&since=2026-12-01` (rule `graph_fact` = new verified graph facts), `GET /change-rules` |
| watches | `GET /watch-templates`, `GET /watches`, `POST /watches` `{"name","template":"afrr-po","overrides":{"price_above":400}}`, `PATCH /watches/{id}`, `POST /watches/{id}/disable` |
| feed | `GET /feed?unread=true` (each item includes its sources with URL + dates), `POST /feed/{id}/read`, `POST /feed/read-all` |
| digests | `GET /digests`, `GET /digests/{id}` (Markdown in `markdown`), `POST /digests` `{"watch_id":1,"period":"daily"}` (LLM) |
| agent | `POST /ask` `{"question"}` (LLM; `answer_markdown`, `sentences`, `removed`, `sources`, `verified`, `cost_usd`), `GET /usage` |
| graph | `GET /graph/entities?search=&kind=`, `GET /graph/entity/{id}` (other names, merges, every line with quote + link + dates + verdict), `GET /graph/neighbourhood?entity=CREG&depth=2&as_of=&products=aFRR` (`nodes` + `edges`: what a graph viewer loads), `GET /graph/rejected` (audit) |
| resolver | `GET /graph/resolver/queue`, `POST /graph/resolver/queue/{id}/accept` or `/reject` `{"reason"}` (approvers), `GET /graph/resolver/merges`, `POST /graph/resolver/merges/{id}/undo` `{"reason"}` (approvers) |

**Every sentence comes with its sources and both checks** (Domen, 2026-12-05: "verification and links … need to be combined"). `POST /ask`, `POST /digests` and `GET /digests/{id}` return:

```json
{
  "answer_markdown": "The highest imbalance price on 3 December 2026 was 780.8 EUR/MWh, at 14:15. [Elia ods134 · imbalance_price 780.8 EUR/MWh · 03 Dec 14:15 UTC · published 05 Dec](https://opendata.elia.be/...) ✓ verified",
  "sentences": [
    {
      "text": "The highest imbalance price on 3 December 2026 was 780.8 EUR/MWh, at 14:15 [claim:617].",
      "section": null,
      "citations": [
        {"type": "claim", "id": 617, "publisher": "Elia ods134", "metric": "imbalance_price", "value": "780.8 EUR/MWh",
         "label": "Elia ods134 · imbalance_price 780.8 EUR/MWh · 03 Dec 14:15 UTC · published 05 Dec",
         "url": "https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods134/records?where=...",
         "happened_at": "2026-12-03T14:15:00+00:00", "published_at": "2026-12-05T05:11:38+00:00",
         "learned_at": "2026-12-05T10:02:18+00:00"}
      ],
      "code_check": {"ok": true},
      "verification": {"verdict": "supported", "reason": "Evidence gives 780.8 EUR/MWh at 2026-12-03 14:15 UTC.",
                       "model": "openai/gpt-5-mini"}
    }
  ],
  "removed": [
    {"text": "The lowest price was 696 EUR/MWh.", "removed_by": "verifier",
     "reason": "verifier: not supported: 696 is rank 5 of the highest, not the lowest"}
  ]
}
```

How to show it:
- **Citation types.** `type` is `claim` (one data value), `source` (a whole data fetch, used for averages) or `doc` (a CREG or ACER publication; it also has a `title`). Show `label` as the link text and `url` as the link target.
- **The mark.** Use `verification.verdict`:
  - `supported` → ✓ verified
  - `partly` → ◐ partly supported. This only appears in a digest's interpretation sections, which drop only `not_supported`.
  - `null` → ⚠ not verified (the verifier was off or failed)
  - A sentence with no citations and no verification (e.g. "I don't know") needs no mark.
- **Digests.** `section` is `headline` or `interpretation`, and the digest's `markdown` is already rendered this way.
- **The audit trail.** `removed` lists what the checks took out. Show it behind a "removed by the checks" toggle. Digests also print it at the bottom of `markdown` and keep it in `GET /digests/{id}` (migration `17_digest_sentences.sql`).

**Errors to handle:**
- `401`: not logged in.
- `403`: not allowed. The `detail` text comes straight from the database rule, e.g. "bram (role proposer) may not approve sources: that needs an approver". Show it to the user.
- `422`: bad input, e.g. a watch on an unapproved source.
- `429`: the daily LLM budget was reached.

**Example (fetch):**

```js
const { token } = await (await fetch("http://localhost:8000/login", {method: "POST",
  headers: {"Content-Type": "application/json"}, body: JSON.stringify({username: "ana"})})).json();
const feed = await (await fetch("http://localhost:8000/feed", {headers: {Authorization: `Bearer ${token}`}})).json();
```

**Check that everything works:** `python scripts/api_smoke.py` (16 flows; add `--llm` to also test `/digests` and `/ask`, about $0.0005).

Security notes:
- The API logs in to Postgres as `market_api` (migration `13_api_role.sql`), which can read approved views only and delete nothing.
- Roles, four-eyes and append-only rules are enforced by database triggers, so neither the API nor a UI bug can bypass them.
- Secrets (`API_DB_PASSWORD`, `API_TOKEN_SECRET`) are created by `scripts\set_api_password.ps1` into `.env`.

## Parked (2026-12-05, Domen: focus on the other agents first)

**Source 12 (EC Energy news)** is left `proposed`, untouched. Domen chose to add the EC press corner (`ec.europa.eu`), but its pages are a JavaScript app with an empty HTML body. The text comes from a public JSON API that robots.txt allows: `ec.europa.eu/commission/presscorner/api/documents?reference=IP/26/2614&language=en`. A small presscorner adapter in the RSS collector is needed first; otherwise those items would be stored empty.

**Planned: sources that need API keys** (design only, not built):
1. Key vault: a `secrets` table, encrypted with Fernet and a master key that only the collector container gets.
   - A separate collector DB login; `market_agent` can't see the table.
   - Only admins add or rotate keys. Changes go to an append-only `secrets_log` (who and when, never the value).
   - Keys are added with `vault set <name>` at a hidden prompt, never in chat.
   - A source config refers to a key only by name.
2. Auth types: api_key in a header, api_key in the query, bearer now; basic and oauth2 client_credentials later.
3. A generic `api_json` collector driven by the mapping config that onboarding already drafts, then an XML variant for ENTSO-E.
4. `onboard --secret <name>` tests with the key and reports only its name.

Test plan without the ENTSO-E token: Elia ods086 (no key), then a local fake API that only accepts a dummy key.


## Showcase: four categories and a summary (Domen, 2026-12-06)

Domen's choice: not all 14 agents, but the information **clearly split and simply shown**. Everything the agents found is one kind of card, in five tabs.

| Tab | Agent | What a card shows | Sources |
|---|---|---|---|
| Market | Markets agent | unusual / volatile days, the latest daily statistics, monthly prices | Elia Open Data (live); World Bank Pink Sheet (proposed) |
| Regulation | Topics agent | upcoming deadlines and consultations, decisions | CREG, ACER, European Commission |
| Companies | Companies agent | verified positions with a quote, stance changes | company pages and regulator documents |
| Infrastructure | Procurement agent (TED) | open tenders with deadlines, awards with winners, value only as stated | TED (proposed) |
| Summary | all | the most important cards of the 4 tabs, plus "what this may mean for Elia" (estimate) | the cards it cites |

A card: `{id, category, kind, title, headline, trend, text, sources[{publisher, url, published_at}], happened_at, status, severity, tags, ask_prompt, ref}`. `status` is `verified` (from checked data), `estimate` (a model's interpretation, never a fact) or `unconfirmed`. `ask_prompt` is a ready question for Ask. `mine=true` keeps only the cards about the user's watches. See `docs/dashboard-brief-9.md`.

**World Bank Pink Sheet** (`collector/collector/datasets.py`, migration 31). A generic XLSX/CSV collector driven by a declarative mapping (sheet, header row, unit row, period column, columns to predicates). Plain code, no model. The file's folder changes every month, so the collector finds the current link on the World Bank page. If a column name or unit changes, the run stops instead of storing wrong numbers. Monthly series: natural gas Europe, LNG Japan, natural gas US, coal Australia and South Africa, Brent. `market_monthly_stats` gives the change vs the month before and vs a year before, and the 12-month range. Monthly flags: unusually high / low month (against the 24 months before) and big move (20% or more vs the month before). Dry run: `docker compose run --rm collector dataset dry-run 40` (nothing is stored).

**TED procurement** (`collector/collector/ted.py`, migration 32). TED Search API v3 (public, no key). Two searches: Elia group buyers (Elia, 50Hertz; TED's name search is fuzzy, so code keeps only real Elia / 50Hertz buyers) and grid equipment in BE/DE (CPV 31170000 transformers, 31320000 power distribution cables, 31214000 switchgear, 45232220 substations, 45231400 power line works). Each notice is a document (Ask can search and cite it) plus a `procurement_notices` row: buyer, title, CPV, value as stated (0 and 1 are "not stated"), deadline, winner, award date, link. Alerts: `procurement_deadline` (an open tender closes in 14 days) and `procurement_award` (an Elia group award). Watch template `grid-procurement`. Dry run: `docker compose run --rm collector ted dry-run 42`.

**What this may mean for Elia** (`agent/agent/estimate.py`, migration 33). One gpt-5-nano call per digest (or `POST /intel/estimate`). Code stores it only if it cites cards it was given, uses careful words (may / could / might) and adds no number that is not in those cards. It is shown as "estimate, not a fact" with the cards it rests on. `ESTIMATE=off` switches it off.

Self-checks: `agent.selftest_estimate` (16), `collector.selftest_datasets` (14), `collector.selftest_ted` (13), `collector.selftest_markets` (17).

## Roadmap: the 14-agent plan (Domen's spec, 2026-12-06)

| Agent in the spec | Here | State |
|---|---|---|
| Market Intelligence | Markets agent (Elia data; World Bank monthly prices) | built |
| Regulatory | Topics agent (deadlines, consultations, decisions) | built |
| Competitor / Company | Companies agent (positions, stance changes) | built |
| Infrastructure & procurement | TED agent | built; source 42 approved |
| Validation | verifier (gpt-5-mini) + code checks (citations, extremes, numbers) | built |
| Knowledge Graph | graph + resolver | built |
| Reporting & Recommendation | Reporting agent: numbered weekly / monthly editions from verified cards and Strategic Impact items, recommendation register with status history, blind spots, Markdown export (`docs/reporting.md`); plus the briefer (digests) | built (2026-12-08); $0 |
| Energy: outages | Outages agent (Elia ods202/ods203; ENTSO-E slot) | built; source 46 approved |
| Energy: generation mix | Grid mix agent (ENTSO-E A75 per fuel; shares, low-carbon, residual load) | built (2026-12-07); source 76 approved (2026-12-08) |
| Demand | Grid mix agent (ENTSO-E A65 actual load and day-ahead forecast; peak, forecast error) | built (2026-12-07); source 76 approved (2026-12-08) |
| Technology (storage, hydrogen, HVDC) | Technology agent (7 technologies as topics; verified signals from news and regulator documents) | built (2026-12-07) |
| Financial (company results, ratings) | Financial agent (verified facts with value, period and quote; reads company releases and their PDFs) | built (2026-12-07); its first source (72, Elia investor newsroom) approved (2026-12-08) |
| Geopolitical | Geopolitical agent (6 themes as topics: gas supply, sanctions and trade, critical materials, infrastructure security, conflicts, EU energy security; verified events, measures, agreements, supply figures and risks) | built (2026-12-08); coverage grows with dedicated policy / geopolitics sources |
| News | News agent (stories, rule-based ranking for Elia with reasons, verified one-line briefs) | built (2026-12-07) |
| Business impact & risk | Strategic Impact Intelligence (business areas, cross-source patterns, risks / opportunities, checked recommendations, executive briefing; `docs/strategic-impact.md`) | built (2026-12-08) |


## Outages agent: who is offline, how many MW, from when to when (Domen, 2026-12-06)

REMIT unavailability messages, parsed by code (`collector/collector/outages.py`, migration 34). No model: MW, start, end, planned/forced and status are copied from the publisher's own fields.

**Sources (checked 2026-12-06)** are listed in `outage_feeds`:

| Feed | State | Why |
|---|---|---|
| Elia ods202: unavailability of technical units (generation above 100 MW) | proposed, source 46 | Elia Open Data Licence (to be confirmed by the approver). Elia's robots.txt asks bots to stay off `/api/`; as for ods134, the config holds the documented-API reason for the approver to accept |
| Elia ods203: unavailability of 380/220 kV grid components | proposed, same source 46 | same as ods202 |
| ENTSO-E Transparency: unavailability of generation / production / transmission (BE, FR, NL, DE) | waiting for token | missing credential (ENTSO-E API token in the vault) |
| Nord Pool UMM API | not used | reads without a key, but the website terms forbid automatic extraction and republishing, and the API terms could not be read |
| EEX Transparency (UMM) | not used | no free API or download (paid subscription); the disclaimer needs written approval to distribute |

**Data**: `outage_events` has one row per message version (append-only). `current_outages` is the latest version of each message, with `state` active / updated / cancelled.

**Links**:
- Company timeline: an outage is linked only when a known company's full name is in the unit name. Elia does not publish owners, so most units stay unlinked.
- Market flags: a forced outage of 100 MW or more in BE or a neighbour that was active on the flagged day is added to the flag's context as "same day; context only, not a cause".

**Alerts**:
- `outage_new`: a new forced outage of 100 MW or more in BE, FR, NL, DE or LU. Notable; major from 500 MW.
- `outage_update`: the end moves later, or the MW changes by 50 or more.
- There is a new topic `outages` and a watch template `outages`.

**Show and ask**:
- `GET /outages?zone=&active=&unplanned=&at=`.
- An Outages tab in `/intel/cards`.
- Ask route `outage` with the tool `outages_active`; answers cite `[source:ID]`.
- See `docs/dashboard-brief-10.md`.

**Dry run** (nothing stored, robots.txt respected): `docker compose run --rm collector outages dry-run 46 --file /app/collector/fixtures/elia_outages_sample.json --at 2026-12-06T16:00:00+00:00`. It reads six real Elia records saved on 6 Dec. A live dry run runs only after approval.

**Tests**:
- `collector.selftest_outages`: 22 checks.
- Eval questions `outage-1..3`: skipped until source 46 has approved data.

## Technology agent: what changes on the grid, from technology news (Domen, 2026-12-07)

Migration `37_technology.sql`, `agent/agent/technology.py`. Step 1e of `scripts
un_daily.ps1` (`technology run`).

- **Technologies are topics** under a new parent `technology`: `storage`, `hydrogen`, `offshore_hvdc`, `solar`,
  `electrification` (EVs, charging, heat pumps), `grid_tech` (DLR, grid-forming, digital twins), `nuclear`. The Topics
  agent's rules place documents ($0): the title names the technology, or the text names it 3 times (EN/FR/DE/NL words).
  It reads every approved document source (news feeds included) except TED, which the Procurement agent owns.
- **Site templates are cut out first.** News pages repeat their menus on every article (pv magazine lists "heat pumps"
  and "hydrogen" in its menu). Any run of 8 words found in 60% or more of one publisher's documents is template. It is
  removed before rules count words or a model reads the text. Without this, every pv magazine page counted as
  hydrogen and heat pumps.
- **Signals** (`tech_signals`, append-only): gpt-5-nano reads each technology document once and proposes up to 4
  signals: milestone, capacity, cost, policy or innovation, each with an exact quote. Code then checks:
  1. the quote is in the text;
  2. the technology is named in the quote or the document title (the one named in the quote wins);
  3. the quote or title touches the power system (`GRID_TERMS`: MW/GW, grid, capacity, tender, energy storage,
     TSO ... in EN/FR/DE/NL). A car's kW, an app feature or sales figures do not pass;
  4. a number in the signal's title is in the quote.

  A value, date or project name that is not written as such is **dropped**, never converted or computed. The signal
  stays without it.
  Job, webinar and podcast posts are skipped before any model call. gpt-5-mini then checks the meaning of the fact
  (not our labels). **Regions** (BE, NL, FR, DE, LU, GB, EU) are set by code from country words in the quote and title.
- **Versions**: `technology.py VERSION` names the reading. A new version reads every document again, and
  `approved_tech_signals` shows only the latest version's reading (nothing is deleted).
- **Alerts**: `tech_signal` (documents of the last 30 days). Notable when about Belgium, or a milestone / policy in a
  neighbour or the EU; otherwise info. Watch template `technology`; watches can follow `topic_keys` such as `hydrogen`.
- **Show and ask**:
  - Technology tab in `/intel/cards`, also part of the Summary.
  - `GET /technology` (per technology: documents, signals, signals about BE, latest).
  - `GET /technology/signals?tech=batteries&region=BE&kind=capacity&since=` (everyday words work: batteries, BESS, H2,
    PV, EVs, offshore, SMR).
  - Ask route `technology` with the tool `technology_signals` (cites `[doc:ID]`).
  - The Agents page shows it as "Technology agent".
- **First run (7 Dec)**: 99 documents about a technology. 95 were read: 339 signals proposed, 260 refused by code (120
  off-topic, 58 technology not named, 55 quote not in the text, 30 number not in the quote), 5 refused by the verifier,
  69 visible. Cost $0.050, about $0.0005 per document (two thirds of it is the verifier).
- **Limits**:
  - gpt-5-nano picks different signals from run to run: a figure can be missing although its sentence is in the
    document (search_documents still finds it).
  - `kind` is the model's label and is not verified (the fact is).
  - Nuclear and grid technology have few sources so far.

```powershell
docker compose run --rm agent technology run                     # classify ($0) + signals; --no-llm = rules only
docker compose run --rm agent technology overview
docker compose run --rm agent technology list hydrogen --region BE
docker compose run --rm --entrypoint python agent -m agent.selftest_technology   # 47 checks, $0
```

## Reporting & Recommendation agent: the weekly report and what was done with each recommendation (Domen, 2026-12-08)

Migration `48_reports.sql`, `agent/agent/report.py`, `api/api/report_routes.py`, web **Research → Reports**. Step 7 of
`scripts\run_daily.ps1` (`report build --period week --if-due`). No model, $0. Details: `docs/reporting.md`.

- **Editions** (`reports`, append-only): per area the period's verified cards (best first, with sources), top
  developments, what is coming up in the next 30 days, the latest Strategic Impact risks and opportunities, the
  recommendations, and blind spots (failing / stale / proposed sources, empty areas). JSON for the app, Markdown to
  export or send (`report send --to ana --channel teams`).
- **Recommendation register**: each checked Strategic Impact action gets a stable key; people mark it accepted, in
  progress, done or dismissed (a reason is required), append-only with who and when. An action the latest run no
  longer holds shows as "no longer supported", never deleted.
- **Connected**: the Strategic impact header links to the report, and its suggestions carry their status badge.
  The register is synced every day in step 7, and the Agents page lists the agent.
- **First edition (8 Dec)**: 313 verified cards in 8 areas, 12 dates coming up, 3 risks, 3 opportunities,
  20 recommendations, 13 blind spots. Self-test 18/18; API smoke 71/71.

## Geopolitical agent: world events that reach the grid (Domen, 2026-12-08)

Migration `45_geopolitics.sql`, `agent/agent/geopolitics.py`. Step 1e2 of `scripts\run_daily.ps1` (`geopolitics run`).
Built on the Technology agent's machinery (same template stripping, number / date / quote checks, verifier).

- **Themes are topics** under a new parent `geopolitics`: `gas_supply` (Russian gas phase-out, LNG, pipelines, storage
  levels), `sanctions_trade` (sanctions packages, trade tariffs, CBAM, export controls), `supply_chain` (critical raw
  materials, rare earths, dependence on China, equipment shortages), `infrastructure_security` (sabotage, subsea
  cables, cyber attacks, hybrid threats), `conflict` (Ukraine, Middle East, Red Sea, Hormuz), `energy_security`
  (security of supply, REPowerEU, North Sea and UK/Norway cooperation). Rules place documents ($0), EN/FR/DE/NL words.
  Ambiguous words are left out on purpose: plain "tariff" (CREG network tariffs), French "sanction" (a fine),
  "price cap", "stockage de gaz" (domestic tariff decisions) and plain "supply chain".
- **Today's rules decide what is read.** `document_topics` is append-only, so a row placed by an older keyword list
  stays; `signals` re-applies the current rules ($0) and pays only for documents they still place.
- **Signals** (`geo_signals`, append-only): gpt-5-nano reads each theme document once and proposes up to 4:
  `event` (attack, sabotage, supply cut), `measure` (sanction, tariff, ban, emergency rule), `agreement` (deal between
  countries / the EU), `supply` (import share, volume, storage level), `risk` (an official warning). Code checks:
  quote in the text; numbers in the title are in the quote; value and date written in the quote (else dropped, never
  converted); theme named in the quote or title; the quote or title touches energy (`ENERGY_TERMS`). Then gpt-5-mini
  checks the meaning. The model is told never to name people.
- **Countries are set by code** from the quote and title: BE, NL, FR, DE, LU, GB, EU (Technology agent's list) plus the
  outside actors NO, RU, UA, CN, US (as a word, so "us" is not the US), QA, MIDEAST.
- **Why it matters to a TSO** is one fixed sentence per theme (`WHY`), shown next to the signals and labelled as a fixed
  note, never a model's reading of an event.
- **Severity (code)**: major = an infrastructure-security event naming Belgium; notable = names Belgium, or an event /
  measure about the EU or a neighbour, or an infrastructure-security event / risk in Europe; else info.
- **Alerts**: `geo_signal` (documents of the last 30 days). Watch template `geopolitics`; watches can follow
  `topic_keys` such as `gas_supply`.
- **Show and ask**:
  - Geopolitics tab in `/intel/cards` (each card carries `ref.why_it_matters`), also part of the Summary.
  - `GET /geopolitics` (per theme: documents, signals, signals about BE, latest, why).
  - `GET /geopolitics/signals?theme=LNG&region=RU&kind=measure&since=` (everyday words work: LNG, sanctions,
    tariffs, rare earths, sabotage, cyber, Ukraine, Red Sea, REPowerEU). Each row has its severity.
  - Document wiki pages list the document's geopolitical signals.
  - Ask route `geopolitics` with the tool `geopolitical_signals` (cites `[doc:ID]`). When the model's optional
    kind / country filter finds nothing, the tool drops those filters and keeps the theme.
  - Web: Areas > Geopolitics (`/areas/geopolitics`): themes with bars, the fixed note, kind and country filters.
    The Agents page shows it as "Geopolitical agent".
- **First run (8 Dec)**: 23 documents placed by the rules and read. 71 signals proposed, 43 refused by code (22 no
  energy link, 10 quote not in the text, 7 theme not named, 2 bad, 2 duplicates), 2 refused by the verifier,
  26 visible. Cost $0.014, about $0.0006 per document.
- **Sources (8 Dec)**: besides the energy trade news, regulators and the EC, three feeds for this agent, checked by the
  Onboarding agent and approved by Domen (`scripts/propose_geopolitics_sources.sql`): LNG Prime (78, LNG supply and
  shipping), Industrial Cyber (79, grid / OT cybersecurity), OilPrice.com (80, energy geopolitics). Checked and not
  taken: Council of the EU and MINING.COM (403), Offshore Energy (429), ENTSOG (feed lists static pages), NATO / ENISA /
  IEA / EEAS / Energy Community (no working feed), The Record, Carbon Brief, Bruegel (off-subject).
- **v2 (8 Dec, with the new feeds)**: 51 documents read, 156 proposed, 102 refused by code (46 no energy link or LNG
  as a ship fuel, 25 theme not named, 23 quote not in the text, 8 bad), 9 by the verifier, 45 visible (21 gas supply,
  including the 8 Dec Hormuz strike on a Qatari LNG carrier). $0.029.
- **v3 code checks (8 Dec, after review)**: infrastructure security must name energy infrastructure (grid, cable,
  pipeline, substation, control systems ...); a `supply` figure needs a number in the quote (a year alone is not one)
  and may not be a forecast or opinion; page breadcrumbs and reporting-indicator definitions are refused. `recheck`
  applies them to visible signals at $0: a failing signal is superseded by a correction row in the same reading
  (append-only). 11 of 45 superseded (6 about the LG Energy Solution cyber attack on a battery maker, 3 indicator
  definitions from one consultation, 2 supply items without a figure): **34 visible**. Runs in the daily step.
- **Limits**:
  - Critical materials and sanctions still have few sources: no working feed from the Council, IEA or a minerals site.
  - gpt-5-nano picks different signals from run to run (conflict had 5 signals in v1, 2 in v2).
  - `kind` is the model's label and is not verified (the fact is). An analyst's forecast can pass as `supply`.

```powershell
docker compose run --rm agent geopolitics run                      # classify ($0) + signals; --no-llm = rules only
docker compose run --rm agent geopolitics overview
docker compose run --rm agent geopolitics list gas_supply --region RU
docker compose run --rm agent geopolitics recheck                  # today's code checks on visible signals, $0
docker compose run --rm --entrypoint python agent -m agent.selftest_geopolitics   # 51 checks, $0
```

## News agent: the week's top stories for Elia (Domen, 2026-12-07)

**Why:** 17 approved feeds give about 80 articles a week. Most are not about Elia's world (car launches, foreign
solar parks), and one event often arrives several times, from several outlets and in several languages. A colleague
wants the 10 that matter, each said once, in one line they can trust.

**How** (`agent/agent/news.py`, migration 42):
1. **Articles:** approved documents of the last 7 days (TED and data excluded), read without the site template.
2. **Stories ($0):** the local embedding model reads the title + the first 120 words. Two articles are one story at
   similarity ≥ 0.93, or ≥ 0.89 when the publishers differ. Measured on real articles:
   - The same event across outlets and languages scored 0.94–0.95 (LG Energy Solution's cyberattack: electrive,
     pv magazine, pv magazine Deutschland).
   - Different stories from one outlet scored up to 0.91 (National Grid's two announcements).
   - Averaging whole-article chunks did **not** work: site menus made every pv magazine article 98% alike.
3. **Ranking ($0, rules, each point with its reason, stored and shown):**
   - +4 names Belgium / Elia / CREG; +2 a neighbour; +1 an EU institution (not the word "Europe").
   - +2 per tracked company (never the publisher itself).
   - +1 per grid topic tagged by the Topics agent.
   - +1 grid terms in the title (EV charging alone does not count).
   - +1 regulator or EU publisher; +1 per extra publisher.
   - −3 consumer product news.
   - Regions and companies count only in the title and the first 150 words, because footers and "also read" lists
     name countries the story is not about.
4. **Brief (LLM, top 10 by rank, once per lead article and agent version):** gpt-5-nano writes a headline and one
   "what happened" sentence with an exact quote. It names roles, never people ("the EU Energy Commissioner").
   - **Code checks:**
     - the quote is in the article (one retry when it is not);
     - every number is written in the article;
     - every oddly cased word (a name such as "TenneT") is in the article. This caught "OF GEm" for Ofgem, which
       the verifier had let through.
   - **Then the verifier.** It refused, for example, a claim that a Zeevonk financing package included Vattenfall.
   - A story shows its brief only when the **newest** brief for its lead article was verified; otherwise it shows
     its title only.

**Where it shows:**
- `GET /news`
- `GET /intel/cards?category=news` (Top news): notable when Belgium or a tracked company is named.
- The `news_story` change rule (score ≥ 6, once per lead article) and the watch template `news`.
- The Ask tool `news_stories` (router intent "news").
- The Agents page ("News agent").
- Daily step `1g news`.
- Self-test: `selftest_news` (31 checks, $0).

**First run (7 Dec):**
- 78 articles became 75 stories (the LG cyberattack, and the JRC agrivoltaics study with pv magazine's report of
  it, were merged).
- Top: the EU Energy Commissioner in Belgium; the CREG consultation on the interconnection tariff methodology;
  German grid-connection value for storage; Ofgem's 16 long-duration storage projects (7.65 GW); Statkraft's PPA for
  Norfolk Vanguard East.
- 8 of the top 10 have a verified brief.
- About $0.0007 per story. All tuning runs together cost $0.03.

**Found and fixed along the way, for all agents:**
- Chunks overlap by up to 150 characters. The Topics, Technology, Financial and News agents glued them back
  together with the overlap repeated, so a quote copied across a seam carried the repeat.
- `citations.join_chunks` now removes the overlap. The audit found one visible Technology signal with such a quote
  (document 250). It was withdrawn with a correction row; nothing was deleted.

**Known limits:**
- "tariffs" in a trade story (Brexit and EVs) counts as a grid term.
- Ranks are rules, not judgement: a Belgian minister's visit can outrank a 7.65 GW storage decision in Britain.
- Only 17 feeds, and none from Elia itself yet.

## Grid mix agent: what produced Belgium's power, and how much was used (Domen, 2026-12-07)

**Why:** what Belgium's power comes from changes Elia's day. Low wind with high gas means a different grid from a
sunny, windy day. How well demand was forecast shows up in balancing. The Markets agent already flags unusual days
per series; this agent adds the **mix** and **demand** across series.

**Source:** `scripts/propose_generation_sources.sql`, source 76, **proposed**; Domen approves it, four-eyes. It
reuses the ENTSO-E adapter (`collector/collector/entsoe.py`), and the token is never stored.
- A75/A16: actual generation per fuel for Belgium. **Hourly** for BE.
- A65/A16: actual total load, quarter-hourly.
- A65/A01: day-ahead load forecast, quarter-hourly.
- Pumping and battery charging arrive as consumption (`outBiddingZone`) and are kept apart, never counted as
  generation. For this the adapter now also reads the bidding-zone fields (an additive change).
- Pumped storage only has points in the hours it ran.

**What is computed** (migration 41, SQL views, so alerts, cards, Ask and the API show the same numbers; plain code,
no model, $0):
- `grid_mix_daily`: per UTC day and fuel, energy (mean MW × hours covered) and mean / max MW.
- `grid_day`: per UTC day:
  - load (MWh, peak and when, minimum)
  - day-ahead forecast error: the mean absolute % and the bias
  - renewable share: wind, solar, biomass, hydro run-of-river
  - low-carbon share: renewable + nuclear
  - fossil share: gas, coal, oil
  - residual load: hourly load − wind − solar
  - `gen_minus_load_mwh`: an **estimate** of the net position, never presented as a measured flow
  - `complete`: at least 90 quarter-hours of load and 22 hours of nuclear
- Waste, "other", pumped storage and batteries count in total generation, but in none of the three groups.

**Where it shows:**
- `GET /grid-mix?days=7`
- `GET /intel/cards?category=gridmix`: one card per complete day. Notable when the forecast missed by 5% or more,
  major from 10%.
- The `grid_mix` change rule:
  - the renewable share at its highest or lowest of the last 30 complete days (needs 7 earlier days);
  - a forecast miss of 5% or more.
- The watch template `grid_mix`, which also includes the Markets agent's `market_anomaly` for these series. An
  unusual nuclear or wind day is flagged there for free.
- The Ask tool `generation_mix` (router intent "gridmix").
- `python -m agent gridmix [DAY] [--days N]`.
- **No new daily step:** the collect step fetches the source, the Markets agent judges the series, and detect raises
  the alerts.

**Tested before approval, nothing stored:**
- The dry run gives 458 values for 6 Dec.
- `agent/agent/fixtures/entsoe_be_3days.json` holds 3 real days (4–6 Dec, 1,372 values), fetched by the adapter's
  own code.
- `selftest_gridmix` (36 checks) rebuilds the views as temporary views over that fixture. It checks every number
  against an independent Python computation: energy per fuel, shares adding up to 100%, renewable / low-carbon, load
  and peak, forecast error, residual peak, pumping not counted, incomplete days, the Ask tool, routing and cards.
- On 6 Dec Belgium was 30.1% low-carbon: gas 61.8%, nuclear 26%. The load peaked at 10,937 MW, and the day-ahead
  forecast was off by 2.69% on average.
- The alert rule was run on the same fixture. At 5% it gives no alert (the forecast was 2.5–2.7% off); with a test
  threshold of 2%, it gave the two expected alerts.

**Known limits:**
- Days are UTC days, like the rest of the Markets data, not Belgian local days.
- Cross-border flows are not collected yet, so the net position is only an estimate.
- No installed capacity yet (A68), so there are no "% of capacity" figures.
- It is not on the Agents page yet; the Markets agent is not either. Its work shows as the collector and detector
  runs.

## Financial agent: company results, guidance and capital moves (Domen, 2026-12-07)

**Why:** a grid operator's results, its guidance and its capital increases change what it can build. The same is true
for its neighbours and suppliers. A colleague wants the figure, the period and the sentence it comes from, not a
summary that might mix up revenue and EBITDA.

**What it reads:**
- Every approved document from a company's own financial source (`config.kind = 'press_release'`).
- Any other approved document whose text, without the site's template, names financial terms at least 3 times
  (revenue, EBITDA, net profit, capex, dividend, capital increase, bond, rating; EN/FR/DE/NL).
- TED is excluded. The selection is rules only, $0.

**First source: the Elia Group investor newsroom** (`scripts/propose_financial_sources.sql`, source 72, **proposed**;
Domen approves it, four-eyes).
- The newsroom pages are short; the full text is in the release's PDF.
- The collector therefore got a generic option for `page_listing`: `follow_pdf` (a part of the PDF link, here
  `_en.pdf`). It fetches that PDF through the same domain fence, robots.txt check and pacing, and adds its text
  (layout mode, at most 60 pages / 60,000 characters) to the document.
- Not proposed:
  - www.eliagroup.eu and tennet.eu answer 403 to the collector.
  - EIB's terms forbid publishing and derivative works.
  - Fluxys, Amprion and 50Hertz have no RSS feed; they can be added as page listings later.

**A fact** (`fin_facts`, append-only; visible in `approved_fin_facts`):
- company, as written; linked to a tracked company when one of its names is in it ("Elia Group" → Elia)
- metric, from a fixed list of 15 (revenue, ebitda, ebit, net_profit, capex, investment_programme, rab, net_debt,
  dividend, capital_increase, bond_issue, loan, credit_rating, acquisition, regulated_return)
- status: reported | guidance | plan | transaction
- the value exactly as written, with its unit (€1.625 billion = 1.625 `EUR billion`; never converted), or a rating
  or range as text
- the period as written (FY2026, Q3 2026, 2027–2031)
- a title and the exact quote

**Code checks, before any model judges the meaning.** A fact is refused when:
1. the quote is not in the document;
2. the value, its currency and its scale are not written in the quote (1.7 billion is not 1,700 million; yuan
   labelled as EUR is refused);
3. a range has an end that is not written in the quote;
4. a revenue / profit / capex fact has no number;
5. a year of the period, or its Q3 / H1 / nine months marker, is not in the quote or the document title;
6. the company is named neither in the quote nor in the document title;
7. a number in the fact's title is in neither the quote nor the document title.

Then the verifier (gpt-5-mini) checks the meaning: the metric, the status and the period count as claims.
Each document is read once per agent version (`financials v1 doc N` in the cost log).

**Results so far:**
- **Approved news:** 3 documents qualified (NIO, LG Energy Solution, Ormat). Their 6 proposed facts were all refused
  by code; for example, NIO's yuan figures were labelled EUR. Nothing wrong became visible.
- **Dry run on 2 real Elia Group releases** (saved in `agent/agent/fixtures/`, nothing stored), all verified:
  - Q3 2026 statement: capex guidance of about €1.7 billion (Belgium) and €4.8 billion (Germany) for 2026; the
    €6.5bn 2026 investment programme; the Tarchon acquisition.
  - Bookbuilding release: about €39 billion capex over 2027–2031.
- **Refused in the dry run:**
  - The net profit guidance, as a range the first version could not check. Fixed: the code now keeps a range written
    around the value, and sets "expects" / "guidance" quotes to status guidance. It is now verified as a range of
    €730–760 million, guidance for 2026.
  - A "RAB to double" claim without a number.
  - Two quotes the model shortened.
- **Cost:** about $0.0002 to $0.0015 per document.

**Where it shows:**
- `GET /financials?company=&metric=&status=` (facts plus the state of the financial sources)
- `GET /intel/cards?category=financial`: severity is **major** for a tracked company's guidance, capital increase,
  bond or rating, **notable** for other facts of a tracked company, **info** otherwise.
- The `financial_fact` change rule (documents published in the last 45 days), the watch template `financials`, and
  the Ask tool `company_financials` (router intent "financial").
- The Agents page shows it as "Financial agent".
- Daily step `1f financials`.
- Self-test: `docker compose run --rm --entrypoint python agent -m agent.selftest_financials` (31 checks, $0).
- Dry run on a saved text: `python -m agent financials dry-run FILE --publisher ... --title ...`.

**Known limits:**
- Until source 72 is approved, the tab is empty: financial facts in general news are rare, and most of them are
  refused by code.
- The small extraction model sometimes shortens a quote, and the code then refuses the fact. Ratings (S&P BBB) were
  missed once for that reason.
- Facts are not compared across periods yet; there is no "revenue up 12%" computed by the system, by design.

## Grid Intel: the market data engine (Domen, 2026-12-07)

Grid Intel (`grid-intel/`, by Vid) collects the market data: 95 series (Elia, Energy-Charts, ENTSO-E, regelleistung.net), millions of points, its own anomaly rules, and on top of them Laya and the specialist agents (see below). Its code lives in this repo under `grid-intel/` (a git subtree of VidKalisnik/grid-intel, with its history). It runs as four extra services in our compose file, and our side reads it only through its API.

Working on Grid Intel: edit `grid-intel/` here and commit as usual. To bring in commits made in Vid's own repo, or send ours back:

```powershell
git remote add gridintel https://github.com/VidKalisnik/grid-intel.git   # once
git subtree pull --prefix=grid-intel gridintel main
git subtree push --prefix=grid-intel gridintel <branch>                  # then open a PR there
```

| Service | What it is |
|---|---|
| `gi-db` | its Postgres 16, on `127.0.0.1:5434`, volume `grid-intel_pgdata` (the one its own project created, so no new backfill) |
| `gi-api` | its FastAPI. On our network it is `gridintel-api:8000`; on its own network `api` (its nginx expects that name) |
| `gi-collector` | its collectors (live polling, backfill, events) |
| `gi-web` | its web UI on http://localhost:8080, used for deep links from our alerts |

Setup, once: create `grid-intel/.env` (its `grid-intel/docs/SETUP.md`; never committed), and set `GI_POSTGRES_PASSWORD` in our `.env` to its `POSTGRES_PASSWORD`. Then `docker compose up -d --build` starts both.

How its data reaches our agents (`collector/collector/gridintel.py`, migration `36_gridintel.sql`):
- One registry source (id 52), `scripts/propose_gridintel_source.sql`, approved by Domen on 2026-12-07. Its config lists the 82 series we take: every Grid Intel series except the ones our Elia ods134 source owns (imbalance price, system imbalance, MIP, MDP), the 1-minute series, and the duplicate ENTSO-E BE price. 34 are quarter-hour (BE load, wind, solar, generation per fuel, flows, alpha, ACE, day-ahead prices BE/NL/FR/DE-LU), 45 hourly (unavailable capacity per zone and fuel, NL/FR/DE-LU generation per fuel) and 3 in 4-hour blocks (FCR auctions). Adding a series changes the config, so the source needs a new approval.
- Each run re-reads the last 14 complete days plus today as quarter-hour claims. Only new or revised values are stored. Every claim keeps Grid Intel's series id, its quality flag and the **original** source and licence, so a citation reads "Grid Intel <- Elia Open Data ods134".
- The series become `market_series` rows (provider `gridintel`, frequency `quarter_hour`, `hour` or `four_hour`). The Markets agent judges a day once it is complete (90 of 96 quarter-hours, 22 of 24 hours, 6 of 6 blocks).
- Ask: the tools take any active series as `predicate` (gi_* ids), and the system prompt lists them under METRICS (read once at start: restart the api after a new series goes live). Citations link to the same request through Grid Intel's web UI (http://localhost:8080/api/...). `latest_values` returns the 4 Elia imbalance metrics unless asked for others. `LLM_MAX_STEPS` is 6 (was 4), so a three-country comparison fits.
- Grid Intel's anomaly events of the last 30 days become `gridintel_event` claims. The change rule `gridintel_event` turns serious ones into notable alerts and critical ones into major alerts, with a link to the event page in Grid Intel. Imbalance price and system imbalance events are skipped, because our own ods134 rules (`price_spike`, `imbalance_extreme`) already alert on them. Watches that follow live price events got the new rule.
- Imbalance price, system imbalance, MIP and MDP still come from our own Elia ods134 source.

```powershell
docker compose run --rm collector gridintel catalogue 52    # Grid Intel's series, and which ones we track
docker compose run --rm collector gridintel dry-run 52      # what a run would store (works while proposed)
docker compose run --rm collector registry approve 52 --as ana --reason "..."   # the approver, not the proposer
docker compose run --rm collector collect 52                # or: scripts\run_daily.ps1 (collect all)
```

### Grid Intel's specialist agents: Laya triage, agents explain (Vid, 2026-12-08; wired in 2026-12-09)

Grid Intel finds unusual changes in about 100 series with 15 statistical techniques ("about 1 in N days"). For each
colleague, **Laya** (a small local decision model, `convaiinnovations/laya` with heads fitted on Claude's labels)
decides whether a change story matters and which **specialist agents** (Gemini) look at it. The agents read evidence
(decomposition, change points, drivers, outages, news) and a **lead agent** concludes: what happened, likely causes with
a confidence, what is not explained, what to watch. Every number they write is checked against the evidence. News
goes the same way: Laya classifies each item and decides whether the agents check if it already shows in the data.
Details: `grid-intel/README.md` and `grid-intel/docs/NOTIFICATIONS.md`; admin pages on http://localhost:8080/admin
(Pipeline, Laya, Agents).

How their conclusions reach us:
- Grid Intel serves the finished ones at `GET /api/investigations` (one per change or news item, latest first).
- Registry source **`grid_intel_agents`** (`scripts/propose_gridintel_agents_source.sql`, entered as proposed, id 87
  here; needs a second person's approval) stores each conclusion as a **`gridintel_analysis`** claim. Only conclusions
  whose numbers all passed Grid Intel's check are taken (`require_checks_ok`). Qualifiers keep the headline, what
  happened, causes with confidence, what is not explained, what to watch, the agents, the model, and a link that
  opens the story in Grid Intel's Pipeline page (`?story=<id>`, `?view=news&item=<id>`).
- Change rule **`gridintel_analysis`** (migration `50_gridintel_agents.sql`): a conclusion about a change rarer than
  about 1 in 30 days, or a news item whose effect is visible or expected, becomes a notable alert (medium confidence
  or more). Watches that follow `gridintel_event` got it too. The dashboard lists them as "unusual changes explained by
  Grid Intel's agents".
- Ask tool **`gridintel_analyses`** (intent `analysis`; also picked for "why" questions about market data): the
  answer says "Grid Intel's agents conclude ..." and cites the claim. These are model-written explanations, never
  presented as measurements.

Needs: `GEMINI_API_KEY` in `grid-intel/.env`. Laya's own server (`grid-intel/training/laya/serve_laya.py`, port
8765, Apple Silicon) is optional: without it the rarity rules triage and the agents still run. Agents start only
for colleagues with a Grid Intel profile (onboarding on http://localhost:8080).

```powershell
docker compose run --rm collector gridintel dry-run 87      # what a run would store
docker compose run --rm --entrypoint python collector -m collector.selftest_gridintel_agents   # $0, no network
```

Energy news feeds that Grid Intel follows are also our own sources now (`scripts/propose_news_feeds.sql`, approved 2026-12-07): pv magazine (EN, DE, FR), Clean Energy Wire, electrive. Energy-Storage.news is disabled: it answers 403 to automated readers, including its robots.txt. Still proposed: regelleistung.net (source 30): Domen proposed it, so someone else must approve it (four-eyes); its FCR prices already come through Grid Intel.

## Market world sources (Domen's source list, 2026-12-07)

Every candidate was checked before it was proposed: the feed or API answers, robots.txt allows our user agent, and the article pages open.

**Collected (approved):** Energy Monitor, WindEurope, Energy Storage Europe (EASE), EU DSO Entity, CWaPE, JRC, Coreso, GIGA Storage (`scripts/propose_market_world_feeds.sql`).

**Proposed, waiting for a licence decision** (`scripts/propose_json_series_sources.sql`, adapter `collector/collector/json_series.py`, migration `38_json_series.sql`; dry run: `python -m collector jsonseries dry-run <id>`):
- 67 JAO Publication Tool: Core flow-based net positions (BE/FR/NL/DE, per quarter-hour) and min/max net positions (BE/FR, hourly). No key. Reuse terms to confirm.
- 68 Elexon BMRS: GB system price and net imbalance volume (half-hourly). No key. Elexon data licence to confirm.
- 69 Open-Meteo: temperature, solar radiation and wind in Brussels and on the Belgian North Sea (hourly). Free for non-commercial use only, and its robots.txt disallows all automated readers, even on the API; the config holds a robots exemption reason that only takes effect if the approver accepts it.

`json_series` is generic: any public JSON API with time series (a list of records, or parallel lists like Open-Meteo) becomes a source with config only. Frequencies: quarter_hour, half_hour, hour (per endpoint).

**Not taken: they answer 403 to automated readers** (we do not work around it): Euractiv, reNEWS, Eurelectric, IRENA, TenneT website, elia.be / eliagroup.eu, Energy-Storage.news, Flexcity. **Paywalled or terms forbid reuse:** Montel, Reuters, Enerdata.

**Needs a key or account (Domen):** TenneT API (imbalance, reserves, merit order), RTE data portal (OAuth app), Fingrid (API key).

**Needs a page collector (no RSS):** ENTSO-E and ACER consultations, CREG consultations, Elia market rules, SolarPower Europe, IEA, Amprion, 50Hertz, Fluvius, VNR, BRUGEL, Next Kraftwerke, Yuso, Storm. www.entsoe.eu also refused our TLS connection (SSL error) on 2026-12-07. EUR-Lex: its OJ L feed is all EU legislation; it needs an energy-only search first.

## Consultations: CREG and ACER, with deadline and status (Domen, 2026-12-07)

`collector/collector/consultations.py` (adapter `consultations`), migration `39_consultations.sql`, sources 70 (CREG, French list: the English one is empty) and 71 (ACER, codes from 2023 on), `scripts/propose_consultation_sources.sql`.
- Each consultation page is a document (kind `consultation`) whose text starts with a header: code, status, opening date, deadline, policy area. Search, the Topics and Companies agents and Ask see it.
- `consultations` holds the current status and deadline per consultation (`approved_consultations` for the agent). First run: CREG 60 (3 open), ACER 34 (1 open).
- Alerts: `consultation_open` (a new open consultation) and `consultation_deadline` (closing within 14 days, counted in calendar days). Watches that follow `new_document` or `topic_deadline` got both rules.
- Ask: tool `consultations` (status, publisher, keyword, deadline_from), intent `consultation` in the router. Dates come back as "08 December 2026", the same form as the document header, so the citation check finds them.

### Connected end to end (Domen, 2026-12-07)
- **Organisations:** EASE, WindEurope, EU DSO Entity (positions), Coreso, GIGA Storage (news) and CWaPE (public body) are company bubbles, with their feeds linked as their own sources (`scripts/link_org_sources.sql`). The Companies agent reads those feeds as the organisation's own positions.
- **Agents that read documents:** the Topics agent, the graph and the Companies agent's "reported by" pass now read the regulators *and* these associations (`PUBLISHERS` in `graph.py` / `topics.py`, `MENTION_PUBLISHERS` in `positions.py`; the trade press is "reported by" only).
- **API:** `GET /consultations` (status, publisher, q).
- **Cards:** the Regulation category starts with consultations (open ones by deadline).
- **Web:** Wiki → **Consultations** tab. The Markets tab names the providers (Grid Intel, JAO ...).
- Regenerating the web types on Windows: `npx openapi-typescript http://localhost:8000/openapi.json -o src/lib/api/schema.d.ts` (`npm run gen:api` uses a shell default that cmd does not expand).
- `scripts\run_daily.ps1` needs no change: `collect all` covers every approved source, and the agents read whatever the lists above allow.

## Balancing data from the publishers themselves (Domen, 2026-12-07)

Rule: every number comes from a real, verifiable publisher; each value keeps the query URL, publisher and licence.
- **ENTSO-E adapter** `collector/collector/entsoe.py` (`python -m collector entsoe dry-run <id>`), source 74 (approved):
  aFRR up / down and mFRR balancing energy prices for BE, NL, FR, DE (German common aFRR price, TenneT DE area) and AT,
  `scripts/propose_balancing_sources.sql`. The token comes from `TRANSPARENCY_ENTSOE_API_KEY` (compose passes it as
  `ENTSOE_TOKEN`), is sent with each request and never stored: the stored URL is the query without it.
  - aFRR prices are published every 4 seconds; stored as the time-weighted quarter-hour mean, and each claim says so
    (`qualifiers.method`).
  - mFRR: ENTSO-E publishes the same value for up and down, so it is stored once per country.
  - Germany has no A84 data under the German LFC block or Amprion; the three other German TSOs publish one common price.
- **Elia ods132 (activated aFRR / mFRR volumes) and ods154 (available balancing volumes)**: source 75, *proposed*,
  **not collectable**: Elia's robots.txt disallows `/api/` (and `/explore/dataset/*/download`) for all user agents, and
  robots.txt is not bypassed (Domen, 2026-12-08). Note: approved sources 5 (ods134) and 46 (ods202/203) read the same
  `/api/` path under a recorded exemption; whether they keep it is Domen's decision.
  - **Permitted alternative for the available volumes (ods154)**: source 77, *proposed*,
    `scripts/propose_entsoe_balancing_bids.sql`: the same data as Elia publishes it on the ENTSO-E Transparency Platform,
    aggregated balancing energy bids (A24, processType A51 aFRR / A47 mFRR, BE control area), offered MW up and down per
    quarter-hour. `web-api.tp.entsoe.eu` has no robots.txt; documented token API as source 74. Dry run 2026-12-08:
    4 series x 96 values per day.
  - **Activated volumes (ods132)**: no permitted machine source yet. ENTSO-E rejects documentType A83 for BE (tested).
    Options: ask Elia for written permission for `/api/`, or use the CSV exports a person downloads by hand.
- **API** `GET /markets/compare?market=day_ahead|afrr_up|afrr_down|mfrr|net_position`: per UTC day, each country's
  daily mean / min / max of the same published series, and Belgium minus the neighbours' mean (not for net positions).
  **Web**: Wiki → **BE vs neighbours**.
- **Alert panel**: "At the same time": published values from the alert's quarter-hour (neighbours' day-ahead prices,
  BE net position, aFRR / mFRR prices, wind, load), outages active then, other alerts that day, each with its claim id.
  Labelled as context, not a cause.
- Ask: the new series are metrics as soon as they are active; the router knows aFRR, mFRR, balancing, PICASSO, MARI.

## Stakeholder matrix (Domen, 2026-12-07)
- **API** `GET /positions/matrix?include_neutral=false&topic=`: organisation × topic → the stance stated most often
  (supports / asks for / concerned / opposes), with every position behind it: statement, exact quote, source link, own
  publication or "reported by". Neutral statements are hidden by default (many are filler such as "does not state a
  stance").
- **Web**: Wiki → **Stakeholders**: the matrix (click a cell for its quotes) and the positions list below it.
- Fed by the Companies agent (`positions extract all --mentions`, daily step 3c) from the organisations' own feeds
  (`scripts/link_org_sources.sql`) and from regulators / press that report positions. First run: 29 positions, 6
  organisations (18 non-neutral).
- `agent/agent/brief.py`: alerts without a source (e.g. `source_health`) no longer crash the digest step.

### Cleanup and consultations (Domen, 2026-12-08)
- **One column per meaning** (`db/init/43_matrix_consultations.sql`): positions keep the model's wording ("Tariffs",
  "Network tariffs", "Storage" ...) and stay append-only; `position_topic_key(key, wording)` maps each to ONE Topics key
  by code (wording = topic name or keyword, else the agent's key, else a keyword inside the wording, else other), view
  `matrix_positions`. New topic **Cybersecurity** (parent network codes). The matrix now reads
  `approved_company_positions` (superseded positions hidden). Each cell lists the wordings it merged.
- **94 consultation pages** (`python -m agent positions consultations [--estimate]`, daily step 3d):
  1. respondents, by code ($0): the page's own list ("Commentaires reçus (6): Elia, Febeg ..."); 4 pages list names,
     32 respondents, matched to graph organisations when read. Shown as dashed "Responded" cells: the answers are
     separate files we do not collect, so **no stance is inferred**.
  2. the regulator's own proposal: one call per page version (not per chunk; ACER's repeated news sidebar cut),
     quote check + verifier. Estimate before the run: <= $0.10, ~345k tokens; actual: $0.078, 57 verified CREG / ACER
     positions. A per-chunk pass would have been 391 calls.
  3. other organisations acting in the text: the existing mention path (code picks sentences; $0 where none).
- `python -m agent.selftest_matrix`: respondent parser and merge rules (15 cases), $0.


## Strategic Impact Intelligence (Domen, 2026-12-08)

What the verified intelligence could mean for a TSO like Elia. Full description: `docs/strategic-impact.md`.
- **Agent** `agent/agent/strategy.py` (`python -m agent strategy run [--estimate]`, daily step 6): reads the intel
  cards (no new data, no separate graph); named rules map each card to 8 business areas (CAPEX / OPEX, procurement and
  supply chain, regulatory compliance, infrastructure development, grid capacity, project delivery, financing, energy
  security); code groups cards across agents and publishers (same topic, same organisation, unusual market days,
  same day as an outage) and rates each item risk / opportunity / watch with severity, confidence and horizon and
  the reasons; the top items get a short narrative from the small model, checked by code (cites the cards, no new
  numbers, cautious words, actions start with a verb and cite a card) and cached per evidence set.
- **Labels everywhere**: verified fact (cards) / inferred (rules) / assumption (generic TSO functions) / prediction
  (checked model text). No euro exposure is estimated; nothing about Elia's internal operations is assumed.
- **Data** `db/init/44_strategy.sql`; **API** `GET /strategy/overview`, `/strategy/items`, `/strategy/items/{id}`,
  `/strategy/briefing`; **Web** Today → **Strategic impact** (dashboard, executive briefing, item pages with the
  evidence and source explorer and knowledge-graph facts).
- First run (2026-12-08): 183 cards → 17 items (3 risks, 7 opportunities, 7 watch), 12 narratives, $0.002.
- Tests: `python -m agent.selftest_strategy` (27 checks incl. a live build), web `src/lib/domain/strategy.test.ts`.
