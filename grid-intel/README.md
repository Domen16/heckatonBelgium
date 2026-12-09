# Grid Intel

A data platform for the Belgian power market, built for Challenge 1 (market intelligence) of the Elia AI hackathon, 9–11 Dec 2026.

Grid Intel collects public market and grid data, both history and near real-time. It stores everything in Postgres, flags anomalies with plain rules, and lets you inspect all of it in a web UI. Every value keeps its source, licence and timestamp.

On top sits an AI layer (see [docs/AI-PLAN.md](docs/AI-PLAN.md)):

- **Analysts and news scout:** specialist analysts (code) turn each event into numbered, sourced facts, and a news scout ranks the related news.
- **Writer and verifier:** an LLM writes the briefing, and a verifier drops any sentence whose numbers do not match its sources.
- **Chat:** a chat assistant answers questions with read-only tools and cites every figure.
- **Local classifier:** a small model fine-tuned with LoRA on Claude's labels and colleagues' corrections tags news by importance and product. Training is in [training/](training/README.md).
- **Laya:** [convaiinnovations/laya](https://huggingface.co/convaiinnovations/laya), a local decision model with heads fitted on Claude's and colleagues' labels, decides per colleague which change stories to send and which specialist agents look ([training/README.md](training/README.md#laya)). It also classifies every new news item (about power? topic, timing, importance, region, which data it could move) and decides whether the agents check the data for its effect and who is told ([docs/NOTIFICATIONS.md](docs/NOTIFICATIONS.md#8-news-through-laya-backendappainews_layapy)).

Without any API key the app still runs facts-only.

> Hackathon prototype. This is not an official Elia product. All data is public.

## Quick start

The full guide, with which keys to add, where to get them and how the data arrives, is [docs/SETUP.md](docs/SETUP.md).

```bash
cp .env.example .env              # set POSTGRES_PASSWORD; keys are optional (see docs/SETUP.md)
docker compose up -d --build
open http://localhost:8080
```

On first start:

- Live data appears within about a minute.
- The historical backfill (default: from 1 Jan 2024) runs in the background. It fetches the newest months first, takes 15–30 minutes, and resumes after a restart.
- The **Sources** page shows its progress.

```bash
docker compose logs -f collector  # watch the collectors
docker compose down               # stop (data is kept in the pgdata volume)
docker compose down -v            # stop and delete all data
```

## What's inside

```
                  ┌────────────────────── docker compose ───────────────────────┐
 Elia Open Data ─►│                                                              │
 Energy-Charts  ─►│  collector ──► Postgres 16 ◄── api (FastAPI) ◄── web (nginx) │──► http://localhost:8080
 regelleistung  ─►│  (APScheduler)   (db)          /api/*            React + uPlot│
 RSS feeds      ─►│                                                              │
 ENTSO-E (opt.) ─►│                                                              │
                  └──────────────────────────────────────────────────────────────┘
```

| Service | What it does |
|---|---|
| `db` | Postgres 16. Published on `127.0.0.1:5433` only, so you can use psql or DBeaver. |
| `collector` | Fetch jobs: live polling, history backfill, news, anomaly rules, change detectors, personal inboxes. Every run is logged to `collector_runs`. |
| `api` | Read-only JSON API at `/api/*`. Interactive docs are at `http://localhost:8080/api/docs` (proxied). |
| `web` | React frontend served by nginx, which also proxies `/api`. |

### Frontend pages

The app has a left sidebar (a drawer on phones), light and dark themes, and one icon set. A first visit with no profile
opens the welcome screen. See `docs/FRONTEND.md` for the design rules and the chat features.

- **Welcome** (`/welcome`): "What do you work on?" The colleague describes their role in a few sentences (or picks an example). One click later they review the suggested setup (`/me?onboarding=1`) and land on their dashboard. "Explore without a profile" skips this.
- **Home** (`/`): the colleague's own dashboard.
  - a greeting and an "ask anything" bar with suggested questions built from their setup
  - stat tiles for the graphs they follow: value, change over 24 h, sparkline, "beyond your level" when an alert level is crossed
  - trend charts (24 h, 7 days, 30 days) with their alert levels as dashed lines
  - their inbox, news ranked for them, and serious events on the rules they follow
  - without a profile: a general market view and an invitation to personalise
- **Ask** (`/ask`, `/ask/{conversation}`): the assistant.
  - Conversations are kept per profile: a list grouped by day, with search, rename, pin and delete.
  - Answers stream their progress ("Analysing imbalance price, 1 to 5 Dec") while the tools run.
  - Answers are Markdown: bold, lists, tables, LaTeX formulas (KaTeX) and flowcharts (mermaid, loaded on demand).
  - The assistant draws charts from the database: line, bar (per hour, day, week, month or weekday, including "hours below a level"), scatter with Pearson r and a fitted line, histogram with percentiles, and the average daily profile. Each chart has its source and a table view.
  - Citations are numbered pills with the source on hover; source chips under the answer; "How I got this" lists the tool calls; a line shows whether every figure has a source.
- **Live market** (`/market`):
  - tiles: imbalance price, 1-minute system imbalance, load, wind, solar, day-ahead price
  - 24-hour charts with forecasts ahead
  - latest events and news
  - tiles refresh every 30 s
- **Explorer**: any series over any time range, with shareable URLs.
  - Long ranges are bucketed: the chart shows averages with the min–max range shaded, so spikes stay visible.
  - Table view, and CSV download of the raw values. "Moves with": graphs that move together with the selected ones.
- **Events**: anomaly episodes with rule, start, end, peak and severity. Each event page shows:
  - the data around the event
  - the briefing: the written text with its verification result (when an LLM is configured), the analysts' facts with sources, and ranked related news with votes
- **Outages** (`/outages`, needs `ENTSOE_TOKEN`): power plants reported unavailable (REMIT) in Belgium, France, the Netherlands and Germany-Luxembourg.
  - per country: capacity unavailable now, the unplanned part, long outages (construction, closure) and the largest fuel
  - hourly unavailable capacity, the last 30 days and the next 60 (planned outages as reported today)
  - every outage now, coming up (30 days) or ended (14 days): unit, fuel, MW, planned or unplanned, start, end, stated reason
- **News**: every collected news item, filterable by source and scope, with search, labels per item (importance and products), a "My focus" filter and "Ranked for me" (the last 14 days ranked for the profile, the same story in other languages shown once).
- **Inbox** (`/inbox`): personal alerts, each with "why you see this" and Useful / Not for me:
  - changes in the graphs the colleague follows (see `docs/NOTIFICATIONS.md`), with a chart, the rarity ("about 1 in 45 days"), what changed at the same time on connected graphs, power plants unavailable in those days, news from those days, the specialist agents' analysis (Laya's verdict, the lead's conclusion, each agent's findings and the evidence charts they read), and "Ask why", which hands the change to the chat agent;
  - graphs crossing the colleague's levels;
  - serious or critical events of the rules they follow;
  - news that fits their setup.
- **My setup** (`/me`): edit everything the onboarding suggested, including how often to hear about changes (with a 30-day preview) and which detectors to use; see `docs/PERSONALISATION.md`.
- **Admin** (`/admin`):
  - **Change detectors:** how notifications are decided, the live calibration check, every finding with its chart, and "Run now".
  - **Pipeline:** every change story and every news item end to end: what triggered it, the card sent to Laya, what Laya said, the agents it called, what each wrote, and the full response.
  - **Laya:** rules / shadow / live for change stories and off / shadow / live for news, how Laya compares with the rules, Claude and colleagues, and the label queue (important or not, which agents should look).
  - **Agents:** the built-in specialist agents and the ones colleagues add.
  - **News labels:** the label queue for colleagues (disagreements first), agreement between the local model, Claude and colleagues, and training-data downloads.
  - **Data sources:** collector job health, backfill progress, series catalogue (coverage, source, licence), news feed status, database stats.

## Data collected

| Topic | Series ids | Source | Update | Licence |
|---|---|---|---|---|
| Imbalance price, system imbalance, ACE, MIP/MDP, alpha (15 min) | `be.imbalance.*` | Elia [ods134](https://opendata.elia.be/explore/dataset/ods134/) (history), [ods162](https://opendata.elia.be/explore/dataset/ods162/) (live), [ods047](https://opendata.elia.be/explore/dataset/ods047/) (before 22 May 2024) | 3 min | Elia Open Data Licence |
| System imbalance, ACE, aFRR and IGCC volumes (1 min) | `be.imbalance.*_1m`, `be.balancing.*` | Elia [ods169](https://opendata.elia.be/explore/dataset/ods169/) (current day only; history builds up while the collector runs) | 1 min | Elia Open Data Licence |
| Total load: measured, most recent and day-ahead forecasts | `be.load.*` | Elia ods001 / ods002 | 3 min | Elia Open Data Licence |
| Wind: total, offshore, onshore, forecasts, capacity | `be.wind.*` | Elia ods031 / ods086, summed server-side; a total is only stored when every region reported | 3 min | Elia Open Data Licence |
| Solar: measured (upscaled), forecasts, capacity | `be.solar.*` | Elia ods032 (to 25 Oct 2026) / ods209 / ods210 | 3 min | Elia Open Data Licence |
| Generation by fuel | `be.gen.<fuel>` | Elia ods201 (published D+1) | 30 min | Elia Open Data Licence |
| Cross-border physical flows | `be.flow.<country>` | Elia ods026 / ods160 | 3 min | Elia Open Data Licence |
| Day-ahead prices: BE, NL, FR, DE-LU | `<zone>.price.da` | [Energy-Charts API](https://api.energy-charts.info) | 30 min | CC BY 4.0, Bundesnetzagentur \| SMARD.de |
| Day-ahead price BE, cross-check | `be.price.da_entsoe` | ENTSO-E Transparency Platform A44 (only if `ENTSOE_TOKEN` is set). Not watched by the change detectors, since it is the same number as `be.price.da`. | 1 h | ENTSO-E terms |
| Power plant outages (REMIT): unit, fuel, MW unavailable, planned or unplanned, start, end, reason | `outages` table | ENTSO-E A80, unavailability of production and generation units, for `OUTAGE_ZONES` (only with `ENTSOE_TOKEN`). New and changed reports every 15 min; history over the last 400 days and the next 60, loaded in the background | 15 min | ENTSO-E terms |
| Unavailable capacity per zone (hourly): all units, unplanned, nuclear, gas, coal and lignite, hydro | `<zone>.outage.<kind>` | computed from the outage reports; each unit counts once per hour | 15 min | ENTSO-E terms |
| Neighbours' generation per fuel (hourly): nuclear, gas, hard coal, lignite, wind, solar, hydro, biomass, total | `<zone>.gen.<fuel>` (`fr`, `nl`, `de-lu`) | ENTSO-E A75, actual generation per production type, for `GEN_ZONES`; history from `BACKFILL_START` | 30 min | ENTSO-E terms |
| FCR capacity auction: BE price, BE demand, cross-border price | `fcr.*` | [regelleistung.net](https://www.regelleistung.net) tender results | 2 h | public tender results |
| News | `news_items` table | RSS/Atom: ACER, EC press corner, Energy-Storage.news, pv magazine (EN/DE/FR), Clean Energy Wire, electrive, VRT NWS, tagesschau; plus Elia's `open-data-news` dataset | 15 min | each publisher's terms; we store title, link, date and a short summary |

**Collection rules:**

- Every request carries an honest User-Agent.
- Sites that block automated clients are not collected and not worked around. These include elia.be, eliagroup.eu, EPEX SPOT and Euractiv.
- No personal data is stored.
- Simulated datasets (ods211, ods212) are excluded.

## Anomaly rules (no AI)

Consecutive flagged intervals merge into one event with a start, end, peak and severity. Recent data is re-checked every 5 minutes, all history every hour. When Elia revises live data, events update, or are removed if they no longer apply. Thresholds are set in `.env`.

| Rule | Fires when | Default |
|---|---|---|
| `imbalance_price_extreme` | \|imbalance price\| ≥ X | 500 €/MWh |
| `system_imbalance_large` | \|system imbalance\| ≥ X | 800 MW |
| `da_price_negative` | BE day-ahead price < 0 | – |
| `da_price_high` | BE day-ahead price ≥ X | 400 €/MWh |
| `da_price_jump` | BE day-ahead price ≥ k × median of the previous 30 days | 2.5× |
| `wind_forecast_miss` | \|measured − day-ahead forecast\| ≥ X | 1,000 MW |
| `solar_forecast_miss` | \|measured − day-ahead forecast\| ≥ X | 1,500 MW |
| `load_forecast_miss` | \|measured − day-ahead forecast\| ≥ X | 1,000 MW |
| `fcr_price_jump` | BE FCR price ≥ k × median of the previous 30 days | 2.5× |
| `forced_outage` | capacity unavailable in Belgium through unplanned outages ≥ X (needs `ENTSOE_TOKEN`) | 400 MW |

## Changes: statistics detect, Laya triages, agents explain

**Detect (no AI).** Every 15 minutes, fifteen statistical techniques check about 100 graphs, the wind, solar and
load forecast errors, the price spreads between Belgium and its neighbours, and one group of graphs per role:
- level shift, lasting step (change point), steady trend (Theil–Sen, Mann–Kendall);
- wider swings, daily cycle changed, different spread of values (Wasserstein), more extreme hours;
- outside the usual range for the time of week, unusual daily pattern, long-time high or low;
- persistence changed (autocorrelation);
- a broken link between two graphs, a price apart from its fundamentals (regression), price coupling changed;
- an unusual combination of a role's graphs (Mahalanobis).

Each change is ranked against the graph's own last 13 months, so every finding carries one comparable number: "about
1 in N days". A live check on 180 days shows how often each technique fires against that promise.

**Triage (Laya).** Per colleague, the changes that pass their rarity setting are grouped into stories. Laya, a small
local model, reads one card per story (the change, the colleague's role, graphs and thumbs, outages, news) and
decides: is it important? which specialist agents should look? which statistics and plots does each one get? It runs
in shadow mode by default: the rules decide and Laya's answers are stored and compared.

**Explain (agents).** Seven built-in specialist agents, plus any a colleague adds in Admin → Agents, read the evidence
Laya chose (ACF and PACF, MSTL decomposition, PELT change points, distributions, drivers, outages, news…), can ask for
more, and interpret it with citations. A lead agent concludes: what happened, likely causes with a confidence, what
is not explained, what to watch. Every number they write is checked against the evidence.

**Learn.** Claude labels Laya's cards as a teacher; colleagues' labels (Admin → Laya) and thumbs on alerts make it
personal. Laya's heads are fitted on those labels on the Mac (`training/README.md#laya`).

Why it is built this way, every technique, the calibration table and the measurements: `docs/NOTIFICATIONS.md`.

## API

| Endpoint | Returns |
|---|---|
| `GET /api/series` | catalogue with coverage (rows, first and last timestamp), source and licence |
| `GET /api/latest?ids=a,b` | latest value at or before now per series |
| `GET /api/observations?ids=a,b&start=ISO&end=ISO&max_points=3000` | time series, bucketed (avg, min, max) when the range is long |
| `GET /api/observations.csv?ids=…&start=…&end=…` | raw rows as CSV |
| `GET /api/events?rule=&severity=&limit=` | anomaly events, counts per rule, rule definitions |
| `GET /api/events/{id}` | one event, plus the news published from 24 h before it to 12 h after |
| `GET /api/news?scope=&source=&q=&before=` | news items, newest first |
| `GET /api/status` | collector jobs, backfill state, database size |
| `GET /api/events/{id}/briefing` | analysts' facts, ranked news, written text and verifier report (latest, or facts-only) |
| `POST /api/events/{id}/briefing` | write a new briefing now (LLM) |
| `POST /api/chat` | `{messages: [{role, content}], profile_id?, conversation_id?}` → answer, cited sources, charts, tool steps, checks. With a profile the turn is kept in a conversation (a new one if none is given) and earlier turns come from the server. |
| `POST /api/chat/stream` | the same as server-sent events: `start` (conversation id and title), one `step` per tool call, then `done` with the result |
| `GET /api/profiles/{id}/conversations`, `GET`/`PATCH`/`DELETE …/conversations/{conversation_id}` | a profile's conversations; one with its turns; rename or pin; delete |
| `GET /api/chat/logs` | recent questions and answers |
| `POST /api/feedback` | `{kind: news\|event_news\|briefing\|chat, target_id, rating: 1\|-1}` |
| `GET /api/review/queue`, `POST /api/review/{news_id}` | labelling queue; store a colleague's label |
| `GET /api/ai/status`, `GET /api/ai/stats` | LLM / classifier configuration; label agreement and dataset sizes |
| `GET /api/ai/training-data?split=train\|valid\|test\|dpo` | JSONL for `mlx_lm.lora` / DPO |
| `GET /api/options` | everything a profile can follow, sensitivity targets, forecast pairs |
| `POST /api/profiles/suggest` | `{description}` → suggested items (track / maybe, with reasons and origin), alert levels with backtests |
| `POST /api/profiles`, `GET`/`PUT`/`DELETE /api/profiles/{id}` | create, read, update, delete a profile (delete removes its alerts, conversations and embedding) |
| `POST /api/watches/backtest` | `{series_id, op, level}` → how often it would have fired in 90 days; `{…, sensitivity}` → a suggested level |
| `GET /api/profiles/{id}/alerts`, `POST …/alerts/read`, `POST …/alerts/{alert_id}/rating` | the inbox, mark read, rate |
| `GET /api/profiles/{id}/news?days=14` | news ranked for the profile, with reasons and same-story grouping |
| `GET /api/series/{id}/links` | graphs that move together with this one |
| `GET /api/findings?days=14&detector=&min_every=7&q=` | changes found by the detectors, with counts per detector and the last run |
| `POST /api/findings/preview` | `{series, maybe, muted}` → how many change alerts each sensitivity would have sent in 30 days, with examples |
| `POST /api/findings/scan` | run the detectors now, then route to every profile |
| `GET /api/findings/calibration` | how often each detector fired over 180 days against what its rarity promises (cached 6 h) |
| `GET /api/profiles/{id}/alerts/{alert_id}/investigation`, `POST …/investigate` | the agents' latest investigation of an alert (Laya's plan, agents, conclusion, evidence, checks); start a new one |
| `GET /api/evidence/products` | the evidence products agents can get |
| `GET /api/investigations?since=&limit=` | finished investigations, one per change or news item (latest), with the lead's conclusion and whether its numbers passed the check; read by market-radar (`collector/collector/gridintel.py`) |
| `GET`/`POST /api/agents`, `PUT`/`DELETE /api/agents/{id}` | specialist agents (built-in ones can be edited or switched off, not deleted) |
| `GET /api/laya`, `POST /api/laya/mode` | Laya's status, statistics and system prompt; switch rules / shadow / live |
| `POST /api/laya/news-mode` | Laya on news: off / shadow / live |
| `GET /api/pipeline?show=`, `GET /api/pipeline/{id}`, `POST …/rerun`, `POST …/investigate` | change stories end to end (Admin → Pipeline) |
| `GET /api/pipeline/news?show=`, `GET /api/pipeline/news/{id}`, `POST …/rerun`, `POST …/investigate` | news items through Laya end to end: classification, decision, agents, response |
| `GET /api/laya/decisions?queue=1`, `GET /api/laya/decisions/{id}` | decisions, with the label queue first; one with its card and raw answer |
| `POST /api/laya/decisions/{id}/label`, `POST …/retry` | a colleague's label; ask Laya again |
| `GET /api/ai/training-data?split=&task=news\|laya\|all` | training data for the local model |

Timestamps are UTC (ISO 8601). Each observation is stamped with the start of its interval. The UI shows Brussels time.

## Database

```bash
source .env && psql "postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@localhost:$DB_PORT/$POSTGRES_DB"
```

| Table | Contents |
|---|---|
| `series` | one row per series: name, unit, category, source, licence |
| `observations` | `(series_id, ts)` primary key, `value`, `quality` (Validated / NotValidated / DataIssue), `fetched_at`. Revised values overwrite earlier ones. |
| `news_items` | source, url, title, summary, language, scope, published_at |
| `events` | anomaly episodes |
| `collector_runs` | one row per job run; kept for 14 days |
| `sync_state` | backfill cursors |
| `news_labels` | one label per news item and labeller (`claude`, `local`, `human`) |
| `feedback` | 👍/👎 on news, event news, briefings and chat answers |
| `briefings` | facts, matched news, written text and verifier report per event |
| `chat_logs` | every question with its answer, sources, tool calls, charts and checks |
| `conversations` | chat conversations per profile (title, pinned); deleted with the profile, and their turns with them |
| `profiles`, `profile_items`, `watches` | a colleague's role title, description and setup; what they follow; their alert levels (no names or contact details) |
| `findings` | changes found by the detectors, shared by all profiles: detector, graph or pair, days, rarity, text and chart |
| `alerts` | the personal inbox; a change alert links to its finding and carries its context (grouped changes, same-time changes, news) |
| `embeddings` | Gemini text embeddings of news, the options catalogue and profiles |
| `series_links` | pairs of graphs that move together, recomputed daily |
| `laya_decisions` | Laya's (or the rules') answer per story and profile: card, raw answer, important, score, agents and evidence, the rules' answer |
| `laya_labels` | labels for those decisions from `claude`, `human` and `thumb` |
| `news_decisions` | Laya's classification of each news item: about power, topic, timing, importance, region, data it could move, check the data, roles to tell, the agents' plan, every answer |
| `news_laya_labels` | labels for Laya's news questions, per item and labeller |
| `agents` | specialist agents: name, specialty, categories, built in or added, on or off |
| `investigations` | one agents' run per alert: evidence, each agent's findings, the lead's conclusion, sources, number checks |
| `outages` | power plant outage reports (ENTSO-E A80): one row per report and generation unit, the newest revision kept. Plants only, no personal data. |

Example query: the 20 most expensive quarter-hours of 2026.

```sql
SELECT ts AT TIME ZONE 'Europe/Brussels' AS local_time, value, quality
FROM observations WHERE series_id = 'be.imbalance.price' AND ts >= '2026-01-01'
ORDER BY value DESC LIMIT 20;
```

## Configuration (`.env`)

| Variable | Default | |
|---|---|---|
| `BACKFILL_START` | `2024-01-01` | how far back the history goes (Elia data reaches back to 2015) |
| `FCR_BACKFILL_DAYS` | `90` | FCR results need one request per day |
| `PRICE_ZONES` | `BE,NL,FR,DE-LU` | Energy-Charts bidding zones |
| `ENTSOE_TOKEN` | empty | enables the ENTSO-E collectors: outages, neighbours' generation, BE price cross-check |
| `OUTAGE_ZONES`, `GEN_ZONES` | `BE,FR,NL,DE-LU`, `FR,NL,DE-LU` | zones for outages and for generation per fuel |
| `OUTAGE_BACKFILL_DAYS`, `OUTAGE_LONG_DAYS` | `400`, `180` | how far back outage history goes; outages longer than this are "long" (construction, closure) |
| `ANOMALY_FORCED_OUTAGE_MW` | `400` | the `forced_outage` rule: serious at 2×, critical at 3.5× |
| `ANOMALY_*` | see above | rule thresholds |
| `WEB_PORT`, `DB_PORT` | `8080`, `5433` | host ports |
| `LLM_PROVIDER` | `auto` | `gemini`, `anthropic` or `none`. `auto` uses Gemini if its key is set, else Claude. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | empty, `gemini-3.8-flash` | Use a key from a Cloud project **with billing**: Gemini's terms allow only paid services for apps used in the EEA. |
| `GEMINI_FALLBACK_MODELS`, `GEMINI_TIMEOUT_S` | `gemini-3.1-flash-lite`, `30` | Tried in order when the first model is overloaded (503/504), out of quota (429) or slow. A failing model is skipped for a while (longer after each failure). The last model gets twice the timeout. |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | empty, `claude-opus-5-5` | chat and briefing alternative; also the teacher that labels news (`LABEL_MODEL`) |
| `LLM_MAX_CALLS_PER_MIN`, `BRIEFING_LLM_PER_HOUR` | `10`, `6` | spending guards |
| `CLASSIFIER_URL`, `CLASSIFIER_MODEL` | empty, `llama3.1:latest` | local classifier (Ollama or `mlx_lm.server`), e.g. `http://host.docker.internal:11434/v1` |
| `LAYA_API`, `LAYA_URL`, `LAYA_MODEL`, `LAYA_MODE` | `laya`, `http://host.docker.internal:8765/v1`, `laya-fitted`, `shadow` | Laya's server (`training/laya/serve_laya.py`; `LAYA_API=openai` for a generative model); `rules`, `shadow` or `live` (also in Admin → Laya) |
| `LAYA_AGENT_P` | `0.5` | how sure Laya must be to send a specialist |
| `LAYA_NEWS_MODE`, `LAYA_NEWS_PER_RUN`, `LAYA_NEWS_DAYS` | `shadow`, `25`, `2` | Laya on news: off, shadow or live (also in Admin → Laya); items per run (every 3 minutes); how far back new items are picked up |
| `NEWS_INVESTIGATIONS_PER_DAY` | `6` | automatic data checks started by news |
| `LAYA_TIMEOUT_S`, `LAYA_MAX_PER_RUN`, `LAYA_RELAX` | `90`, `20`, `3` | per call; calls per profile and run; how much less rare a story Laya may still see |
| `INVESTIGATE_AUTO`, `INVESTIGATIONS_PER_DAY`, `AGENT_MAX_STEPS` | `1`, `10`, `3` | agents start on their own when Laya says important; cap per day; tool steps per agent |
| `EMBED_MODEL`, `EMBED_PER_MIN` | `gemini-embedding-001`, `90` | embeddings for profiles and news (needs `GEMINI_API_KEY`); each text counts against the per-minute quota (free tier: 100) |
| `ALERT_BACKFILL_DAYS`, `NEWS_ALERTS_PER_DAY`, `CHANGE_ALERTS_PER_DAY` | `3`, `8`, `6` | how far back a new inbox is filled; caps on news and change alerts per profile and day |

## Development without Docker for the app code

```bash
docker compose up -d db
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export DATABASE_URL=postgresql://gridintel:<password>@localhost:5433/gridintel
python -m app.collector                     # collectors
uvicorn app.api:app --reload --port 8000    # API
cd ../frontend && npm install && API_PROXY=http://localhost:8000 npm run dev
```

## Next steps (planned)

1. Gold labels from colleagues on Admin → News labels and Admin → Laya (Claude's teacher labels are in), the first news LoRA run, and Laya in live mode once its fitted heads beat the rules on the gold set (see `training/README.md`).
2. Delivery of the inbox to Teams or e-mail, and a weekly digest of the rarest changes per profile.
3. Sources on market parties (consultation responses, press releases) for "I meet Company X" questions.
4. Same-story grouping (done for the personal feed and alerts) also on the main News page.
