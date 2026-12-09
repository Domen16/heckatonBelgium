# Personalisation: one setup per colleague

Built on 6 December 2026. The brief's first criterion is relevance: "only what matters for a colleague's product and role". Until now the app had four fixed roles. Each colleague now describes their own work, and the app builds a setup from it. That setup drives their inbox, their news ranking and the chat.

## 1. The ideas, and what we built

| Idea | Verdict | What we built |
|---|---|---|
| The colleague describes their role in words; the model suggests what to track | **Yes.** | One LLM call at onboarding. It picks graphs, anomaly rules, news topics, kinds of news, markets and companies, each with a reason. |
| Also offer options the model is unsure about; the colleague can always change everything | **Yes.** | Every option ends up in one of three groups: *followed*, *suggestions to add* (unchecked, with a reason) or *everything else* (behind "show all"). Each item is tagged with where it came from: AI, Similar, Moves with or You. |
| Use it for notifications and chat | **Yes.** | A personal inbox (thresholds, events, news) and a profile block in the chat prompt. A `my_alerts` tool answers "what did I miss?", and `search_news` takes `for_me`. |
| Track which graphs move together | **Yes, as statistics.** It shows co-movement, not cause. | The correlation of hourly changes over 90 days, after removing each graph's usual daily pattern (otherwise solar and load "move together" because both follow the clock), with lags up to 3 h. Recomputed daily. Used for "moves with" suggestions and a panel in Explorer. |
| Thresholds suggested by the LLM, then edited by the colleague | **Yes, but the LLM never picks the number.** | The LLM picks the graph, the direction and a sensitivity (rare, weekly or daily). Code turns that into a level from 90 days of data and shows how often it would have fired. The colleague edits the number and sees the backtest update. A model inventing "500 MW" would be a figure without a source; the backtest makes the number checkable. |
| Gemini embeddings for categories, news and the profile, to avoid LLMs | **Yes for ranking and matching, no as a replacement for judgement.** | Embeddings (`gemini-embedding-001`, 768 dimensions) for: hints during onboarding; ranking news for each profile; deciding which news becomes an alert; spotting the same story in another language. Embeddings measure "talks about the same thing", not "matters". In our test, "FCR capacity auctions" scored close to "CRM auctions". So the onboarding choice stays with the LLM, and importance stays with the classifier labels. |
| Use Laya for onboarding; pretrain it and train it online as people use the app | **Not for onboarding. "Online learning" yes, without retraining.** | Onboarding happens once per colleague, perhaps 30 times in total: too little data to train on, and one LLM call costs nothing. What learns from use is cheaper and instant. 👍/👎 on news alerts moves the profile's vector towards liked items and away from disliked ones (Rocchio, a standard relevance-feedback method). An alert level that keeps getting 👎 shows a hint to make it rarer. Laya keeps its job of labelling news importance and products, and keeps learning from the Review page. |

## 2. How it works

```
Onboarding  description ──▶ embeddings: similarity to every option (hints)
                         ──▶ LLM (one call): track / maybe + reasons, alert directions + sensitivities
                         ──▶ code: options named in the text are followed; options very close to the text that the LLM skipped
                                   become suggestions; graphs that move with followed graphs become suggestions;
                                   sensitivity → level from data, with a backtest
            colleague edits and saves ──▶ profile, items, alert levels, profile vector

Every 3 min alerts.personal: for each profile
   alert levels   scan new data (1 day back, for late and revised data); a run of crossings counts as one alert, updated while it lasts
   events         serious and critical events of the rules the colleague follows (with the AI briefing on the event page)
   news           score = similarity to the profile vector + small bonuses (tracked product, market, keyword, importance);
                  alert if a tracked company is named, or the score is in this profile's top 10% of the last 30 days
                  and the label is at least the chosen importance (top 5% when unlabelled); same story (cosine ≥ 0.9) only once;
                  at most NEWS_ALERTS_PER_DAY
```

Without an LLM, onboarding falls back to similarity only. Without embeddings, news ranking uses labels and keywords only.

## 3. Checked on real data (6 December)

- **Three roles in onboarding:**
  - **Balancing:** aFRR activations, imbalance price and system imbalance, battery output; aFRR, mFRR, imbalance and storage news; Engie and Centrica. Alert level: imbalance price beyond ±€460/MWh, which would have fired 66 times in 90 days.
  - **Key accounts:** flexibility, storage, CRM, aFRR and mFRR news; consultations and decisions. Alert level: battery output above 690 MW, which would have fired 12 times.
  - **Market design:** CRM and market coupling; legislation and decisions; Belgium, the Netherlands and the EU; ACER, CREG and TenneT; Belgian and Dutch day-ahead prices. "Moves with" added the German (r = +0.87) and French prices.
- **Moves together:** system imbalance and imbalance price −0.55; imbalance price and marginal incremental price +0.73; Belgian and Dutch day-ahead prices +0.88; battery output and imbalance price +0.33; the latest wind forecast follows measured wind by about 2 h.
- **Same story across languages:** Elia's notice on the imbalance price formula in English, Dutch and French scores 0.93–0.96. Unrelated battery stories score 0.54–0.64. All 7 pairs in the archive at 0.9 or above were checked by hand and are the same story. The one pair at 0.88 is two different speeches.
- **Ranking:** for the balancing profile, Elia's imbalance-price-formula notice ranks first in "For me" with no label at all, and its NL and FR versions are folded into it.
- **A fix found by testing:** the first version alerted every item containing a keyword such as "batteries", including DHL's EV logistics in India. Keywords now only nudge the score; only a tracked company bypasses the cut-off.
- **Chat:** "What did I miss since Thursday?" with the balancing profile listed the threshold crossings (781 €/MWh on Thursday 15:15, −1,000 €/MWh on Friday 05:45) and the matching news, all cited, in 6.5 s.

## 4. Privacy

- A profile is a role, not a person: a role title and a description of the work. No names, no e-mail addresses (the API rejects them) and no accounts. The browser keeps the profile id.
- "Delete my profile" removes the profile, its alerts and its embedding.
- The description is sent to the LLM and embedding provider. On Gemini's free tier, Google may use the content and human reviewers may read it. That is one more reason to switch the key to a billing-enabled project before colleagues use it (see `AI-PLAN.md`, section 5).

## 5. Limits and next steps

- **News labels are still the untrained local model's** (50 items). Claude's teacher labels will make "importance" much more reliable, and with it the news alerts.
- **Embedding quota.** The free tier allows about 100 texts a minute and has a daily cap. The first run embedded the 698 archived items in about 8 minutes; new items are embedded every 10 minutes.
- **Delivery:** the inbox lives in the app. Teams or e-mail delivery, and a weekly digest per profile, are next (the brief asks to fit "tools colleagues already use").
- **One-minute graphs** have only a few days of history. Alert levels on them are moved to their 15-minute twin until there is enough data for a backtest.
