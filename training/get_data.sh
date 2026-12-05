#!/usr/bin/env bash
# Download the training data from the running app (public news + labels only).
set -euo pipefail
API="${API:-http://localhost:8080}"
cd "$(dirname "$0")"
mkdir -p data data_dpo
for split in train valid test; do
  curl -fsS "$API/api/ai/training-data?split=$split" -o "data/$split.jsonl"
done
curl -fsS "$API/api/ai/training-data?split=dpo" -o data_dpo/train.jsonl
cp data_dpo/train.jsonl data_dpo/valid.jsonl   # small set: validate on the same pairs
wc -l data/*.jsonl data_dpo/train.jsonl
[ -s data/train.jsonl ] || { echo "No training data yet: run the Claude labeller first (see README)."; exit 1; }
