# Dashboard brief 7: company timelines and positions by topic

For the agent building `web/`. The same rules as briefs 2-6 apply. The **Companies agent** (3 of 4: Sources, Topics, Companies, Markets) collects what each tracked company **itself** wants, proposes, supports or opposes. It reads two kinds of document:
- the company's own approved pages (news, press, position papers);
- approved CREG, ACER and EC documents that name the company.

Every item has a topic from the Topics list, an exact quote, the source and its dates. Code checks the quote and the topic. A second model checks the meaning. Only items that pass are visible. Companies only, never people.

## Endpoints (additive, all `read`)

**`GET /companies/{id}/positions`**: unchanged flat list, newest first. Each item now also has:
- `topic_key` and `topic_name` (from `GET /topics`);
- `kind`: `position`, `statement`, `proposal` or `consultation_response`;
- `own_source`: true if it comes from the company's own page; false if it was reported by a regulator or the EC;
- `source_id`.

**`GET /companies/{id}/positions?group=topic`**: the same items grouped by topic.
```json
[{"topic_key": "tariffs", "topic": "Network tariffs", "count": 2, "latest_stance": "asks_for",
  "latest_at": "2026-11-03T14:16:00Z", "changed": false,
  "stance_path": [{"stance": "asks_for", "from": "2026-11-03", "position_id": 42}],
  "positions": [{"id": 42, "kind": "proposal", "stance": "asks_for", "statement": "...", "quote": "Eustream proposes to use a wide set of European TSO tariffs ...",
                 "publisher": "ACER", "url": "https://www.acer.europa.eu/news/...", "published_at": "...", "learned_at": "...",
                 "own_source": false, "chunk_id": 141, "topic_key": "tariffs", "topic_name": "Network tariffs"}]}]
```
- `stance_path` lists the company's stances on that topic over time. `neutral` is left out.
- `changed: true` means the stance moved, the same rule that makes a `position_change` alert.

**`GET /companies/{id}/timeline?from=2025-01-01&to=2026-12-31`**: everything dated about the company, oldest first. Each item:
```json
{"date": "2026-11-03", "type": "proposal", "topic_key": "tariffs", "stance": "asks_for", "text": "...", "quote": "...",
 "publisher": "ACER", "title": "...", "url": "...", "chunk_id": 141, "own_source": false, "learned_at": "...", "ref": "position:42"}
```
- `type` is one of: a position kind (`position`, `statement`, `proposal`, `consultation_response`), `fact`, or `alert`.
- `fact` is a verified graph line about the company, such as "CREG fines X" or "rule applies to X".
- `alert` is one of this agent's alerts. Its `ref` is `change:ID`, and `GET /changes/{id}` gives the details.
- An unknown company gives 404; a bad date gives 422.

**`POST /companies`** (unchanged input). The response now also has:
- `linked_to`: the resolver found the same company under another name, so no new company was made. For example, "Fluxys Belgium SA" links to "Fluxys Belgium" (`method: normalised`).
- `possible_matches`: likely matches for the user to check.

## Screens

1. **Company page → "Timeline" tab:**
   - A vertical timeline, oldest at the top, with a date on the left of each item.
   - Icons by `type`: speech bubble for position / statement, document for proposal / consultation response, gavel for fact, bell for alert.
   - Each item shows the quote, plus a chip with the publisher and date that links to `url`.
   - When `own_source` is false, label it "reported by ACER" (or the publisher), not "said".
2. **Company page → "Positions" tab** (`?group=topic`):
   - One card per topic: the topic name, a latest-stance badge (supports green, opposes red, asks for blue, concerned amber), and the count.
   - If `changed` is true, draw `stance_path` as small arrows with dates.
   - Expanding a card lists its positions, each with its quote.
   - A "Watch this company on this topic" button pre-fills a watch with `companies: [id]` and `topic_keys: [key]`.
3. **Add company dialog:**
   - If `linked_to` is set, show "Already tracked as *Fluxys Belgium* (same name after removing 'SA')" and open that company.
   - If `possible_matches` is not empty, show "Did you mean …?" with the evidence.
4. **Alerts:**
   - `position_change` (notable): a company's stance on a topic changed. Show the before and after stances with their dates.
   - `company_statement` (info): a new verified item.
   - Both go to watches on that company (`companies`) and on its topic (`topic_keys`).

When `own_source` is false, never write "X said": the words are the publisher's report of X's view. Always show the quote.
