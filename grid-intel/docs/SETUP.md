# Setup: from a fresh clone to a running app with data

This guide takes you from `git clone` to a working Grid Intel on your own machine. It covers:
- which keys to add, and where to get them;
- how the data arrives;
- how to check that everything works.

All market data is public and needs no key. The keys only switch on the AI features.

## 1. What you need

- **Docker:** Docker Desktop (Mac or Windows) or Docker Engine with Compose v2 (Linux).
- **Git.**
- **About 3 GB of free disk:** about 0.6 GB of database for three years of history, plus the images.
- **Only for training the local news classifier:** a Mac with Apple Silicon. See [training/README.md](../training/README.md).

## 2. Start it

```bash
git clone <this repository's URL> grid-intel
cd grid-intel
cp .env.example .env
openssl rand -hex 16                  # paste the result into .env as POSTGRES_PASSWORD
docker compose up -d --build          # first build: a few minutes
open http://localhost:8080            # Linux/Windows: open the address in a browser
```

**Set the password before the first start.** The database is created with whatever `POSTGRES_PASSWORD` says at that
moment. To change it later, either reset the database with `docker compose down -v` (this deletes all data) or change
the user's password in Postgres.

**Ports.** The web UI uses 8080 and Postgres uses 5433 (on 127.0.0.1 only). If either is taken, change `WEB_PORT` or
`DB_PORT` in `.env`.

## 3. Keys: what to add to `.env`

`.env` is git-ignored. **Never commit it, and never paste keys into issues or chat.** If a key leaks, revoke it at the
provider and create a new one.

| Variable | Needed? | What it switches on | Without it | Where to get it |
|---|---|---|---|---|
| `POSTGRES_PASSWORD` | **Yes** | the database | – | any random string: `openssl rand -hex 16` |
| `GEMINI_API_KEY` | **Recommended** | chat, written briefings, onboarding suggestions from a role description, embeddings (news ranked for each profile) | Facts only: data, anomaly events, change alerts, news and the inbox all work. Chat and briefings are off, and onboarding suggests nothing, so colleagues pick their graphs in My setup. | [Google AI Studio → API keys](https://aistudio.google.com/apikey). Create the key in a Google Cloud project **with billing enabled** (see below). |
| `ANTHROPIC_API_KEY` | Optional | Claude as the teacher that labels news for the local classifier (`python -m app.ai.label_claude`) and Laya's triage cards (`python -m app.ai.laya_label`); also chat and briefings when there is no Gemini key | No teacher labels, so the local model can only learn from colleagues' labels and thumbs | [Claude Console → API keys](https://console.anthropic.com/settings/keys). To run the labeller from your laptop outside Docker, `ant auth login` works instead of a key. |
| `ENTSOE_TOKEN` | **Recommended** | power plant outages (REMIT) for Belgium, France, the Netherlands and Germany: the Outages page, outages in change alerts and event briefings, the `forced_outage` rule and the chat's outages tool. Also the neighbours' generation per fuel (French nuclear, German wind, ...) as graphs, and a cross-check of the Belgian day-ahead price | No Outages page, no outage context, no neighbour generation; everything else works | Register at [transparency.entsoe.eu](https://transparency.entsoe.eu). Then e-mail transparency@entsoe.eu with the subject "Restful API access" and your account e-mail. Once access is granted (it can take a few days), create the token under My Account Settings → Web API Security Token. |
| `CLASSIFIER_URL`, `CLASSIFIER_MODEL` | Optional | a local model that labels news by importance and product | News is still collected and ranked, but without local labels | **Untrained baseline:** install [Ollama](https://ollama.com), run `ollama pull llama3.1`, then set `CLASSIFIER_URL=http://host.docker.internal:11434/v1`. **Fine-tuned model:** see [training/README.md](../training/README.md). |
| `LAYA_API`, `LAYA_URL`, `LAYA_MODEL`, `LAYA_MODE` | Optional | Laya, the local model that triages each change story per colleague and picks the specialist agents. It is [convaiinnovations/laya](https://huggingface.co/convaiinnovations/laya) with heads fitted on our labels, served on this Mac on port 8765, in `shadow` mode (the rules still decide; Laya's answers are stored and compared). Switch modes in Admin → Laya. | The rarity rules decide alone, and agents are picked by graph category | Fit and serve it as in [training/README.md](../training/README.md#laya); see [NOTIFICATIONS.md](NOTIFICATIONS.md#4-laya-triage-and-routing-backendappailayapy). `LAYA_API=openai` takes any OpenAI-compatible server instead. |

**Why billing for Gemini?** Gemini's terms allow only Paid Services for apps used by people in the EEA, and free-tier
prompts may be read by Google's reviewers. The free tier also runs out quickly: Gemini 3.8 Flash allows 5 calls a
minute and 20 a day, and one chat answer takes 2 to 5 calls. With a free key the app falls back to
`gemini-3.1-flash-lite` (500 calls a day), which is enough to try things, not to demo.

**After editing `.env`**, run `docker compose up -d`. Compose recreates the containers whose settings changed.

**Check the keys.** http://localhost:8080/api/ai/status shows which LLM provider and model are active, and whether
the local classifier is reachable; http://localhost:8080/api/laya shows whether Laya is reachable and its mode. The key
values are never shown.

**The specialist agents** use the Gemini key. They investigate at most 10 stories a day on their own
(`INVESTIGATIONS_PER_DAY`), each a few Gemini calls; set `INVESTIGATE_AUTO=0` to run them only when someone presses
"Investigate" under an alert.

The other settings (alert thresholds, backfill start, caps per day) are listed in the README under
[Configuration](../README.md#configuration-env). The defaults are fine.

## 4. Getting the data

Everything is collected automatically by the `collector` container from public sources. There is nothing to download
by hand.

| Data | How it arrives | How long |
|---|---|---|
| Live values (imbalance, load, wind, solar, flows, prices) | polled every 1 to 30 minutes | first values within about a minute |
| History from `BACKFILL_START` (default 1 Jan 2024) | backfill in the background, newest months first; it resumes after a restart | 15 to 30 minutes for the main series |
| FCR auction results | one request per day of history, for the last `FCR_BACKFILL_DAYS` (default 90) | a few minutes |
| News | RSS/Atom feeds and Elia's open-data news, every 15 minutes | Feeds only list recent items, so the news archive grows from the day you start. |
| 1-minute balancing data | Elia publishes only the current day | History builds up only while the collector runs. Leave it running. |
| Power plant outages (with `ENTSOE_TOKEN`) | new and changed reports every 15 minutes; the history (last 400 days and next 60) in 30-day windows, the countries taking turns | about an hour; the Outages page says when a country's figures are still incomplete |
| Neighbours' generation per fuel (with `ENTSOE_TOKEN`) | every 30 minutes; history from `BACKFILL_START`, one month per request | about an hour per country (the platform answers slowly) |
| Links between graphs | recomputed daily from the history | after the backfill |
| Change detectors | every 15 minutes, once a graph has about two months of history | right after the backfill. To run them at once, use **Run now** on Admin → Change detectors. |

**Follow the progress:**
- In the app: Admin → Data sources shows every collector job (last run, errors, message) and the backfill progress per source.
- In the terminal: `docker compose logs -f collector`.
- In the database:
  ```bash
  source .env && psql "postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@localhost:$DB_PORT/$POSTGRES_DB" \
    -c "SELECT series_id, min(ts)::date, max(ts), count(*) FROM observations GROUP BY 1 ORDER BY 1"
  ```

**More history.** Set `BACKFILL_START` to an earlier date (Elia data reaches back to 2015) and run
`docker compose up -d`. The backfill continues from where it is.

### Shortcut: copy a teammate's database

The 1-minute data and the news archive exist only on machines that have been running. A teammate's database gives
you all of it at once, together with labels, profiles and findings. These commands were not tested end to end in this
repository; they are the standard Postgres dump and restore.

```bash
# On the machine that has the data (writes a file; share it privately, never commit it):
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > gridintel.dump

# On your machine, before the app has filled the database:
docker compose up -d db
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner' < gridintel.dump
docker compose up -d --build
```

If your app already started and created tables, stop it first with `docker compose stop api collector`. Then add
`--clean --if-exists` to `pg_restore`. `*.dump` is git-ignored.

## 5. Check that it works

1. **Home** (http://localhost:8080): the welcome screen asks for a role description. Without a Gemini key, choose
   "Explore without a profile", or create the profile and pick graphs in My setup.
2. **Live market:** tiles with values from the last hour.
3. **Explorer:** pick a graph and a range from 2024. If the line has gaps, the backfill is still running.
4. **Admin → Data sources:** every collector job has a recent last success, and the backfill table moves towards its target.
5. **Ask** (needs an LLM key): "What did day-ahead prices do this week?" should answer with a chart and numbered
   sources.

## 6. Everyday commands

```bash
docker compose ps                      # what is running
docker compose logs -f api collector   # logs
docker compose up -d --build           # after pulling new code
docker compose down                    # stop; the data stays in the pgdata volume
docker compose down -v                 # stop and DELETE all data
```

## 7. Troubleshooting

- **The page loads but shows no data:** the collector may still be starting. Check `docker compose logs collector`.
- **Chat says no LLM is configured:** the key is missing from `.env`, or the containers were not recreated. Run `docker compose up -d`.
- **Chat answers slowly, or reports 429 or 503:** Gemini quota or capacity. The app tries the fallback models and skips a failing model for a while. A billing-enabled key fixes the quota.
- **A source keeps failing:** the publisher may be down or may have changed its format. Admin → Data sources shows the job's status and message.
- **Collection rules:** the collectors never work around a site that blocks automated clients. Elia's website, EPEX SPOT and Euractiv are deliberately not collected.
