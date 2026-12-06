# Dashboard brief 9: four categories and a summary, one card format

For the agent building `web/`. The same rules as briefs 2-8 apply. Domen's direction (2026-12-06): not all 14 agents, but the information **clearly split and simply shown**. Everything the agents found now comes as **one kind of card**, in **five tabs**. This can become the app's home screen ("Intel").

## Endpoints (new, additive)

**`GET /intel/categories`** (`read`): the tabs, in this order.
```json
[{"key": "market", "label": "Market", "count": 19, "latest": "2026-12-05T00:00:00+00:00", "next": null,
  "note": "6 more series (World Bank) start once their proposed source is approved.",
  "by_status": {"verified": 19, "estimate": 0, "unconfirmed": 0}},
 {"key": "regulatory", "label": "Regulation", "count": 7, "latest": "2026-07-17T00:00:00+00:00",
  "next": "2026-12-17T00:00:00+00:00", "note": null, "by_status": {"verified": 7, "estimate": 0, "unconfirmed": 0}},
 {"key": "companies", "label": "Companies", "count": 2, "...": "..."},
 {"key": "infrastructure", "label": "Infrastructure & procurement", "count": 0,
  "note": "Empty until the TED source is approved (it is proposed; Domen approves it).", "...": "..."},
 {"key": "summary", "label": "Summary", "count": 9, "by_status": {"verified": 8, "estimate": 1, "unconfirmed": 0}}]
```
- `latest`: the most recent date of something that happened; `next`: the next date in the future (for example a consultation deadline). Show "next: 17 Dec" on the tab when it is set.
- `note`: show it in grey when the tab is empty or partly waiting. Never hide an empty tab: an empty tab with its reason is honest.

**`GET /intel/cards?category=market|regulatory|companies|infrastructure|summary&mine=false&limit=50`** (`read`)
```json
{"category": "market", "mine": false, "filter": null, "count": 19, "cards": [
 {"id": "market:flag:3", "category": "market", "kind": "market_flag",
  "title": "Imbalance price: unusually low day", "headline": "-1,000 EUR/MWh", "trend": "down",
  "text": "Lowest value -1000 at 04:45 UTC is 22.4 robust deviations from the median 224.591 of the 4 days before, and beyond their minimum 50.",
  "sources": [{"publisher": "Elia", "url": "https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods134/records?...",
               "published_at": "2026-12-05T10:02:18+00:00"}],
  "happened_at": "2026-12-04T00:00:00+00:00", "status": "verified", "severity": "major",
  "tags": {"topics": ["balancing"], "companies": [], "products": ["imbalance"]},
  "ask_prompt": "Was 04 December 2026 an unusual day for the imbalance price?",
  "ref": {"flag_id": 3, "series": "imbalance_price", "day": "2026-12-04"}}]}
```
- `mine=true`: only cards about the user's own watches (their topic keys and words, companies, products). The response's `filter` says what was used. Offer it as a toggle: "All / Mine".
- Without `category`: all cards of the 4 categories (not the summary).

**`POST /intel/estimate?mine=false`** (`ask`, one small-model call, about $0.0001): writes a new "what this may mean for Elia" line from the top cards. 201 with the estimate, or 409 when nothing was stored (switched off, budget reached, or it failed the checks). Digests now also end with such a section (see below).

## The card, field by field

| Field | Show it as |
|---|---|
| `title` | the card's title, one line |
| `headline` | the big number or word (`-1,000 EUR/MWh`, `in 11 days`, `asks for`, `28.37 USD/mmbtu`) |
| `trend` | `up` / `down` / `flat` / null: a small arrow next to the headline; nothing when null |
| `text` | one or two lines of plain text; quotes are in “ ” |
| `sources` | publisher + date, each a link (`url`); at most 3 |
| `happened_at` | the date it happened (a deadline in the future for upcoming events) |
| `status` | `verified`: no badge or a small ✓. `estimate`: a clear label "Estimate, not a fact" and a different (lighter, dashed) card style. `unconfirmed`: a grey "unconfirmed" label |
| `severity` | `major` / `notable` / `info`: a thin colour bar on the left; do not use red for info |
| `ask_prompt` | a button "Ask about this" that opens Ask with this question filled in |
| `kind` | for icons only: `market_flag`, `market_day`, `market_month`, `topic_deadline`, `topic_consultation`, `topic_decision`, `company_position`, `company_proposal`, `position_change`, `procurement_cn-standard`, `procurement_can-standard`, `estimate` |
| `ref` | ids for deep links: `flag_id` + `series` → Markets page; `event_id` → topic timeline; `company_id` → company page; `notice_id` → the TED link in `sources` |

Summary cards: the same cards as in their own tabs, with `from_category` (show it as a small tag: "Market", "Regulation"...). The estimate card has `ref.based_on` (card ids) and `ref.based_on_titles`: show "Based on: …" under its text, each title a link that scrolls to that card.

## Per tab

- **Market**: flags first (newest day first), then one statistics card per series, then monthly price cards (World Bank, once approved: `kind: market_month`, headline is the monthly average, trend is the change vs the month before).
- **Regulation**: upcoming deadlines first (soonest first, headline "in N days"), then past events.
- **Companies**: newest positions first; stance changes (`position_change`) show "before → after" in the headline.
- **Infrastructure & procurement**: empty until Domen approves TED (source 42); then open tenders with "deadline in N days", and awards with the winner in the text. The value is shown only when the notice states it ("No value stated" otherwise).
- **Summary**: up to 3 cards per tab, most severe first, then the latest estimate (status `estimate`).

## Digests

Digests may now end with:
```
## What this may mean for Elia (estimate, not a fact)
These signals may indicate unusual short-term price volatility ... could affect balancing costs ...
_Based on: Imbalance price: unusually low day; ... Interpretation by openai/gpt-5-nano; check the cited items._
```
`POST /digests` also returns `"estimate": {"id", "text", "based_on": [{"id", "title", "sources"}], "status": "estimate", ...}` or null. Show it in the same "estimate" style as the card.

## Design note: simple and clean

- One card style for everything. The tab tells the user what it is about; the card only needs title, headline, short text and the source line.
- The headline is the one thing to read first: large, tabular numbers, the unit small after it.
- At most 2 lines of text per card; let the user click to expand.
- Source line always visible at the bottom: "Elia · 5 Dec 2026". Trust comes from seeing where it came from.
- Estimates must look different from facts (lighter background, dashed border, the word "Estimate"). Never show an estimate as a headline number.
- Plenty of white space, one accent colour, severity as a thin left bar. No charts on the cards; the "Ask about this" button and the Markets page do charts.
- Empty or waiting tabs show their `note` in grey, never a spinner forever.
- Same light/dark and phone rules as briefs 2-8 (cards stack in one column on a phone).
