# Notifications: what changed, and who should hear about it

Built on 6 December 2026. Before this, the inbox only knew fixed alert levels ("imbalance price beyond ±€460/MWh"),
the fixed anomaly rules, and news. Colleagues also want to hear when a graph **behaves differently from its recent
self**, even when no level is crossed:
- a level that shifted over a few days;
- swings that got wider;
- a steady climb;
- a daily pattern that looks wrong;
- a high not seen for months;
- two graphs that normally move together and stopped.

This document records how the app decides that, and why it is built this way.

**Extended on 7 December 2026.** The six detectors became fifteen statistical techniques, some over groups of graphs
per role. Laya, the local model, now triages each change story per colleague: is it important, which specialist
agents should look, and which statistics and plots each one gets. The agents interpret that evidence (and may ask for
more), and a lead agent concludes. Claude labels and colleagues' labels train Laya towards each colleague.

## 1. The decision: statistics detect, Laya triages, agents explain

| Option | Verdict | Why |
|---|---|---|
| Fixed thresholds only | **Kept, not enough.** | They answer "is it above X?" but miss a 1 GW drop in nuclear output that stays inside every level, or prices that stop following the Dutch ones. |
| An LLM agent that looks at the graphs every few minutes | **No, not for detection.** | About 100 graphs every 15 minutes is about 5,000 calls a day: far beyond the Gemini quota, and slow. An LLM's "this looks unusual" cannot be backtested, can't say how often it would fire, and may invent numbers. Two runs on the same data can disagree. |
| Laya (the local fine-tuned model) as the detector | **No.** | A small language model reading numbers is worse at "did the level shift?" than a few lines of statistics, and there is no labelled data to train it on. |
| Statistics calibrated on each graph's own history | **Yes, for detection.** | Cheap: about 100 graphs and 15 techniques in about 13 seconds, every 15 minutes. Deterministic. Every alert comes with a number that can be checked: "about 1 in 45 days". |
| Rules for the first cut; learning from thumbs | **Yes.** | Which changes are candidates for a colleague depends on what they follow, how rare it is and their feedback, all visible in "why you see this". |
| Laya to triage the candidates (7 December) | **Yes, measured in shadow mode first.** | Laya reads a text card: the change story, how rare it is, the colleague's role, graphs and thumbs, outages and news. Judging "does this matter to this person?" from text is what a small model does well, and labels can teach it each colleague's taste. It runs locally, so about 20 calls per run cost nothing. In shadow mode (the default) the rules still decide and Laya's answers are stored next to them, so it can be judged before it decides anything. |
| One Laya for "important?" and "which agents and data?" | **Yes, one call.** | Both answers come from the same card. One model, one prompt, one place to label. A second model would read the same card again. |
| Specialist agents and a lead to explain a change | **Yes, when Laya says it matters** (at most 10 a day), **and on request.** | Each agent is Gemini with read-only tools and a specialty (balancing, prices, grid…). They get the statistics Laya chose (ACF, decomposition, change points, drivers…), can ask for more, and interpret. A lead agent weighs their findings and concludes. Every number they write is checked against the evidence. Agents differ only in their specialty prompt: no extra books or documents. |
| The chat agent to explain a change | **Kept, on request.** | "Ask why" still hands any change to the chat. |

```
 data (every 1-30 min) ─► 15 techniques (every 15 min, ~100 graphs, groups per role) ─► findings (shared)
                                                                                           │
     profile: follows, sensitivity, muted, thumbs ─► candidates, grouped into stories (every 3 min)
                                                                                           │
                                   card: story + colleague + outages + news ─► Laya ─► important? score, reason
                                                                                           │   which agents, which evidence
                                                                                     inbox alert
                                                                                           │
             evidence products (ACF, MSTL, PELT, drivers…) ─► specialist agents (parallel) ─► lead agent ─► conclusion
                                                                                           │   (numbers checked)
                                     thumbs, colleagues' labels, Claude labels ─► training data for Laya
```

## 2. The detectors (`backend/app/ai/detectors.py`, `techniques.py`)

All use hourly averages in Brussels local time, over about 13 months of history.

### The first six

| Detector | Question | Statistic | Minimum size (to skip rare but tiny changes) |
|---|---|---|---|
| Level shift | Is the average of the last 3 days different from the 4 weeks before? | (mean of 3 days − median of 28 days) ÷ robust spread (MAD) of those 28 days | at least 0.15 standard deviations of the daily averages |
| Wider swings | Are the hour-to-hour changes wider? | log(mean daily swing over 3 days ÷ median over 28 days) | at least 1.4 times wider |
| Steady trend | Has it risen or fallen steadily for 14 days? | Theil–Sen slope × 13 days ÷ standard deviation, and at least 75% of pairs of days agree on the direction | total change at least 0.3 standard deviations |
| Unusual daily pattern | Did one day look different over the hours? | distance between the day's pattern and the usual one (median of the same kind of day: working days, or weekends and Belgian public holidays), ÷ the typical distance | largest hourly gap at least 0.15 standard deviations |
| Long-time high or low | Is this the highest or lowest in N days? | days since an hourly value was this high (or low) | at least 2% of the graph's range above the 30 days before |
| Usual link broke | Do two graphs that move together over 90 days no longer do so? | correlation of hourly changes (daily pattern removed) over 3 days, against its history | at least 0.3 below the usual correlation |

Steady trend also reports the Mann–Kendall p-value of the 14 days in its detail.

### Nine more techniques (7 December)

| Technique | Question | Statistic | Runs on |
|---|---|---|---|
| Daily cycle changed | Is the daily up-and-down wider or narrower than usual? | log of the swing of the 7-day average day ÷ the swing of the 28-day one | single graphs, except outages and FCR |
| Lasting step | Did the level jump on one day and stay there for 4 to 14 days? | best split of the last 21 daily averages: two-sample t statistic, weekdays and weekends adjusted | graphs, forecast errors, spreads |
| Different spread of values | Do the last 7 days come from a different distribution? | Wasserstein distance between 25 quantiles of the last 7 days and of the 28 before, ÷ interquartile range | graphs, forecast errors, spreads |
| Outside the usual range | Is a day far from what is usual for those hours of the week? | robust z against the median and MAD of the same hour of the week over 8 weeks | graphs |
| More extreme hours | Are there more hours in the tails? | hours beyond the 2.5% tails of the year before, counted over 7 days | graphs, forecast errors, spreads |
| Persistence changed | Do deviations last longer (or fade faster) than usual? | lag-1 autocorrelation of the residuals from the weekly baseline, Fisher z | imbalance, 1-minute balancing, prices, flows, forecast errors |
| Apart from fundamentals | Is the price far from what its drivers explain? | ridge regression of the daily price on its drivers over 90 days; today's residual in standard deviations | Belgian, French and Dutch day-ahead price |
| Price coupling changed | Do Belgium and a neighbour share one price less (or more) often? | share of hours with \|BE − X\| ≤ 0.05 €/MWh over 7 days | Belgium with the Netherlands, France and Germany |
| Unusual combination | Is the combination of a role's graphs unusual, even if none is unusual alone? | Mahalanobis distance of the day's vector against 90 days of the same kind of day (shrunk covariance), −log10 of the chi-square tail | one group per role (below) |

Drivers of the price models: residual load in Belgium (load − wind − solar), French nuclear output, German and Dutch
wind output for Belgium; French nuclear, wind and solar for France; Dutch wind and solar and German wind for the
Netherlands.

**Groups per role** (`ROLE_PACKS` in `techniques.py`). Each group is checked as one vector, and names the agent that
knows it best:

| Group | Graphs | Agent |
|---|---|---|
| Balancing | system imbalance, imbalance price, MIP, MDP, ACE | Balancing analyst |
| Day-ahead prices | Belgium, Netherlands, France, Germany-Luxembourg | Day-ahead price analyst |
| Renewables and load | Belgian wind, solar, load; German and Dutch wind | Renewables and forecasting analyst |
| Cross-border flows | Belgium with France, the Netherlands, Germany, the UK, Luxembourg | Grid, flows and outages analyst |
| Reserves | FCR prices (BE and cross-border), FCR demand, aFRR up and down | Reserves analyst |
| Neighbours' supply | French nuclear and hydro, German wind, lignite and gas, Dutch gas | Grid, flows and outages analyst |

A role-specific technique is added in `techniques.py`: write a function that takes the shared context and returns
hits, add it to `TECHNIQUES` and `SINGLE` (or `MULTI` for a group), and say in `for_series` which graphs it runs on.
Calibration, grouping into stories, routing and the admin page pick it up without other changes.

They run on:
- **Single graphs:** every graph with 60 days of history and data in the last week. The 1-minute graphs join once they have the history. Forecast graphs are only checked for record highs or lows on the coming day.
- **Forecast errors:** wind, solar and load, measured minus day-ahead forecast. A shift here means "the forecast has been biased for 3 days".
- **Price spreads:** Belgium minus the Netherlands, France and Germany.
- **Pairs:** pairs of prices, and pairs of imbalance graphs, that move together (|r| ≥ 0.5). Other strongly linked pairs are mostly one quantity from two sources, such as Elia wind and wind in generation by fuel. A break there would be a data problem, not market news.

### Calibration: one scale for everything

Each statistic is computed for **every day of the history**, and today's value is ranked against it.

"About 1 in N days" = (days in history + 1) ÷ (days at least as extreme + 1).

A value beyond everything in the history says so: "not seen in 397 days". This gives every graph and every detector the
same unit, so a colleague sets one dial ("tell me about things rarer than about once a month") instead of 52 × 6
thresholds.

**Is it honest?** The admin page re-runs every detector over the last 180 days, treating each day as if it were today. It then counts how often each detector fired against what its rarity promises. Measured on 7 December 2026:

| Detector | 1 in 10 days | 1 in 30 days | 1 in 90 days |
|---|---|---|---|
| Level shift | 1.03 | 1.10 | 1.33 |
| Long-time high or low | 0.67 | 0.67 | 1.07 |
| Steady trend | 0.60 | 1.08 | 1.48 |
| Wider swings | 0.50 | 0.53 | 0.67 |
| Unusual daily pattern | 0.72 | 0.66 | 0.60 |
| Usual link broke | 0.38 | 0.53 | 0.70 |
| Daily cycle changed | 0.49 | 0.55 | 0.62 |
| Lasting step | 1.06 | 1.35 | 2.11 |
| Different spread of values | 0.84 | 0.91 | 1.41 |
| Outside the usual range | 0.79 | 0.99 | 1.10 |
| More extreme hours | 0.81 | 1.29 | 2.17 |
| Persistence changed | 0.25 | 0.27 | 0.29 |
| Apart from fundamentals | 1.15 | 1.19 | 1.50 |
| Price coupling changed | 0.80 | 2.06 | 3.42 |
| Unusual combination | 1.44 | 1.31 | 1.42 |

The table shows how often each detector actually fired, divided by what its rarity promised. 1 means exactly as promised.
- **Most are close to the promise or quieter.** Minimum-size rules drop changes that are rare but too small to matter, which is why persistence and wider swings fire less.
- **At "1 in 90 days", four fire clearly more often than promised:**
  - price coupling changed (3.4×): coupling between Belgium and its neighbours changed regime this autumn, so the history is not one stable distribution;
  - more extreme hours (2.2×) and lasting step (2.1×): their 7- and 21-day windows overlap from day to day, and the rare tail rests on few days;
  - steady trend (1.5×): some graphs drift with the season.
  Colleagues on "Only rare" therefore see these somewhat more often than the setting says. The numbers are live on the admin page.

### Findings are shared, and grouped in time

A detector that fires on consecutive days (a shift stays visible for 3 days) produces one finding. The finding covers
all those days and keeps the text of its rarest day. Findings rarer than about 1 in 7 days are stored in `findings`
for everyone. The first run looks back 45 days; later runs re-evaluate the last 21 days, so late or revised data are
taken into account.

## 3. Routing to a profile (`backend/app/ai/notify.py`, `run_changes`)

A change reaches a colleague when all of these hold:

1. **It concerns their graphs.**
   - A graph they follow counts directly, including the same quantity from another source (r ≥ 0.98).
   - A graph only suggested to them, or one that moves with a followed graph (|r| ≥ 0.6), must be **3 times rarer**.
2. **It is rare enough for their setting.**
   - "Only rare": about 1 in 90 days.
   - "Normal": about 1 in 30 days.
   - "More": about 1 in 10 days.
   - My setup shows how many alerts each setting would have sent in the last 30 days, with examples, before they choose.
3. **The detector is not muted** in their setup.
4. **Their thumbs allow it.**
   - Each net "Not for me" on that detector and graph makes the bar 1.6 times higher (capped at 5×), and each net "Useful" lowers it.
   - A smaller factor applies to the detector across all graphs.
   - "Why you see this" says when feedback changed the bar.
5. **The daily cap is not reached.** At most 6 new change alerts a day (`CHANGE_ALERTS_PER_DAY`), counted after grouping; the rarest stories go first.

**One alert per story.** Before routing, the changes that pass a profile's bar are grouped into stories. Two changes
belong to the same story when they share a graph (a spread includes the Belgian price) and their days overlap, give or
take one day. Grouping is transitive: the Dutch record, the Belgian shift and the Belgium–Netherlands spread end up
together through the spread.
- **The headline** is the rarest change, capped at "rarer than once a year" so that two records that are both "not seen in 397 days" don't tie arbitrarily. Ties go to a graph the colleague follows directly, then to a single graph over a spread or a pair.
- **A story that overlaps an alert already sent** (same changes, or the same graphs in the same days) joins it instead of opening a new one. The headline is swapped when the new change is rarer. If it becomes at least twice as rare, the alert is marked unread again.
- **The rest of the story** is listed under the alert as "Part of the same story", rarest first.

On 3 December, for a colleague who follows the Belgian and Dutch day-ahead prices with the setting "More", this turned
17 changes into one alert. The headline is the Dutch price at 901 €/MWh, highest in 397 days. Under it: the record
spreads to Germany and the Netherlands, the German and French records, the Belgian price up 175 €/MWh over three days,
and the rest. Before grouping was transitive, the same evening produced four separate price alerts for one colleague.

**Context, computed when the alert is made:**
- **At the same time on connected graphs:** up to four other changes from the same days, on graphs that share a series, move together (|r| ≥ 0.4) or belong to the same category. This is where "connections between graphs" show up.
- **Power plants unavailable in those days** (with `ENTSOE_TOKEN`): outage reports from the ENTSO-E Transparency Platform for the graph's country; for Belgian prices, imbalance and flows also France and the Netherlands. Unplanned outages active in those days come first, then planned ones that began or ended then, largest first. Long outages (construction, closure) only when they began in those days. The event briefings get the same from the outages analyst.
- **News from those days:** ranked by the event news scout, with topics and products chosen for the graph's category. Only items that match a product or a keyword group are kept: being important that week is not enough.

With Laya on, the candidates are gathered with a bar 3 times lower (`LAYA_RELAX`), so that Laya can let through a story
the rules would miss. The rules' own answer is kept with each decision.

## 4. Laya: triage and routing (`backend/app/ai/laya.py`)

For each new story and colleague, Laya reads one **card** and answers with one JSON object. The card has four parts:
- **Colleague:** the role, the graphs followed, the rarity setting, recent thumbs on similar alerts, alerts already sent today.
- **Change story:** the headline change with its rarity and detail, the rest of the story, changes at the same time on connected graphs, outages and news.
- **Specialist agents:** id, name and specialty of each enabled agent.
- **Evidence products:** id and one line for each statistic or plot an agent can get.

The answer: `important` (true or false), `score` (0–100), `reason` (one sentence for the colleague), and up to three
`agents`, each with 1–4 evidence products and one question.

| Mode (`LAYA_MODE`, or Admin → Laya) | Who decides | Laya |
|---|---|---|
| `rules` | the rarity rules | not asked; agents are picked by graph category |
| `shadow` (default) | the rarity rules | asked; its answer is stored and compared with the rules |
| `live` | Laya | decides who is told, which agents look and what evidence they get; if it does not answer, the rules decide |

Laya is [convaiinnovations/laya](https://huggingface.co/convaiinnovations/laya) (`LAYA_API=laya`), a decision
model: it reads the card and answers typed questions with calibrated probabilities instead of writing text. We ask it
three kinds of question: send it to this colleague (yes or no), how important (four levels), and, per specialist,
should they look. Its reader (Qwen3.5 0.8B, frozen) stays as shipped; small heads fitted on our labels sit on top
(section 7). `training/laya/serve_laya.py` serves it on the Mac, where it can use the GPU; the app calls
`POST $LAYA_URL/decide`. Laya writes no text, so the reason and each specialist's question come from templates, and
the evidence from the technique, as in the rules. `LAYA_API=openai` still accepts any OpenAI-compatible server with a
generative model that writes the whole JSON answer.

A call takes about 10 seconds on the M1 Pro, so it runs in the background job and is capped at 20 calls per colleague
and run (`LAYA_MAX_PER_RUN`). Every decision is stored in `laya_decisions` with the card, the raw answer and the time.

**First measurement (7 December, untrained Llama 3.1, 10 decisions):** it called every story important with a score
of 80 or 90 and agreed with the rules on 50–56%. Its routing was sensible: balancing analyst for imbalance, the
day-ahead analyst for prices, the news analyst when there were outages. Its importance judgement is not usable
untrained, which is why it stays in shadow mode until it is trained on labels (section 7).

## 5. Evidence products (`backend/app/ai/evidence.py`)

Computed on demand from the database for the series of the change (or any series an agent asks for). Each product returns
a short text, its numbers and charts in the chat's chart format, so the inbox shows exactly what the agents read.

| Id | Title | What it holds |
|---|---|---|
| `window` | The graph around the change | hourly values over the change and the 2 weeks before, against the 4 weeks before |
| `decomposition` | Trend and cycles (MSTL) | 8 weeks split into trend, daily cycle, weekly cycle and the rest; which part changed |
| `acf` | Autocorrelation (ACF and PACF) | lags 1–168 hours, last 14 days against the 8 weeks before |
| `distribution` | Distribution of values | percentiles, histogram, skew, Kolmogorov–Smirnov test |
| `daily_profile` | Average day | average by hour, last 7 days against the 4 weeks before |
| `changepoints` | Change points (PELT) | level segments of the daily average over 120 days |
| `band` | Usual range for the time of week | last 14 days against the 10th–90th percentile of the same hour of the week |
| `correlations` | Linked graphs | correlation of hourly changes, 7 days against 90, and which graph leads |
| `drivers` | Drivers (regression) | price on residual load and neighbours' supply; imbalance on forecast errors; flows on price spreads; each driver's share of the change |
| `related_changes` | Other changes in those days | the detectors' findings on other graphs |
| `outages` | Power plant outages | unplanned and starting or ending planned outages, Belgium and neighbours |
| `news` | News from those days | the same filter as the inbox |
| `history` | Earlier episodes | earlier findings on this graph in 13 months |

## 6. Specialist agents and the lead (`agents.py`, `investigate.py`)

Seven agents are built in: balancing; day-ahead prices; renewables and forecasting; grid, flows and outages;
reserves and ancillary services; news and regulation; and a time-series statistician. Colleagues add their own in
Admin → Agents. An agent is a role, not a person: a name, a specialty (its whole role prompt) and the graph categories
it covers, used when Laya is off. Names with an e-mail address are refused. All agents are the same model (Gemini)
with the same read-only tools (data, series list, news, outages, evidence); they differ only in their specialty.

An **investigation** starts when Laya says a story is important (at most `INVESTIGATIONS_PER_DAY`, 10 by default),
or when someone presses "Investigate" under an alert:
1. The evidence products Laya chose are computed once and numbered as sources; the change itself is source [1].
2. The agents run in parallel, up to 3 tool steps each (`AGENT_MAX_STEPS`). They first ask for what they miss (for example the ACF of a linked graph), then write: what the data show, their interpretation, and what they cannot tell, citing [n].
3. The lead agent reads the change and the agents' findings and returns a headline, what happened, causes with a confidence each, what the evidence does not explain, disagreements between agents and what to watch next.
4. Every number in the agents' and the lead's text is looked up in the evidence, the tool results and the finding. Numbers that appear nowhere are listed under the conclusion as unverified.

Measured on 7 December on five real alerts: 6 to 51 seconds per investigation with Gemini 3.1 Flash-Lite (3.8 Flash
timed out and the fallback took over). The agents used `get_evidence`, `list_series` and `search_news`. The number
check:
- two passed;
- two were flagged only for citation markers ("[3]" read as a number), now excluded; the re-run passed;
- one was rightly flagged. An agent dated the change "6 December 2020" (6 December was a Sunday in 2020 too, and the change block showed no year), and another counted "83 hours" that appear in no evidence. The change block now carries the dates with the year, and the re-run passed.

## 7. Training Laya (`laya_label.py`, Admin → Laya)

Labels have three sources, in order of trust:
1. **Colleagues** (Admin → Laya): important or not, which agents should have looked, one sentence why. This is the gold standard, and the test set is made only of these labels.
2. **Thumbs** on alerts: "Useful" counts as important, "Not for me" as not important, for that colleague.
3. **Claude** as teacher: `python -m app.ai.laya_label --build 30` collects the cards of the last 30 days (including stories the rules did not send); Claude answers each card with the same system prompt through the Batch API. `--dry-run` shows the cost first. It needs `ANTHROPIC_API_KEY`.

`training/get_data.sh` downloads the labelled cards (`GET /api/ai/training-data`), and `training/laya/fit_laya.py`
fits one head per question on them, calibrates on a held-out quarter, and scores Laya against the rules on the
validation cards (see `training/README.md`). Colleagues' labels and thumbs make it personal: the card includes the
colleague's role and feedback, so the same story can be important for one and not for another. Admin → Laya shows
how often Laya agrees with each source, with disagreements first in the label queue.

## 8. News through Laya (`backend/app/ai/news_laya.py`)

Every few minutes (`laya.news` in the collector, `LAYA_NEWS_PER_RUN` items, newest first, from the last
`LAYA_NEWS_DAYS` days) each new news item goes through Laya:

```
new news item ─► card: source kind, source, language, date, title, text (the item alone)
              ─► Laya, one question: about electricity or energy?            (general news mostly stops here)
              ─► Laya, the rest (energy, regulator and TSO sources always get here):
                   topic · timing (already happened / announced for later / background) · importance (0–3)
                   region (Belgium / a neighbour / the EU / elsewhere)
                   which data it could move: prices, balancing, renewables, load, flows, outages, reserves
                   should the agents check the data? · per role profile: tell them now?
              ─► news_decisions
              ─► check the data? every condition must hold:
                   Laya ≥ 50% sure · Belgium, a neighbour or the EU · not background · some data ≥ 50% · importance ≥ low
                 yes ─► investigation: the news analyst and the specialists for that data (at most 3), starting from
                        that data's graph around the publication date (or the last two days, for news announced for later)
                        "already happened": has it shown up in the data? where, when, how much, or nothing visible
                        "announced": what will it change, when and by how much; what to watch
                        the lead concludes with an impact: already visible · expected · none visible · unclear
              ─► tell: a role is told when Laya is ≥ 50% sure, the news is about Belgium, a neighbour or the EU,
                       and of at least medium importance (live mode only; at most NEWS_ALERTS_PER_DAY per profile)
```

The card holds the item alone. With the market data of the moment in the card, the shipped model called every item
"about power", so the data is left to the agents, who read it when they check.

| Mode (`LAYA_NEWS_MODE`, or Admin → Laya → News) | What happens |
|---|---|
| `off` | Laya does not read the news. The rule-based news alerts are unchanged. |
| `shadow` (default) | Every item is classified and stored; the agents check the data when Laya says so (at most `NEWS_INVESTIGATIONS_PER_DAY`, 6 by default). Nothing is sent. |
| `live` | As shadow, and the roles Laya picks get a news alert (held 15 minutes, like other news alerts). |

**Training.** Labels for these questions are kept in `news_laya_labels`, one per item and labeller (`claude` as
teacher; a colleague's label wins). `python -m app.ai.news_laya --export` writes the fitting rows, and `--questions`
writes the questions, into `training/data/`. `fit_laya.py` then fits the news heads in the same run as the triage
heads (one quarter of the items by id is held out to score them; colleagues' labels will be the test set). Admin →
Laya shows the fitted news heads against the shipped model on those items.

## 9. Where to see it

- **Inbox:** change alerts carry the detector, the days and a rarity pill. The newest unread one opens by itself with:
  - its chart (the days around the change, with the window shaded and the usual level dashed, or the day's pattern against the usual band);
  - the detail;
  - the rest of the story, what changed at the same time on connected graphs, and the news;
  - "Ask why" and "Open in Explorer".
- **Home:** the inbox card shows changes with their rarity.
- **My setup:** "Changes in your graphs": on or off, the three settings with their 30-day preview, and one switch per detector.
- **Inbox, under each change alert:** "Analysis by the specialist agents": Laya's verdict and plan, the lead's conclusion with cited sources, each agent's findings, and every chart of the evidence they read. "Investigate with the agents" starts one by hand.
- **Admin → Pipeline:** every story end to end: the changes that triggered it (with the chart), the card sent to Laya, Laya's answer and probabilities next to the rules and the labels, each agent's full output, and the lead's response with its evidence and the full JSON. "Ask Laya again and run its agents" runs a stored story through the current Laya as a new trace (mode `rerun`); those traces never decide what reaches an inbox.
- **Admin → Pipeline → News:** every news item through Laya: the item and the card, every answer with its probability next to Claude's and colleagues' labels, the data it could move and the roles it would tell (as bars against the 50% line), the check decision with each condition, the alerts sent, each agent's output and the lead's response with its impact badge. "Ask Laya again" classifies the item afresh (mode `rerun`); "Have the agents check the data" starts a check by hand.
- **Admin → Laya:** the mode (and the news mode), how each Laya model compares with the rules, Claude and colleagues, the fitted model against the rules on held-out cards, the questions Laya answers, and the label queue.
- **Admin → Agents:** the built-in specialists and your own; add, edit, switch off.
- **Admin → Change detectors:**
  - the pipeline;
  - counts and the last run, with "Run the detectors now";
  - the live calibration table;
  - every finding, filterable by detector, rarity, period and text, each with its chart.
- **Chat:**
  - `what_changed` lists findings with citations;
  - `outages` lists power plant outages (now, coming up, ended, or in a window) with the report as source;
  - `my_alerts` includes change alerts;
  - rule 13 tells the agent how to explain a change.

## 10. Limits and next steps

- **Hourly resolution.** A 15-minute imbalance spike is averaged into its hour. Spikes stay with the alert levels and anomaly rules, which work on raw values.
- **Causes are interpretations.** A finding says what changed and how rare it is. The agents propose causes with a confidence and say what the evidence does not explain; a co-movement in the evidence is not proof.
- **Laya is untrained.** Until it has labels it says "important" to almost everything; keep it in shadow mode and label the queue.
- **News links depend on the labels.** The local classifier has 50 untrained labels so far. Claude teacher labels and colleagues' review will improve which news is attached.
- **Short histories.** FCR results start in September 2026, so their rarity tops out at about 1 in 67 days. The 1-minute graphs wait until they have 60 days.
- **Next:**
  - delivery to Teams or e-mail (one message per alert, the chart as an image);
  - a weekly digest of the rarest changes per profile;
  - with a billing-enabled Gemini key, an optional one-sentence summary per alert written by the LLM and checked against the finding's numbers by the verifier.
