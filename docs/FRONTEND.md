# Frontend: design and the assistant

Redesigned on 6 December 2026. The aim: a colleague opens the app and sees only what matters for their work, in a calm,
consistent interface. They ask the assistant in plain language and get an answer they can check: every figure has a
source, and the charts are drawn from the data, not typed by the model.

## 1. The flow

1. **First visit: "What do you work on?"** A colleague with no profile lands on the welcome screen. They give a role
   title and a few sentences about their work, or pick an example. One LLM call and the embeddings suggest a setup
   (see `PERSONALISATION.md`).
2. **Review.** The setup editor opens with the suggestion: what is followed, suggestions to add, alert levels with
   backtests, each with a reason. "Save and open my dashboard" creates the profile.
3. **Home.** Their graphs as stat tiles and trend charts (alert levels as dashed lines), their inbox, news ranked for
   them, events on their rules, and an ask bar with questions built from their setup.

"Explore without a profile" skips onboarding; Home then shows a general market view.

## 2. The assistant

| Feature | How it works |
|---|---|
| Past chats | A `conversations` table, one per thread, owned by the profile and deleted with it. The server keeps the history: the browser sends only the new question and the conversation id. Earlier answers go back to the model without their citation markers and chart placeholders, because those belong to old tool runs. |
| Live progress | `POST /api/chat/stream` sends server-sent events: `start` (conversation id and title), one `step` per tool call as it finishes, then `done`. The UI turns each step into words ("Searching the news for 'aFRR'"). When the first model is overloaded, the loop restarts on the fallback model, and the step list restarts with it. |
| Formatting | The answer is Markdown (GFM tables, lists, bold), with LaTeX through KaTeX. A formula alone on its line is shown as display maths. Units written as maths ($MW$) are shown as plain text. |
| Charts | A `make_chart` tool reads the database and stores a chart spec; the model places it with `[[chart:N]]`. Kinds: line (up to 6 series, one unit), bar (per hour, day, week, month or weekday: mean, min, max, or hours below / above a level), scatter (two series, hourly averages, Pearson r, least-squares line), histogram (percentiles, median line) and daily profile (average by hour, 10th to 90th percentile band). Charts the model forgets to place are added at the end. |
| Flowcharts | A ```` ```mermaid ```` block, rendered by mermaid on demand (strict security level, no HTML labels) in the app's own colours. If it is not drawn from tool results, the model must introduce it with "Interpretation:". |
| Citations | `[n]` markers become numbered pills; hover shows the source, a click highlights its chip under the answer. Markers the tools did not return are removed, with the space before them. |
| Check | A sentence with a number and no citation is flagged ("2 sentences without a source"). Code blocks, display maths and chart placeholders are skipped; a Markdown table counts as one unit. |
| Feedback | Copy, Useful / Not useful (stored in `feedback`), and "How I got this" with every tool call. |

### Why a chart tool, not a chart drawn by the model
A model writing chart data would be typing numbers without a source. The tool reads the rows itself and returns a
summary (mean, extremes, r, percentiles) that the model describes, with the chart's citation. Different units never
share an axis: the tool refuses and asks for one chart per unit.

## 3. Design rules

- **Layout:** a sidebar (Home, Ask, Inbox; Market: Live market, Explorer, Events, News; Workspace: My setup, Admin,
  where Admin holds the change detectors, news labels and data sources) with the profile and the live-data status at
  the bottom. On phones it becomes a drawer.
- **Type and colour:** the system font; one accent; cool neutrals; light and dark themes stepped separately.
- **Charts** follow the dataviz rules:
  - the validated palette, in fixed slot order
  - 2px lines; bars at most 24px wide with a rounded data end
  - hairline grid; a legend from two series up
  - a crosshair or per-mark tooltip
  - text in text colours, never in the series colour
  - one y-axis
  - a table view for every chat chart
- **Status** is icon plus label (Serious, Critical, Beyond your level), never colour alone.
- **Motion** is short and functional (answers fade in, steps appear), and is turned off under `prefers-reduced-motion`.

## 4. Checked (6 December)

Screenshots of every page in light and dark, on desktop and phone (390 px), and these live questions:

- **"Plot the Belgian imbalance price over the last 3 days and show how it relates to system imbalance"**: a scatter, r = −0.57, every figure cited, 4.7 s.
- **Follow-up in the same conversation, "Now show both of them as line charts… and give the formula"**: two line charts (one per unit) and the Pearson formula in display maths.
- **Three charts in one answer**: hours per day with negative day-ahead prices (none in 30 days, said plainly on the chart), the imbalance price distribution (median 227.84 €/MWh) and the solar and wind daily profile. 3.0 s, every figure cited.
- **"Explain how the Belgian imbalance price is set, as a flowchart"**: a mermaid flowchart. The check flagged 2 sentences that had no source.

## 5. Limits

- The answer text appears when it is complete; only the steps stream. Streaming tokens would need streaming inside
  the tool loop, and the citation check would then change text the colleague is already reading.
- Conversation titles are the first question, shortened: no extra LLM call on the free tier.
- Flash Lite sometimes states general knowledge without a source (for example the imbalance price formula). The check
  flags it, but it cannot verify it; a billing-enabled key and a stronger model would help.
