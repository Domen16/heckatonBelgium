# Personas and personalised workspaces

One module gives every user a workspace for their job. Seven personas, one generic set of widgets, one relevance engine. **No model, $0.**

| Piece | Where |
|---|---|
| Persona registry (the only place personas are defined) | `common/personas.json`, validated by `common/personas.py` |
| User profiles + append-only history | migration `db/init/53_personas.sql` (`user_profiles`, `user_profile_log`) |
| Relevance engine (events x one profile, with reasons) | `agent/agent/relevance.py` |
| API | `api/api/persona_routes.py` (registered at the end of `api/api/main.py`) |
| Web | `/onboarding`, `/workspace` (the homepage), `/settings/profile`; components in `web/src/components/workspace/` |
| Tests | `agent/agent/selftest_personas.py` (26 checks), `scripts/persona_smoke.py` (20 API checks), `web/src/lib/domain/personas.test.ts` |

## Personas

| # | Persona | Kind | Workspace |
|---|---|---|---|
| 1 | Market Engineer (ME) | operational, NCC (from an Elia employee) | **complete**: SI, ACE, imbalance price, MIP / MDP, alpha, aFRR / mFRR prices and offered bids, anomalies with similar past events, BE vs neighbours, IGCC / PICASSO / MARI documents, generation and consumption, outages, data quality, shift briefing |
| 2 | Market Analyst | functional (challenge) | **complete**: trends and anomalies, cross-market comparison, historical similarity, generation and demand, technology, regulatory context, evidence-backed Ask investigations |
| 3 | Stakeholder and Client Manager | functional | **complete**: followed companies (wiki pages, meeting briefings), stakeholder matrix, consultations, Strategic Impact items, ranked intelligence |
| 4 | Market Product Manager | functional | configured: product metrics, European benchmarking, reserve market evolution, stakeholder positions, regulation |
| 5 | Regulatory Expert | functional | configured: consultations, network codes / REMIT documents, stakeholder matrix, strategy |
| 6 | System Engineer | operational, NCC | configured: public flows, net position, load, outages. Internal security data listed as unavailable |
| 7 | Close-to-Real-Time Engineer | operational, NCC | configured: forecast vs measured, day-ahead, positions, outages. Internal planning tools listed as unavailable |

Each persona has: role, department, responsibilities, markets, countries, products, topics, technologies, data sources, intel
category weights (used by the relevance engine), default metrics, unavailable metrics, widgets (type + params, in order),
suggested questions, alert preferences (one watch through the normal `POST /watches` path) and briefing templates.

**Adding or changing a persona is a config change**: edit `common/personas.json`, run `python -m common.personas`
(validates and prints a summary), restart the API. No code names a persona.

### Metric availability (nothing unavailable is ever shown as data)

| availability | meaning | examples |
|---|---|---|
| `published` | an approved public source, tracked in market-radar (has a `series`) | SI, ACE, imbalance price, aFRR / mFRR prices, load, flows |
| `not_connected` | public, but not tracked here yet | FRCE (no approved source), IGCC and aFRR 1-min (in Grid Intel only), aFRR / mFRR activated volume (series has no source), imbalance volume (ENTSO-E token) |
| `requires_authorized_integration` | internal EMS / SCADA / control-room data | real-time frequency, LFC set-points, per-BSP activation, line loadings, N-1 results, voltages, topology, redispatch orders, internal outage planning |

The validator refuses a widget or default metric that is not `published`, and an internal metric that points at a series.
The API refuses the same in a user's own layout.

## Relevance engine

Every intel card (market flags, outages, grid mix, consultations, company positions, technology, geopolitics, news) is scored for one profile:

```
score     = relevance x significance x data quality x recency
relevance = 0.15 + 0.5 x role weight(category) + matches
matches   : followed company 0.45, product 0.35, technology 0.30, topic 0.30, country 0.15
geography : a card clearly about other countries only is x 0.6 (and says so)
significance: major 1.0, notable 0.75, info 0.45     data quality: verified 1.0, estimate 0.6, unconfirmed 0.4
recency   : halves every persona.recency_half_life_hours (floor 0.1); upcoming dates fade half as fast (floor 0.3)
level     : high >= 0.45, medium >= 0.2, else low
```

A user's markets expand into products and topics (`options.markets` in the registry). Countries are read off the card
itself (zone, regions, series key, publisher, title). Each result carries `why` (one line) and every `reason` with its
factor and direction, shown under "All reasons" in the feed. At most 4 cards per category lead the list, and
duplicates are dropped. Cards are built once and cached for 5 minutes (stale cards are served while a background
thread rebuilds them).

## API

All routes need a login (`Authorization: Bearer <token>`) and the existing `read` permission. Profile writes only ever
touch the logged-in user's own row. Interactive docs: `http://localhost:8000/docs`, tag **personas**.

| Method | Path | What |
|---|---|---|
| GET | `/personas` | registry: personas, metric catalogue with availability, widget types, options |
| GET | `/personas/{key}` | one persona with `metrics` and `unavailable` resolved |
| GET | `/profile/options` | onboarding choices: personas, markets, countries, products, frequencies (registry); topics, technologies, companies (live) |
| GET | `/me/profile` | `{needs_onboarding, profile, persona}` |
| PUT | `/me/profile` | onboard or update: `{persona, markets[], countries[], products[], companies[], technologies[], topics[], briefing_frequency, create_alerts}`. 404 unknown persona, 422 unknown option. Changing persona resets a custom layout. `create_alerts` adds the persona's watch once (by name) |
| PUT | `/me/profile/widgets` | `{widgets: [{type, title?, params?, hidden?}] \| null}` my layout; `null` = persona's layout. 409 before onboarding |
| GET | `/me/profile/history` | my changes, newest first (append-only log) |
| GET | `/me/workspace` | widgets to render (`id, type, title, description, params, hidden`), suggested questions, briefing templates, unavailable metrics |
| GET | `/workspace/metrics?ids=a,b` | per metric: availability, latest published point (`value`, `at`, `claim_id`), latest UTC day's stats, `freshness {state fresh\|late\|stale\|no_data}`, completeness |
| GET | `/workspace/anomalies?series=a,b&days=30&limit=8` | notable / major Markets-agent flags, each with `similar`: earlier flags of the same series and kind, closest value first (`value_gap_pct`, `days_before`) |
| GET | `/me/intel?limit=20&category=a,b&min_level=low` | ranked cards with `relevance {score, level, why, reasons[], factors{}}` |
| POST | `/me/briefing` | `{template}` (a key of my persona's `briefings`): `{sections[], markdown}`. Deterministic; nothing stored |

Freshness thresholds (fresh / late, hours): quarter-hour 3 / 30, hour 6 / 48, four-hour 30 / 72, day 36 / 96, month 45 / 75 days.

## Reuse and coordination

* **Mathematical analytics**: values come from the deterministic views the Markets agent already uses
  (`market_daily_stats`, `current_market_flags`, `/markets/compare`, `grid_day`); the new code only copies and compares
  them (latest point, freshness, closest earlier flag). No estimate is made.
* **Knowledge Graph**: company names open their wiki pages (`/wiki/{id}`: positions, timeline, `/kg/entity` relations);
  the stakeholder widget reads `/positions/matrix`.
* **Strategic Impact**: the strategy widget and briefing section read `/strategy/items` (items keep their fact /
  inference labels on their own page).
* **Existing alerts**: persona alert preferences become one normal watch; `/feed` fills the alerts widget.
* **Meeting briefings**: the Companies agent's `POST /companies/{cid}/briefing` (a model call, about $0.001), only on click.
* **Role packs** (migration 22) stay as they are; each persona names the closest pack in `role_pack` for reference.

## Security and data integrity

* Personalisation is separate from access control: `user_profiles` has no permission column, the persona never
  changes `app_users.role`, and `/me` shows the same role and permissions after any profile change (tested).
* Uses the existing login and `require("read")`; profiles are written only for the logged-in user; `market_api` has no
  DELETE on profiles; every change is logged by a database trigger into an append-only table.
* Public data from approved sources only. One persona account each: mia (ME), chloe (MA), bram (SM), ana (PM),
  rita (RE), sven (SE), cleo (C2RT). Seeded as demo profiles in migration 53; since migration 54 they are regular
  profiles (`is_demo = false`, no "Demo profile" badge) listed first in the login picker (`app_users.list_order`).
  Login still has no SSO, so `app_users.is_demo` stays true for every account until Entra ID is connected.
* No access to, or claim of access to, Elia's EMS, SCADA, SharePoint or operational systems. Read-only: nothing here
  writes to or controls any grid system.

## Known limitations

* FRCE is not available (no approved source); ACE is shown instead. IGCC and 1-minute aFRR activation exist in Grid
  Intel but are not copied into market-radar (1-minute series are not supported by the adapter).
* aFRR / mFRR activated volumes have a series but no source; ENTSO-E imbalance volume waits for the API token.
* Grid Intel copies run with the daily pipeline, so ACE and alpha are often a day or two old: the freshness labels say so.
* Historical similarity only looks back as far as the Markets agent's flags (a few weeks now), so many flags have no
  earlier match yet.
* Briefing frequency is stored and shown, but no scheduled delivery is wired yet: briefings are generated on demand.
* Relevance weights are hand-set in the registry; there is no feedback loop yet.
* The personalisation agent does not appear on the AI agents page (it calls no model and leaves no run trail).
