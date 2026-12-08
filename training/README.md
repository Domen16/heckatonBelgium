# Training the local model (news labels and Laya)

Runs on the Mac (Apple Silicon), not in Docker: both models need the GPU. The app only talks to them over HTTP.

Two models, two jobs:
- **News labels** (sections 0–6): importance and products of each news item. A LoRA adapter on a 4B model.
- **Laya's triage** ([Laya](#laya) below): for a change story and a colleague, is it important and which specialist agents should look (`docs/NOTIFICATIONS.md`, sections 4 and 7). Laya is [convaiinnovations/laya](https://huggingface.co/convaiinnovations/laya), a decision model; we fit its heads on the labels, we do not fine-tune it.

For news, Claude labels news items (the teacher). Colleagues correct a sample on Admin → News labels, which gives the gold test set. A 4B model learns the labels with LoRA (the student). We then check it against the gold set and serve it locally.

## 0. Setup (once)

```bash
cd training
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt   # or: uv venv && uv pip install -r requirements.txt
```

## 1. Teacher labels (Claude)

From the repo root, with `ANTHROPIC_API_KEY` in `.env`:

```bash
docker compose exec api python -m app.ai.label_claude --dry-run      # sample prompt + cost estimate, sends nothing
docker compose exec api python -m app.ai.label_claude                # Batch API, waits (usually < 1 h)
# or: ... --no-wait   then later   ... --collect
```

On the laptop without Docker, `ant auth login` also works: set `DATABASE_URL=postgresql://gridintel:<password>@localhost:5433/gridintel` and run the same module from `backend/`.

**Laya's cards**, with the same key:

```bash
docker compose exec api python -m app.ai.laya_label --build 30 --dry-run   # store cards for 30 days of stories, show the cost
docker compose exec api python -m app.ai.laya_label --build 30             # Claude answers each card (Batch API)
```

`--build` also stores cards for stories the rules did not send, so Laya learns what to leave out.

## 2. Gold labels (colleagues)

**Laya:** Admin → Laya (`/admin/laya`). For each decision: important for this colleague or not, which agents should
have looked, and why. Thumbs on alerts count as that colleague's label too. Colleagues' labels form `test_laya.jsonl`.

**News:**

Open http://localhost:8080/admin/labels (Admin → News labels) and label 150–200 items: 1–4 sets importance, Enter saves. Disagreements between the local model and Claude come first. These items form `test.jsonl`, and the model is never trained on them.

## 3. Train

```bash
./get_data.sh          # data/train.jsonl, valid.jsonl, test.jsonl and data_dpo/ from the running app
./train.sh             # mlx_lm.lora -c lora.yaml  ->  adapters/
```

`lora.yaml` holds starting points (rank 8, 16 layers, 600 iterations, lr 1e-4, prompt masked), not tuned values. The base model is `mlx-community/Qwen3-4B-Instruct-2507-4bit` (about 2.3 GB download). You can override any setting on the command line, for example `./train.sh --iters 300`.

## 4. Serve and evaluate

```bash
./serve.sh                                                     # OpenAI-compatible API on 127.0.0.1:8088
.venv/bin/python eval.py --url http://localhost:8088/v1 --model default_model --data data/test.jsonl --name lora-v1
.venv/bin/python eval.py --url http://localhost:11434/v1 --model llama3.1:latest --data data/test.jsonl --name llama8b-baseline
```

`eval.py` reports:
- valid-JSON rate;
- relevant-vs-not accuracy, precision and recall;
- exact importance;
- product F1;
- median seconds per item.

Results go to `results/`. Ship the adapter only if it beats the baseline on `test.jsonl`, which holds colleagues' labels.

## 5. Use it in the app

In the repo's `.env`:

```
CLASSIFIER_URL=http://host.docker.internal:8088/v1
CLASSIFIER_MODEL=default_model
```

(A generative model can also triage: `LAYA_API=openai`, `LAYA_URL=http://host.docker.internal:8088/v1`,
`LAYA_MODEL=default_model`, and `eval.py --task laya` scores it. The default is Laya, below.)

Then run `docker compose up -d`. The collector labels new news every 5 minutes, and re-labels older items with the new model in small batches.

## 6. Learning from feedback (optional DPO round)

When a colleague corrects the local model on Admin → News labels (`/admin/labels`), `get_data.sh` exports a preference pair: their label is "chosen" and the model's is "rejected". With a few hundred pairs:

```bash
./dpo.sh               # mlx_lm_lora.train --train-mode dpo, starting from adapters/ -> adapters_dpo/
ADAPTER=adapters_dpo ./serve.sh
```

Until there are enough pairs, retraining with `train.sh` already uses every correction, because human labels override Claude's.

## Laya

[convaiinnovations/laya](https://huggingface.co/convaiinnovations/laya) (`pip install laya`) reads a state and answers
typed questions with calibrated probabilities; it does not write text. Its default engine reads with a frozen
Qwen3.5 0.8B (73,728-token context, so a whole card fits). `fit` learns one small head per question on the reader's
features, keeps a head only if it beats the shipped model in 5-fold cross-validation, and calibrates on a held-out
quarter. Nothing in the reader changes, so a fit takes minutes and the result is a few MB in `laya/policy/`.

The card (`backend/app/ai/laya.py`) is the state. The questions (`laya/fit_laya.py`):

| Question | Type | Label |
|---|---|---|
| `important` | yes / no | send this story to this colleague now? |
| `level` | score, 4 steps | routine, worth a look, important, urgent (the label's 0–100 score, binned) |
| `agent_<id>` | yes / no, one per specialist | should this specialist look? (only stories labelled important) |

The reason and each specialist's question come from templates in the app, and the evidence from the technique.

**News** (`backend/app/ai/news_laya.py`) is fitted in the same run when `data/news.jsonl` is there. The state is the
news item alone; the questions are `news_power` (asked of every item), then `news_topic`, `news_timing`,
`news_importance`, `news_region`, `news_cat_<data>` (prices, balancing, renewables, load, flows, outages, reserves),
`news_inspect` (should the agents check the data?) and `news_role_<profile id>` (tell this role now?). Labels live in
`news_laya_labels`; one quarter of the items by id is held out to score them.

```bash
docker compose exec -T api python -m app.ai.news_laya --export > training/data/news.jsonl
docker compose exec -T api python -m app.ai.news_laya --questions > training/data/news_questions.json
```

```bash
./get_data.sh                                  # data/train.jsonl, valid.jsonl: the labelled cards
cd laya
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # once; also installs torch and transformers
.venv/bin/python fit_laya.py --zero-shot       # the shipped model on the validation cards, nothing learned
.venv/bin/python fit_laya.py                   # fit on train, save to policy/, score on valid
.venv/bin/python serve_laya.py                 # 127.0.0.1:8765; the app's default LAYA_URL points here
```

Both write `results/laya-*.json`: accuracy, precision and recall of "important", how often it says yes, the agents'
F1 on stories both call important, the score error and the seconds per card. With news rows, a `news` block adds, on the held-out
items: about-power accuracy, topic, timing, region and importance accuracy, precision and recall of the data it could
move, of "check the data" (alone and with the app's strict rule), and of who to tell. Compare them with the rules on the same
cards. The validation cards carry Claude's labels; colleagues' labels (`test_laya.jsonl`) are the real test once there
are some. Keep Admin → Laya on "Shadow" until Laya beats the rules there, then switch it to "Live".

## Smoke test, 5 December 2026

On 5 December the whole loop ran on the M1 Pro, to make sure the plumbing works before the hackathon. It used a tiny model (`mlx-community/Qwen2.5-0.5B-Instruct-4bit`) and stand-in labels from the untrained local Llama. The labels were marked and deleted afterwards. This is **not** a quality result.

| Step | Result |
|---|---|
| `get_data.sh` | 37 train, 5 valid, 8 test, 1 DPO pair downloaded from the app |
| `train.sh` (30 iterations, batch 2) | validation loss 1.39 → 0.41 in 45 s; adapter 22 MB |
| `serve.sh` + `eval.py` | works; 0.6 s per item; tiny model: 63% valid JSON (expected after 30 steps) |
| App's classifier client from Docker → `host.docker.internal:8088` | works |
| `dpo.sh` (2–3 steps from the SFT adapter) | loss 1.36 → 0.95; adapter 17 MB; loads in `mlx_lm` |

**Two things learned:**

- `mlx_lm.server` ignores `response_format`, so a model's JSON is only as good as its training. Train enough steps, and keep `eval.py`'s valid-JSON rate as a gate.
- `mlx_lm_lora.train` fuses by default, which writes a full de-quantized model. `dpo.yaml` sets `fuse: false`, so only the adapter is saved.

The tiny model also put people's names in `companies`. The label prompt forbids this, and Claude should leave them out. Even so, check the trained model's `companies` field on the gold set before using it for "know the market parties".
