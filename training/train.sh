#!/usr/bin/env bash
# LoRA fine-tune of the base model on the Claude-labelled (and colleague-corrected) news items.
set -euo pipefail
cd "$(dirname "$0")"
.venv/bin/mlx_lm.lora -c lora.yaml "$@"
