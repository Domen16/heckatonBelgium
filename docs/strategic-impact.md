# Strategic Impact Intelligence

Turns the platform's verified intelligence into business intelligence for a transmission system operator: Elia Group
and peers. It reuses what exists: the intel cards (`agent/agent/cards.py`, every agent's verified output in one format),
the estimate checks (`agent/agent/estimate.py`), the knowledge graph tables, the API and the web design system. It adds
one agent module, three tables, four read-only endpoints and one screen.

## What is fact, what is not

Every part of an item carries one of four labels, in the API (`labels`, `status`) and on screen:

| Label | What | Made by |
|---|---|---|
| **Verified fact** | the cards: an agent found them in an approved source and checked them (quote, number, dataset) | the other agents |
| **Inferred** | why cards are grouped; business areas touched; risk / opportunity; severity, confidence, horizon | code rules, each shown |
| **Assumption** | departments: generic TSO functions that usually own an area, not Elia's organisation | fixed list |
| **Prediction (checked)** | why it may matter, what could happen next, what to look into | small model, checked by code |

The module estimates no money, and knows nothing about Elia's internal plans, costs, contracts or organisation.

## Pipeline (`python -m agent strategy run`, daily step 6)

1. **Pick cards** of the last `--window` days (default 45; upcoming dates up to 90 days ahead): verified only; market
   cards only when flagged notable or major (daily statistics are routine), notable+ outages, all regulation,
   companies, procurement, technology, geopolitics, financial and news cards.
2. **Business impact** (`RULES`): about 25 named rules map a card to 8 areas (CAPEX and OPEX, procurement and supply
   chain, regulatory compliance, infrastructure development, grid capacity, project delivery, financing, energy
   security) by card category, topic and keywords (EN / FR / NL). Every rule that fires is stored with the item.
3. **Cross-source patterns** (`clusters`): one topic seen by 2+ agents and 2+ publishers (3+ cards); one organisation
   across sources; unusual market days of related series; a market flag on the day an outage started. A grouping
   is a co-occurrence, never a cause, and is labelled as such. Strong single cards that no pattern covers become
   single items. An evidence set that another item already holds is not repeated.
4. **Risk / opportunity** (`classify`): at most one risk and one opportunity signal per card (forced outage,
   geopolitical event, stance opposes / concerned, risk words; an open consultation = a chance to shape the
   outcome, stance supports, opportunity words). Severity: highest card severity, number of agents, dates within 14
   days, number of cards. Confidence: independent publishers and agents (about the pattern, not the facts).
   Horizon: now (market, outages, dates within weeks), months (regulation, procurement, stakeholders, geopolitics),
   years (technology trends). Every rating stores its reasons.
5. **Narrative** (`narrate`), top `--narratives` items only (default 12), one gpt-5-nano call each, JSON: `why`,
   `next`, `consider[{department, action, cards}]`. Checked by code (`check_narrative`): cites only cards it was given;
   no number that is not in the cited cards; cautious words (may / could / might); each action is a sentence that
   starts with a verb to look into something, names a department from the list and cites a card; no money unless the
   cards hold it. A failing text is stored as `rejected` with its reason and never shown. Cached by evidence set
   (`strategy_narratives.key` = md5 of prompt version + card ids): a later run with the same evidence pays nothing.

`--estimate` prints the cost before anything is stored. Typical run: 183 cards → 17 items, 12 narratives,
~29k tokens, about $0.002; 9-10 of 12 narratives pass the checks.

## Data (migration `db/init/44_strategy.sql`)

- `strategy_runs`: one row per run (cards read, items, new narratives, cost).
- `strategy_items`: append-only; kind, pattern, title, summary (by code), severity / confidence / horizon / score,
  `impact` {area: [rules]}, departments, topics, organisations, `evidence` (the cards frozen as they were), `links`
  (why grouped), `rationale` (why rated so), `narrative_key`.
- `strategy_narratives`: model text with status `checked` / `rejected` and the reason.
- `current_strategy_items`: the latest finished run, with checked narratives only.

## API (read-only, permission `read`)

| Endpoint | What |
|---|---|
| `GET /strategy/overview` | run info, counts per kind / severity / horizon / pattern, business-area matrix, departments, labels |
| `GET /strategy/items?kind=&area=&department=&horizon=&severity=` | items, best first |
| `GET /strategy/items/{id}` | one item: all evidence with sources, links, rationale, narrative, verified graph facts about its organisations, related items |
| `GET /strategy/briefing` | executive briefing by code: headline numbers, top 3 risks and opportunities, new since the last run, busiest areas, suggestions per function, caveats |

## Web

**Today → Strategic impact** (`/strategy`): dashboard (stat tiles, kind and horizon filters, risk / opportunity cards,
business-impact matrix, functions, how-to-read legend) and **Executive briefing** tab. `/strategy/{id}`: evidence and
source explorer (numbered; narrative citations jump to them), business impact with the rules that fired, how it was
rated, why the signals belong together, knowledge-graph facts (links to wiki entities and the graph explorer),
related items, Ask about this.

## Tests

- `python -m agent.selftest_strategy`: rules, grouping, classification, narrative checks on fixed cards, plus a live
  build (every item has verified evidence with sources, named rules, best-first order, no duplicate evidence, no
  rejected narrative shown). $0.
- `web: npx vitest run src/lib/domain/strategy.test.ts`: citation numbering and stripping.

## Limits and next steps

- Organisation tags are sparse on cards, so organisation patterns are rare; when the Knowledge Graph agent's
  `GET /kg/*` endpoints land, read entities and relations from there instead of `graph_lines`.
- Keyword rules are transparent but blunt (e.g. a gas-tariff consultation also counts as "network tariffs").
- Severity and confidence are ordinal, not probabilities.
