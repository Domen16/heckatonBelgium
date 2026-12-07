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

## 1. The decision: statistics detect, rules route, models explain

| Option | Verdict | Why |
|---|---|---|
| Fixed thresholds only | **Kept, not enough.** | They answer "is it above X?" but miss a 1 GW drop in nuclear output that stays inside every level, or prices that stop following the Dutch ones. |
| An LLM agent that looks at the graphs every few minutes | **No, not for detection.** | 52 graphs every 15 minutes is about 5,000 calls a day: far beyond the Gemini quota, and slow. An LLM's "this looks unusual" cannot be backtested, can't say how often it would fire, and may invent numbers. Two runs on the same data can disagree. |
| Laya (the local fine-tuned model) as the detector | **No. Laya keeps labelling news.** | A small language model reading numbers is worse at "did the level shift?" than five lines of statistics, and there is no labelled data to train it on. It is good at reading text: its importance and product labels decide which news reaches an inbox and which news is linked to a change. |
| Statistics calibrated on each graph's own history | **Yes, for detection.** | Cheap: 52 graphs in about 6 seconds, every 15 minutes. Deterministic. Every alert comes with a number that can be checked: "about 1 in 45 days". |
| Plain rules for routing; learning from thumbs | **Yes.** | Who hears about a change depends on what they follow, how rare it is and their feedback, all visible in "why you see this". |
| The chat agent (Gemini with tools) to explain a change | **Yes, on request.** | "Ask why" on any change hands it to the chat. The agent looks up the change and the graphs that move with it, checks forecast errors and searches the news, then answers with citations and charts. It separates what the data show from possible causes ("Interpretation:"). One call when someone asks, not thousands in the background. |

```
 data (every 1-30 min) ─► detectors (every 15 min, all graphs) ─► findings (shared)
                                                                     │
                     profile: follows, sensitivity, muted, thumbs ─► routing (every 3 min) ─► inbox alert
                                                                     │                           │
                          connected graphs + news (labels by Laya) ─► context                "Ask why" ─► chat agent
```

## 2. The six detectors (`backend/app/ai/detectors.py`)

All use hourly averages in Brussels local time, over about 13 months of history.

| Detector | Question | Statistic | Minimum size (to skip rare but tiny changes) |
|---|---|---|---|
| Level shift | Is the average of the last 3 days different from the 4 weeks before? | (mean of 3 days − median of 28 days) ÷ robust spread (MAD) of those 28 days | at least 0.15 standard deviations of the daily averages |
| Wider swings | Are the hour-to-hour changes wider? | log(mean daily swing over 3 days ÷ median over 28 days) | at least 1.4 times wider |
| Steady trend | Has it risen or fallen steadily for 14 days? | Theil–Sen slope × 13 days ÷ standard deviation, and at least 75% of pairs of days agree on the direction | total change at least 0.3 standard deviations |
| Unusual daily pattern | Did one day look different over the hours? | distance between the day's pattern and the usual one (median of the same kind of day: working days, or weekends and Belgian public holidays), ÷ the typical distance | largest hourly gap at least 0.15 standard deviations |
| Long-time high or low | Is this the highest or lowest in N days? | days since an hourly value was this high (or low) | at least 2% of the graph's range above the 30 days before |
| Usual link broke | Do two graphs that move together over 90 days no longer do so? | correlation of hourly changes (daily pattern removed) over 3 days, against its history | at least 0.3 below the usual correlation |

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

**Is it honest?** The admin page re-runs every detector over the last 180 days, treating each day as if it were today. It then counts how often each detector fired against what its rarity promises. Measured on 6 December 2026:

| Detector | 1 in 10 days | 1 in 30 days | 1 in 90 days |
|---|---|---|---|
| Level shift | 0.98 | 1.01 | 1.08 |
| Long-time high or low | 0.59 | 0.56 | 0.81 |
| Steady trend | 0.38 | 0.86 | 1.23 |
| Wider swings | 0.48 | 0.50 | 0.60 |
| Unusual daily pattern | 0.72 | 0.59 | 0.53 |
| Usual link broke | 0.51 | 0.71 | 0.93 |

The table shows how often each detector actually fired, divided by what its rarity promised. 1 means exactly as promised.
- **Level shift is spot on.** It fires as often as its rarity says.
- **Most detectors are quieter than promised.** Their minimum-size rules drop changes that are rare but too small to matter.
- **Steady trend at "1 in 90 days" fires about 20% more often than promised.** Its 14-day windows overlap, and some graphs drift with the season.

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

## 4. Where to see it

- **Inbox:** change alerts carry the detector, the days and a rarity pill. The newest unread one opens by itself with:
  - its chart (the days around the change, with the window shaded and the usual level dashed, or the day's pattern against the usual band);
  - the detail;
  - the rest of the story, what changed at the same time on connected graphs, and the news;
  - "Ask why" and "Open in Explorer".
- **Home:** the inbox card shows changes with their rarity.
- **My setup:** "Changes in your graphs": on or off, the three settings with their 30-day preview, and one switch per detector.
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

## 5. Limits and next steps

- **Hourly resolution.** A 15-minute imbalance spike is averaged into its hour. Spikes stay with the alert levels and anomaly rules, which work on raw values.
- **No cause.** A finding says what changed and how rare it is. Connected changes and news are context, not an explanation. The chat gives possible causes, marked as interpretation, only when asked.
- **News links depend on the labels.** The local classifier has 50 untrained labels so far. Claude teacher labels and colleagues' review will improve which news is attached.
- **Short histories.** FCR results start in September 2026, so their rarity tops out at about 1 in 67 days. The 1-minute graphs wait until they have 60 days.
- **Next:**
  - delivery to Teams or e-mail (one message per alert, the chart as an image);
  - a weekly digest of the rarest changes per profile;
  - with a billing-enabled Gemini key, an optional one-sentence summary per alert written by the LLM and checked against the finding's numbers by the verifier.
