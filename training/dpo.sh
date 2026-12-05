#!/usr/bin/env bash
# Optional second stage: DPO on colleagues' corrections (chosen = their label, rejected = the local model's).
# Starts from the SFT adapter. Worth it only with a few hundred pairs; until then retraining with SFT does the job.
set -euo pipefail
cd "$(dirname "$0")"
BASE="${BASE:-mlx-community/Qwen3-4B-Instruct-2507-4bit}"
[ -s data_dpo/train.jsonl ] || { echo "No preference pairs yet (review items on /review first)."; exit 1; }
.venv/bin/mlx_lm_lora.train -c dpo.yaml --train-mode dpo --model "$BASE" "$@"
