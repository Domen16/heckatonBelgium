#!/usr/bin/env bash
# Serve the base model + adapter as an OpenAI-compatible API on port 8088 (8080 is the web UI).
# Then in grid-intel/.env:  CLASSIFIER_URL=http://host.docker.internal:8088/v1  CLASSIFIER_MODEL=default_model
set -euo pipefail
cd "$(dirname "$0")"
BASE="${BASE:-mlx-community/Qwen3-4B-Instruct-2507-4bit}"
ADAPTER="${ADAPTER:-adapters}"
exec .venv/bin/mlx_lm.server --model "$BASE" --adapter-path "$ADAPTER" --host 127.0.0.1 --port "${PORT:-8088}" --temp 0
