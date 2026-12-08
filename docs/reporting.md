# Reporting & Recommendation agent

The last agent of the 14-agent spec. It writes **no new facts and calls no model** ($0). It turns what the other
agents verified into a numbered report people can read, share and act on, and it keeps track of what was done with
each recommendation.

## What it adds (and what it reuses)

| Piece | Reuses | Adds |
|---|---|---|
| Weekly / monthly **editions** | intel cards (`cards.py`), source health, Strategic Impact items | a frozen, numbered edition (JSON + Markdown), "new since the last edition", blind spots |
| **Recommendation register** | the checked "what to look into" actions of the Strategic Impact agent (`strategy_narratives.consider`) | a stable key per action, status history (open, accepted, in progress, done, dismissed) with who, when and why; "no longer supported" when the latest run drops it |
| **Delivery** | `common/channels.py` (log, Teams, e-mail stub) | `report send` posts an edition's top items and recommendations |

The per-watch digests (briefer) and the on-the-fly executive briefing (`GET /strategy/briefing`) stay as they are:
an edition is the stored, numbered, shareable version across all areas.

## An edition (`python -m agent report build`)

1. **Window**: the last 7 (week) or 30 (month) days, or `--days N`.
2. **By area** (news, market, generation & demand, regulation, companies, financial, procurement, outages,
   technology, geopolitics): the period's verified cards, major / notable first, then newest; top 5 shown, with
   counts. An empty area carries its note (e.g. "waits for source approval").
3. **Top developments**: at most 2 per area, at most 8.
4. **Coming up**: dated cards in the 30 days after the period (consultation deadlines, decisions, dates of effect).
5. **Risks and opportunities**: the latest Strategic Impact run, top 3 of each, with severity, confidence, horizon
   and its checked "why it may matter" (labelled as model text).
6. **Recommendations**: every checked action of that run, registered (insert-only) under
   `md5(department | normalised action)`. The view `recommendation_status` gives the latest event's status and
   whether the latest run still holds the action. Actions of the previous edition the run no longer holds are listed
   as "no longer supported by current evidence".
7. **Blind spots**: approved sources failing or stale (source health), sources still proposed, empty areas.
8. **How to read this**: the fixed caveats (public sources only, no money, inferred vs fact, no model).

Stored in `reports` (append-only: a trigger refuses UPDATE / DELETE). The daily pipeline runs
`report build --period week --if-due` (step 7) right after the Strategic Impact run (step 6). Every day it adds that
run's new actions to the register. It builds a new edition only when the last weekly edition is a week old.

## Labels

Facts are the cards (verified by the agent that made them). Groupings, areas and ratings are **inferred** by named
rules. Departments are **assumptions** (generic TSO functions, not Elia's organisation). Recommendations and "why it
may matter" are **checked model text** from the Strategic Impact agent: prompts for expert review.

## Data (migration `db/init/48_reports.sql`)

- `reports`: edition, period, window, title, content (JSON), markdown, card ids shown, stats, strategy run.
- `recommendations`: key, department, action, source item, cited cards, first run. Append-only.
- `recommendation_events`: who set which status when, with a note. Append-only; dismissing needs a note (API).
- `recommendation_status` (view): each recommendation with its current status, `supported`, editions it was in.

## API

| Endpoint | What |
|---|---|
| `GET /reports` | editions, newest first |
| `GET /reports/latest`, `GET /reports/{id}` | one edition in full; each recommendation carries its **current** status |
| `GET /reports/{id}/markdown` | Markdown export |
| `GET /recommendations?status=&supported=&department=` | the register |
| `GET /recommendations/{id}` | one recommendation, its history and the editions it was in |
| `POST /recommendations/{id}/status` | `{status, note}` (permission `read`; recorded under the caller's name) |

The Agents page lists it as "Reporting agent": editions built and status changes, with metrics (still supported,
acted on, dismissed).

## Web

**Research → Reports** (`/reports` opens the newest edition, `/reports/{id}`): stat tiles, top developments,
coming up, risks and opportunities (links to Strategic impact), recommendations grouped by function with a status
control, by area, blind spots, how to read this, Markdown download, edition tabs. On the newest edition, "New since
this edition" lists actions registered after it was built, with their status controls.

Connected elsewhere:
- **Strategic impact**: the header links to the report. On each item page, every "what to look into" suggestion
  carries its status badge, which links to that suggestion in the report.
- **Agents page**: the "Reporting agent" entry shows editions built and status changes, with metrics.
- **API smoke test** (`scripts/api_smoke.py`): checks reports, the register, and "dismiss needs a reason".

## Commands and tests

```powershell
docker compose run --rm agent report build [--period week|month] [--days N] [--dry-run] [--if-due]
docker compose run --rm agent report list
docker compose run --rm agent report show [ID]
docker compose run --rm agent report send [ID] --to ana --channel log      # or teams / email
docker compose run --rm agent report recs [open]
docker compose run --rm agent report mark 13 accepted --as ana --note "balancing team reviews"
docker compose run --rm --entrypoint python agent -m agent.selftest_report  # 18 checks, $0
```
Web: `npx vitest run src/lib/domain/reports.test.ts`.

## Limits and next steps

- An edition is only as good as the Strategic Impact run before it: when that run is stale, so are the risks and
  recommendations (the edition names the run it used).
- A recommendation whose text changes between runs (new evidence, new narrative) gets a new key; the old one shows
  as "no longer supported". Linking the two would need a similarity rule.
- No per-reader editions yet (role or watch filters, as `cards.tags_of` already does for "mine").
- Optional next step: a short executive summary written by a model, checked like the briefer's digests.
