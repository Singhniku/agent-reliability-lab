#!/usr/bin/env bash
# Sweep every locally served open-weight model over the full suite.
#
# Smallest model first, so a complete real result exists as early as possible.
# Each sweep is resumable: re-running this script skips runs already stored.
set -u
cd "$(dirname "$0")/.."
PY=${PY:-/opt/anaconda3/bin/python3}
DB=${DB:-runs/local.sqlite3}
TRIALS=${TRIALS:-5}
STEP_CAP=${STEP_CAP:-20}
MODELS=${MODELS:-"llama3.2:3b qwen2.5:3b qwen2.5:7b"}

export PYTHONPATH=src
for m in $MODELS; do
  echo "=== $(date '+%F %T')  starting $m  (${TRIALS} trials, step cap ${STEP_CAP}) ==="
  $PY -m arlab --db "$DB" run --agent "ollama:$m" \
      --trials "$TRIALS" --step-cap "$STEP_CAP" --quiet
  echo "=== $(date '+%F %T')  finished $m (exit $?) ==="
done
echo "=== $(date '+%F %T')  all sweeps done ==="
$PY -m arlab --db "$DB" metrics
