# Dashboard brief 6: topics, timelines and upcoming deadlines

For the agent building `web/`. The same rules as briefs 2-5 apply: read-only, show every date and source, no invented numbers. The **Topics agent** (2 of 4: Sources, Topics, Companies, Markets) does two things:
- It puts each document under one or more fixed topics (aFRR, REMIT, tariffs ...).
- It reads each CREG / ACER / EC document once for **dated events**: decisions, consultations, deadlines and dates of effect.

Every event has an exact quote that holds the date. Code checks the quote and the date; a second model checks the meaning. Only events that pass are visible.

## Endpoints (new, additive, all `read`)

**`GET /topics`**: the fixed list, with counts.
```json
[{"key": "flexibility", "name": "Flexibility and demand response", "description": "...", "parent": null,
  "products": [], "keywords": ["flexibility", "demand response", "..."],
  "documents": 3, "events": 1, "next_event": "2026-12-17"}]
```
`parent` groups the reserves under balancing (afrr, mfrr and fcr have `parent: "balancing"`). `other` holds documents that fit no topic.

**`GET /topics/upcoming?days=14`**: verified events from today up to `days` ahead, soonest first. Each event:
```json
{"id": 28, "topic_key": "flexibility", "topic": "Flexibility and demand response", "event_type": "deadline",
 "event_date": "2026-12-17", "title": "ACER: Assessing EU flexibility needs public consultation",
 "quote": "Interested stakeholders have until 17 December 2026 to share their views on the: paper and methodology ...",
 "source_id": 55, "chunk_id": 134, "publisher": "ACER", "document": "Assessing EU electricity flexibility needs ...",
 "url": "https://www.acer.europa.eu/news/...", "published_at": "...", "learned_at": "..."}
```
`event_type` is one of `decision`, `consultation`, `deadline`, `effective_date` or `publication`.

**`GET /topics/{key}/timeline?from=2023-01-01&to=2026-12-31`**: that topic's verified events (same shape), oldest first. An unknown key gives 404.

**`GET /topics/{key}/documents`**: the documents under that topic.
- Each has `confidence` and `method`. `method` is `rule` (the words matched) or `llm` (the small model picked it from the fixed list).
- Each also has `evidence` (which words matched, or the model's reason), publisher, title, url and dates.

**Watches** (POST / PATCH `/watches`) accept `topic_keys: ["afrr", "tariffs"]`. An unknown key gives 422.

## Screens

1. **Home / Feed → "Coming up" card:**
   - List `GET /topics/upcoming`: a date chip ("in 11 days"), topic badge, title, publisher.
   - Clicking an item opens the quote with the date highlighted, plus the source link.
2. **Topics screen (new nav item):**
   - One tile per topic: name, document count, event count, next date.
   - Reserves sit under "Imbalance and balancing".
   - Clicking a tile shows the topic page:
     - **Timeline:** a horizontal axis with one dot per event, coloured by type (decision = blue, consultation / deadline = amber, effective date = green). Future dates sit right of a "today" line. Hovering a dot shows the quote; clicking it opens the document.
     - **Documents:** a table with publisher, title, date and a small "rule" or "AI" tag (from `method`). Hovering the tag shows `evidence`.
     - **"Watch this topic"** button: pre-fills the Watches form with `topic_keys: [key]` and rules `topic_deadline` and `topic_decision`.
3. **Watches form:**
   - Add a "Topics" multi-select fed by `GET /topics`.
   - Keep the old free-text "topics" words field as "Keywords" (the two can be combined).
4. **Alerts:**
   - Rule `topic_deadline`: a deadline, consultation end or date of effect in the next 14 days.
   - Rule `topic_decision`: a new decision, from a document published in the last 60 days.
   - Both arrive in the normal feed. `GET /changes/{id}` gives the source.
5. **Ask:** questions like "What is coming up on flexibility?" now use the `topic_timeline` tool. The answer cites `[doc:chunk_id]` as usual, and nothing new is needed on the screen.

Always show the quote next to an event. The date in the title must be the date in the quote.
