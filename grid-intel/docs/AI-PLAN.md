# The AI layer: what we build, and why

This note checks the AI design against Elia's brief. It also records what was built on 5 December 2026 and what is left for the hackathon (9–11 December).

## 1. Do the ideas fit what Elia asked for?

The brief asks for an assistant that "flags what matters, answers questions on demand and prepares short briefings". Judging weighs three things first:

- **Relevance:** only what matters for a colleague's product and role.
- **Reliability:** a source and a date for every statement, a low error rate, and saying so when the assistant does not know.
- **Usefulness:** output a colleague can put straight into an analysis or a meeting.

The brief names "one generalist agent versus a team of specialised agents, for example for collection, verification and writing" as a design choice. So a team of agents is in scope. The question is which parts need a language model.

| Idea | Verdict | What we built instead, or as well |
|---|---|---|
| A small agent for each graph or anomaly detector | **Yes to specialists, no to an LLM for each one.** The brief scores errors in figures, dates and names. A model that reads a time series and writes the numbers will eventually copy one wrong. | One specialist analyst per signal family: balancing, prices, renewables, load, generation, reserves and history. Each is plain code. It reads its own series and returns numbered facts, each with its source and data quality. They run only when a rule fires, so they cost nothing and are instant. |
| Agents that combine the analysis with the news | **Yes.** This is the "connects news to market data" innovation the brief mentions. | A **news scout** ranks the news around each event by the classifier's labels, keywords in four languages and timing. It counts the same story once. A **writer** (the LLM) turns the facts and news into a short alert. A **verifier** (code) drops any sentence without a source and any number that is not in what the sentence cites. If something is dropped, the writer gets one retry. |
| Label data with the Claude API to train the local model | **Yes.** This is teacher–student distillation, a standard way to get a small model's labels close to a large one's. | `python -m app.ai.label_claude` uses the Message Batches API (half price) with structured outputs, so every label matches the schema. Colleagues' labels from the Review page are the gold test set. |
| LoRA | **Yes.** | QLoRA on a 4-bit 4B model with MLX fits the M1 Pro's 16 GB. Config and scripts are in `training/`. |
| RLHF | **Not as PPO. Yes as "learning from colleagues' feedback".** See section 4. | 👍/👎 everywhere, a Review page for corrections, corrections that override labels, a gold test set, and DPO pairs from corrections (`training/dpo.sh`). |
| Free Gemini for chat | **No for anything Elia staff use.** See section 5. | The same code with a key from a Google Cloud project that has billing on, or Claude, switched by one environment variable. |

## 2. Pipeline

```
Market watcher (9 rules, code) ── event ──▶ Analysts (code, per signal family) ── facts F1…Fn, each with source + quality
                                             │
                                             ▼
News collector ─▶ Local classifier (Qwen 4B + LoRA, on the laptop) ─▶ labels ─▶ News scout (code) ── news N1…Nk
                                                                                       │
                                                       Writer (LLM: Gemini or Claude) ◀┘  one call; retry once if rejected
                                                                 │
                                                       Verifier (code): sources exist, numbers match ─▶ Briefing on the event page
                                                                                                        (next: Teams or email alert)

Chat: one LLM + 6 read-only tools (series stats, latest values, events, event briefing, news search, series list).
      Every tool result carries a citation marker [n] → title, link, date. Code then checks the markers and flags
      sentences with figures but no source.
```

Only two steps use a hosted LLM: the writer and the chat. Everything that produces a number is code, so the numbers can be tested.

**Example, event 675** (9 Nov 2026, facts-only, real data): the facts say system imbalance −1,440 MW at 20:15, an imbalance price of 534–1,234 €/MWh, wind 26 MW below forecast, and the last more extreme case on 29 Jun 2024. For the news, the briefing says plainly that nothing in the feeds matches. Saying that is part of the reliability criterion.

## 3. How this maps to the judging criteria and the brief's measures

| Brief | How we meet it | How we measure it |
|---|---|---|
| Traceability: toward 100% | Facts carry source links. The writer's sentences must cite. Chat answers cite tool results. | Verifier report per briefing ("kept / dropped"); chat check "all figures sourced"; both are stored. |
| Accuracy: toward 0 errors | Numbers come from SQL, not the model. The verifier rejects any number not in the cited fact. | A test-question set (to write on day 1), plus the chat logs, scored by hand. |
| Relevance | Role filters (balancing, flexibility, market design, key accounts) on classifier labels. 👍/👎 on items. | Review page: agreement of the local model and Claude with colleagues. Feedback counts. |
| Novelty control | One story from several outlets is shown once. A "New" marker shows items since the last visit. | Count duplicates shown as new on a test day. |
| Speed | The analysts run in under 100 ms. Chat is one LLM loop. | `ms` is stored for every chat answer and briefing. |
| Security and privacy | Public sources only. Companies, never people: the prompt says so, and no personal-data columns are collected. | Code review. |
| Scalability | New rule: one `Rule` plus one line in `analysts.PLAN`. New feed: one line in `news.FEEDS`. New analyst: one function. | — |

## 4. Why not RLHF in the PPO sense

- **Classification has right answers.** A reward model trained on "good vs bad label" would only re-learn the labels that supervised training uses directly.
- **It does not fit the laptop.** PPO holds the policy, a reference copy and a reward model in memory and is notoriously unstable. On a 16 GB M1 it is days of tuning, not hours.
- **What we do instead:** colleagues' corrections become labels that override Claude's, and the next LoRA run trains on them. Where a colleague corrected the local model, we also export a preference pair (their label as chosen, the model's as rejected) for **DPO**. DPO is the RLHF-family method that skips the reward model, and `mlx-lm-lora` runs it on Apple silicon.
- **Wording for the pitch:** "the classifier learns from colleagues' feedback". This is true and defensible. DPO is worth running once there are a few hundred correction pairs; before that, plain retraining does the same job.

## 5. Gemini: the free tier is not an option here

- **What the terms say.** The Gemini API Additional Terms (effective 23 March 2026, [aistudio.google.com/docs/terms](https://aistudio.google.com/docs/terms)) say: *"You may use only Paid Services when making API Clients available to users in the European Economic Area, Switzerland, or the United Kingdom."* The users here are Elia colleagues in Belgium, and the demo runs in Brussels.
- **What the free tier costs in data.** Google uses free-tier content to improve its products, and human reviewers may read it. That is no problem for public data, but colleagues' own questions should not go there.
- **What the free tier gives.** Quotas are per project, shown in AI Studio, and small. Third-party reports differ a lot, so check the AI Studio rate-limit view before relying on a number.
- **What to do.** Link the key's Cloud project to a billing account (same key, paid quota) and set a budget alert. The app caps itself at `LLM_MAX_CALLS_PER_MIN` (default 10) and `BRIEFING_LLM_PER_HOUR` (default 6).
- **Model.** The default `GEMINI_MODEL=gemini-3.8-flash` is listed as stable on Google's models page (December 2026). Google's page recommends "Gemini 4 Hydrogen or 3.5 Flash-Lite" for new projects; try them by changing the variable.
- **Overload and quota (seen on 6 Dec on the free tier).** Gemini 3.8 Flash answered 503 "high demand" or timed out (504) on almost every call, and one call hung for 163 s. The app now tries `GEMINI_FALLBACK_MODELS` (default `gemini-3.1-flash-lite`) after a 30 s timeout or a 429/5xx error. It skips a failing model for 30 s to 1 h, and the answer records which model replied. Flash Lite then answered in 1–6 s per call. The paid tier gets priority capacity, which is one more reason to enable billing before the demo.
- **Alternative.** `LLM_PROVIDER=anthropic` uses Claude for chat and briefings instead (default `claude-opus-5-5`, with server-side refusal fallback on).

## 6. The local classifier ("our Laya")

- **Label set** (`backend/app/ai/taxonomy.py`), shared by teacher, student and reviewers:
  - importance: high, medium, low or none;
  - products: FCR, aFRR, mFRR, imbalance, congestion management, CRM, flexibility, market coupling, storage;
  - item type; markets; companies (organisations only); stance.
- **Teacher.** Claude Opus 5.5 with effort `low`, through the Batch API.
  - The dry run on 5 Dec covered the 657 items in the archive: about 434k input and 263k output tokens, roughly **$3.50**. Claude Haiku 5.5 would be about $0.09.
  - The archive is small because feeds only carry recent items. Before the hackathon it is worth checking which publishers offer paged feeds, so we can backfill to 1,500–2,000 items without scraping.
- **Gold set.** 150–200 items labelled by a colleague on `/review`, about an hour of work. It sorts disagreements first, which is a cheap form of active learning.
- **Student.** `mlx-community/Qwen3-4B-Instruct-2507-4bit`, LoRA rank 8 on 16 layers, about 600 iterations, with the prompt masked out of the loss. It has to beat the untrained **Llama 3.1 8B baseline** on the gold set, which scored 88% relevant-vs-not on 41 items on 5 Dec. `Qwen3.5-2B/4B` (MLX builds exist) are the next candidates if the 4B model is too slow.
- **Serving.** `mlx_lm.server` on port 8088 (`training/serve.sh`). The app calls it through `CLASSIFIER_URL` like any OpenAI-compatible server. Ollama works the same way for the baseline.
- **Weekly loop.** `get_data.sh` → `train.sh` → `eval.py` against the gold set → swap the adapter only if the scores improve.
- **Anthropic's terms.** Commercial Terms D.4 bars using the services "to build a competing product or service, including to train competing AI models". A narrow news classifier for Elia's market teams is not a competing AI model in our reading, but confirm with Anthropic if in doubt. ([anthropic.com/legal/commercial-terms](https://www.anthropic.com/legal/commercial-terms))

## 7. Status on 5 December 2026

**Built and tested on live data:**
- The analysts and news scout.
- The writer and verifier, with the verify-and-retry loop tested with a stub model.
- Chat with six tools and citation checks.
- Feedback, the Review page and the agreement metrics.
- The training-data export and the Claude labeller (dry run).
- The local classifier client, tested against Ollama's Llama 3.1.
- The training kit: smoke-tested end to end on a small model (see `training/README.md`).

**Needs keys from you:**
- `GEMINI_API_KEY` from a billing-enabled project, or `ANTHROPIC_API_KEY`, for chat and written briefings.
- `ANTHROPIC_API_KEY`, or `ant auth login` on the laptop, for the teacher labels.

**Added on 6 December:** personal setups (onboarding from a description, alert levels with backtests, a personal inbox, news ranked by embeddings, graphs that move together). See `PERSONALISATION.md`.

**Not built yet:**
- Teams or email delivery of the inbox and the weekly digest, which the brief asks for ("fits into tools colleagues already use").
- Area 2 sources (consultation responses, company press releases), needed for "I meet Company X".
- Duplicate detection across languages (embeddings).
- The ENTSO-E prices (waiting for the token).

## Sources

- Elia, *Challenge 1: market intelligence* (brief, v2).
- Google, Gemini API Additional Terms of Service, effective 23 March 2026: https://aistudio.google.com/docs/terms
- Google, Gemini models page: https://aistudio.google.com/docs/models
- Google, Gemini rate limits: https://aistudio.google.com/docs/rate-limits
- Anthropic, Commercial Terms of Service (D.4): https://www.anthropic.com/legal/commercial-terms
- mlx-lm-lora (SFT, DPO and others on Apple silicon): https://github.com/Goekdeniz-Guelmez/mlx-lm-lora
- mlx-lm 0.32 (`mlx_lm.lora`, `mlx_lm.server --adapter-path`): https://github.com/ml-explore/mlx-lm
