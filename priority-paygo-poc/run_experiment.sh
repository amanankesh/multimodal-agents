#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   export PROJECT_ID="your-gcp-project"
#   export MODEL_ID="gemini-2.5-flash"
#   bash run_experiment.sh
#
# Note: Priority PayGo supports GLOBAL endpoint only.

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID}"
MODEL_ID="${MODEL_ID:?Set MODEL_ID}"

python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

CONCURRENCY=40
RPS=10
DURATION=120
MAX_OUT=256

echo "=== 1) Standard PayGo (no priority headers) ==="
python load_test.py \
  --project "$PROJECT_ID" \
  --model "$MODEL_ID" \
  --mode none \
  --concurrency "$CONCURRENCY" \
  --rps "$RPS" \
  --duration "$DURATION" \
  --max-output-tokens "$MAX_OUT" \
  --out "standard.csv" \
  --prompt "Explain load testing in 5 bullet points."

echo ""
echo "=== 2) Priority PayGo (priority-only) ==="
python load_test.py \
  --project "$PROJECT_ID" \
  --model "$MODEL_ID" \
  --mode priority_only \
  --concurrency "$CONCURRENCY" \
  --rps "$RPS" \
  --duration "$DURATION" \
  --max-output-tokens "$MAX_OUT" \
  --out "priority.csv" \
  --prompt "Explain load testing in 5 bullet points."
