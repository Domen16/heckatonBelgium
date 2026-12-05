# Plan: Teams + WhatsApp, more job roles, tracking companies (design only, 5 Dec 2026)

Status: proposal. No code until Domen says go. Backend only.

## 0. First: put the code in git (10 minutes)
Nothing is in git yet. If the laptop breaks, everything is lost, and nobody else can work on it.
★ Run `git init` and make a first commit (`.env` is already ignored), then push to a private GitHub repo so the team can join.

## 1. Delivery channels: one "messenger" shape, many channels

Today an alert goes to the feed in the app, and email and Teams are fake: the message is only written to `delivery_log`.

Plan: one small piece of code, `channels/`, where every channel has the same two functions:
- `send(person, message)`: push an alert or digest out
- `receive(person, text)`: a question coming in (only for two-way channels)

Watches and digests just say "send to Ana by Teams". They don't know how Teams works.

| Channel | Demo (now) | Later (production) | Effort |
|---|---|---|---|
| Feed (in the app) | exists | — | 0 |
| Log (fake send) | exists | stays, for tests | 0 |
| Email | fake | real SMTP / Microsoft Graph | 0.5 day |
| **Teams, one-way alerts** | **real**: a Teams *Workflow* webhook URL per channel or person; message as an Adaptive Card with the facts, ✓ marks and source links | same | **0.5 day** |
| Teams, two-way Q&A ("ask in Teams") | — | a Teams bot (Bot Framework / Teams SDK, Azure Bot registration) | 2–3 days + IT approval |
| WhatsApp | fake, using the same adapter and log, with message examples | Meta WhatsApp Business Cloud API | 1 day of code; **weeks of Meta setup** |

Facts that shape this (official pages, read 5 Dec 2026):
- Teams: the old "Office 365 connectors" webhooks were **retired in May 2026**. The replacement is the **Workflows app** ("When a Teams webhook request is received") and it takes Adaptive Cards. Limits: 28 KB per message and about 4 messages per second.
- WhatsApp: you need a Meta business account, a WhatsApp business number and a permanent token. A company may only start a conversation with an approved **template** message. Free text is only allowed within **24 hours** after the person last wrote to us. You pay per message, by country and type, and the first 1,000 service messages per number per month are free.

Rules that apply to every channel:
- **Same checks everywhere.** A question asked in Teams or WhatsApp goes through the same answer path: tools, link check, verifier. A chat answer is never weaker than the app.
- **Who is asking?** A Teams user (Azure AD id) or a WhatsApp number is linked to one `app_users` row and its role. Unknown sender = no answer, only "please ask your admin to link your account".
- **Approved sources only**, as today: the agent's database login cannot read anything else.
- **Secrets:** webhook URLs and tokens go in `.env` now and in a key vault later. They never go in the database and are never printed.
- **Short on mobile:** WhatsApp gets 3 lines plus 1 link. Teams gets a card. Email gets the full page.

★ Recommendation: build the channel shape + **real Teams alerts** now. This is the best demo moment: an alert pops up in Teams with ✓ verified and a link. WhatsApp stays a fake channel with sample messages until Elia decides to get a Meta business account.

## 2. "Seamless for other positions": job-role starter packs

Today there are 3 templates (aFRR product owner, BSP account manager, market analyst).

Plan: one **starter pack per job role**. Each pack holds:
- default watches (which alerts, thresholds, topics)
- digest style (length, daily or weekly, numbers or words first)
- 5 starter questions shown on day one
- default channel (feed / Teams / email)

Proposed packs:

| Role | Watches by default | Digest |
|---|---|---|
| aFRR / mFRR / FCR product owner | price spikes, product documents, consultations | daily, numbers first |
| BSP account manager | negative prices, imbalance extremes, fines/enforcement (graph facts) | daily |
| Market analyst | everything on prices, revisions, validations | daily, long |
| Regulatory affairs | new documents, consultations, decisions, fines | weekly, quotes first |
| Management / executive | only major items | weekly, 5 lines |
| Trading / desk | price spikes and negative prices, instant, no documents | instant (Teams) |
| Communications | major events + who said what | weekly |

A new person picks a role, or later it is set from their AD group, and gets something useful on day one. They can still change everything.
Effort: about 1 day (data + API endpoint + tests). Mapping from AD groups comes later, with the Teams bot.

## 3. Tracking companies (strictly companies, never people)

The graph and the resolver already hold organisations: 46 today, merged into one bubble per company. A **company profile** is a view over them:
- what it did: fines, consultation responses, decisions about it, auction results, press releases
- each line with its quote, source link and dates, and all names it is known by
- "watch this company": a watch with a `companies` filter, so new facts about it come as alerts

Privacy rule (the challenge asks for this):
- **Companies only.** No person profiles, and person names are not stored as bubbles.
- Example: the E-Control fine on "the managing director of a BSP" is shown as an **event about the company (BSP)**, not about the person. The resolver gets one extra rule: "a person or a role at a company" is not a company, so it is flagged and folded into the event text.

New sources this needs (each goes through the normal approval flow and robots.txt check):
- regelleistung.net: German/European balancing auction results (who won aFRR/FCR capacity)
- Elia's own press and consultation pages (who responded to which consultation)
- company press pages (RSS where possible)
- ACER/CREG enforcement pages (already partly collected)

Effort: profile + watch filter + people rule, 1–1.5 days. Each new source is 0.5–1 day (onboarding agent + approval).

## Recommended order
1. git + first commit (10 min)
2. Channel shape + real Teams alerts (0.5–1 day): the biggest demo win
3. Job-role starter packs (1 day): makes it work for everyone on day one
4. Company profiles + "watch this company" (1–1.5 days) + 1 new source (regelleistung.net)
5. Later: Teams bot for two-way Q&A; WhatsApp for real once Meta access exists
