# Dashboard brief 3: follow a company, get a briefing before the meeting

For the agent building `web/`. This adds to brief 2; the same rules apply:
- Use only the API, never the database.
- Generate types with `npm run gen:api`.
- Show a 403's text exactly as the server sends it.
- Keep secrets out of the browser.

**What users get:** they add a company and its own pages (news, press, position papers, consultation answers). Once a second person approves those pages, the system collects them and pulls out the company's **positions**, each with an exact quote and a source. Before a meeting, the user asks for a **pre-meeting briefing** on a topic. Companies only, never people.

## Endpoints (new, additive)

| What | Call | Who |
|---|---|---|
| Add a company | `POST /companies {name, country?, description?}` → `{id, name}` | `propose` |
| Its pages | `GET /companies/{id}/sources` → `[{registry_id, kind, start_url, status, documents, added_by, at}]` | `read` |
| Add a page | `POST /companies/{id}/sources {url, kind: news\|press\|portal\|consultation\|positions, dry_run}` → `{ok, dry_run, registry_id, log[]}` | `onboard` |
| Positions | `GET /companies/{id}/positions?topic=` → `[{topic, stance, statement, quote, publisher, title, url, published_at, learned_at, chunk_id}]` | `read` |
| Briefing | `POST /companies/{id}/briefing {topic?}` → `{id, markdown, sentences[], dropped[], cost_usd}` | `ask` |
| My briefings | `GET /meeting-briefs`, `GET /meeting-briefs/{id}` | owner |

`stance` is one of `supports`, `opposes`, `asks_for`, `concerned`, `neutral`.

Each item in `sentences[]` has the same shape as in digests: `{text, section, citations[], verification}`, plus `kind`:
- `verified`: show ✓.
- `record`: plain facts from our own records; show no mark.
- `question`: a suggested question; show "question, based on this source".

`section` is one of:
- Who they are
- Latest positions on …
- Recent news, fines and consultations
- How their view changed
- Questions worth asking

## Screens

1. **Company profile** (`/companies/[id]`, from brief 2) gets three tabs:
   - **Positions**: cards grouped by topic, each with a stance badge, the statement, the quote, a source chip and the date. Add a topic filter.
   - **Pages we follow**: a list of the company's pages with their status. "Add a page" opens a form: URL + kind → dry run first, showing the onboarding log as a checklist (domain fence, robots, type, preview) → "Propose this page". Say plainly: "Someone else must approve it in Sources before we collect it."
   - **Briefings**: past briefings for this company.
2. **"Prepare a meeting"** button on the profile: enter a topic → `POST /companies/{id}/briefing` → open the briefing page. It costs about $0.001; on a 429, say the daily budget is used up.
3. **Briefing page** (`/briefings/[id]`): the five sections in order. Render each sentence with `<VerifiedSentence>`. Put the "Removed by the checks" expander at the end. Add a print / copy button, since people take it into the meeting.
4. **Companies list**: an "Add a company" button for users with `propose`.
5. **Sources screen**: show which company a source belongs to (match `registry_id` against `/companies/{id}/sources`).

## Demo path (extends brief 2)

1. Bram → Companies → Add "smartEn" → Add page `https://smarten.eu/news/feed/` → dry run → propose.
2. Bram tries to approve it himself → refused (four-eyes).
3. Domen (admin) approves it in Sources.
4. Next pipeline run: the page is collected, and positions are extracted and checked.
5. Ana → smartEn → Positions → "Prepare a meeting" on "flexibility" → briefing with ✓ sources and questions to ask.
