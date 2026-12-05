# Dashboard brief 2: join the six screens into one platform

For the agent building `web/`. The six screens work. Now make them one product: one shell, real links between screens, the same evidence look everywhere, plus the new backend pieces. Backend status: API on http://localhost:8000, smoke test 30/30.

## Rules (unchanged)
- Talk **only to the API**. Never the database. Never change the backend.
- Regenerate types with `npm run gen:api` (from `/openapi.json`). Don't invent fields. If you need a field that isn't there, write it in `web/NEEDS.md` and I'll add it.
- A **403** carries the database's own refusal text (for example the four-eyes rule). Show that text as it is. A **401** sends the user to `/login?expired=1`. A **429** means the daily LLM budget is used up: say so plainly.
- No secrets in the browser. The token stays in the httpOnly cookie, and all calls run on the server.

## 1. One app shell
- Keep the nav rail. Its items come from `GET /me` → `permissions` (`read`, `ask`, `propose`, `onboard`, `approve`, `manage_users`). Hide anything the user can't use; don't just grey it out.
  - Roles: viewer = read+ask; proposer adds propose+onboard; approver adds approve; admin adds manage_users+manage_keys.
- **Add 2 items:**
  - **Companies** (`read`).
  - **People** (`manage_users`, admin only).
- App bar shows: the user's name, their role pack's job title (`GET /me/pack` → `job_title`), the unread feed count (from `GET /feed?unread=true`), and today's LLM spend (`GET /usage`).
- Login: keep the demo picker (`GET /users`, then `POST /login {username}`). Group the people by role pack. Entra ID later needs no page changes (see web/README).

## 2. Links between screens (the core of this brief)
Every item should lead somewhere:
- **Feed item** → `/changes/[id]` (new page) using **`GET /changes/{id}`**. It returns the change plus:
  - `sources[]` (publisher, url, title, published_at, fetched_at)
  - `entities[]` (`id, kind, name, is_company`)
  - `supersedes` / `correction_reason`
  - `asked_id`: an old (corrected) id opens the current version. Show "corrected" when `asked_id != id` or `supersedes` is set.
- On the change page, show:
  - The source chips.
  - Each entity as a chip linking to `/graph?entity={id}`. If `is_company`, also link to `/companies/{id}`.
  - **"Ask about this"** → `/ask?q=...`, pre-filled with the change summary, e.g. `What happened with: <summary>?`. The Ask page must read `?q=` and fill the box. It does **not** auto-send: asking costs money.
- **Digest headline** → its source chips (already there). Where a headline names a change, link to `/changes/{id}`.
- **Graph bubble** (side panel) gets three buttons:
  - "Open profile" (only when `GET /companies/{id}` answers 200)
  - "Ask about this" (`/ask?q=What do we know about <name>?`)
  - "Watch this company"
- **Company profile** `/companies/[id]` → `GET /companies/{cid}`:
  - `name, org_type, other_names[]`
  - `lines[]` (quote, publisher, url, published, learned, verdict)
  - `alerts[]` (link each to `/changes/{id}`)
  - `watchers`
  - Button **Watch this company** → `POST /companies/{cid}/watch {min_severity, channel, timing}`. Then show the new watch with a link to `/watches/{watch_id}`.
- **Companies list** `/companies` → `GET /companies` (`id, name, org_type, country, facts`). Two groups: Companies and Public bodies. Only companies and public bodies, never people: the backend already filters people out.
- **Source in the registry** → `/sources/{id}`, which shows runs and approval history (already built). Link every source chip's publisher to it.

## 3. One way to show evidence
- Use `<VerifiedSentence>` **everywhere** a sentence comes from the system: Ask, Digest, Feed summary, change page, and company facts.
- A sentence = text + source chip (publisher · date · link) + ✓ verified / ◐ / ⚠ / ✗, with the reason on hover/tap.
- Always offer the **"Removed by the checks"** expander when the API returns removed items (Ask `dropped`, Digest `dropped`).

## 4. New backend pieces since brief 1

**Channels (Teams, WhatsApp)**
- `GET /me/channels` → `{linked[], teams_webhook, whatsapp, email}`
- `GET /deliveries?limit=` → what was sent to me: `status` = sent / failed / simulated / skipped.
- `POST /channels/test {channel}`

Put these on a **"My channels"** tab in Watches, or in the user menu. Also add `channel: teams | whatsapp` in the watch form. `GET /chat/messages` is the admin audit. `POST /chat/incoming` is for Teams/WhatsApp only, never the web.

**Role packs**
- `GET /role-packs` → `key, job_title, description, watches, digest, starter_questions, default_channel`.
- `GET /me/pack` → show the **5 starter questions as clickable chips on Ask** (each fills `?q=`). This is the "day one" moment.
- `POST /users/onboard {username, display_name, pack, access}` (admins) → the **People** screen: pick a pack, preview its watches, create. Show `alerts_delivered`.

**Graph and resolver:** already on the graph screen. The review queue stays for approvers (four-eyes; the server checks it too).

**Companies:** `GET /companies`, `GET /companies/{cid}`, `POST /companies/{cid}/watch` (above). **Changes:** `GET /changes/{id}` (above).

## 5. "Coherent" means this 5-minute demo works with no URL typing

1. Login **Ana** (aFRR product owner). The app bar shows her job title and the unread count.
2. Feed → a major price spike → change page → source chip → Elia data.
3. Click a bubble → graph → E-Control → company profile → **Watch this company**.
4. "Ask about this" → the answer with ✓ chips and "Removed by the checks".
5. Digests → open one → headline → source.
6. Login **Rita** (reg-affairs) → Ask shows her 5 starter questions → click one.
7. Login **Bram** (proposer) → Sources → onboard a source → propose → try to approve it → refused with the database's message.
8. Login **admin** → approves it (with a reason) → it shows in the approval history.
9. Admin → People → onboard a new user from the "trading" pack → show their watches.

Also: everything works on a phone (bottom tabs), in light and dark, and every empty state says what to do next.
