#!/usr/bin/env bash
# Download the training data from the running app (public news + labels only).
set -euo pipefail
API="${API:-http://localhost:8080}"
cd "$(dirname "$0")"
mkdir -p data data_dpo
# One adapter learns both jobs: news labels and Laya's triage. The gold test sets stay apart (eval.py --task).
for split in train valid; do
  curl -fsS "$API/api/ai/training-data?split=$split&task=all" -o "data/$split.jsonl"
done
curl -fsS "$API/api/ai/training-data?split=test&task=news" -o data/test.jsonl
curl -fsS "$API/api/ai/training-data?split=test&task=laya" -o data/test_laya.jsonl
curl -fsS "$API/api/ai/training-data?split=dpo&task=all" -o data_dpo/train.jsonl
cp data_dpo/train.jsonl data_dpo/valid.jsonl   # small set: validate on the same pairs
wc -l data/*.jsonl data_dpo/train.jsonl
# mlx_lm.lora loads data/test.jsonl whenever it exists and fails on an empty one (no colleague labels yet).
for f in data/test.jsonl data/test_laya.jsonl; do [ -s "$f" ] || { rm -f "$f"; echo "$f: no colleague labels yet, left out"; }; done
[ -s data/train.jsonl ] || { echo "No training data yet: run the Claude labeller first (see README)."; exit 1; }
