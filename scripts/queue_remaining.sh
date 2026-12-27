#!/usr/bin/env bash
# Wait for the sweep already in flight, then sweep the remaining local models.
#
# Takes the running sweep's pid as $1. Every sweep is resumable, so killing
# this script loses nothing: re-running it skips whatever is already stored.
set -u
cd "$(dirname "$0")/.."
WAIT_PID=${1:?pass the pid of the sweep already running}

echo "=== $(date '+%F %T')  waiting for pid ${WAIT_PID} ==="
while kill -0 "$WAIT_PID" 2>/dev/null; do sleep 30; done
echo "=== $(date '+%F %T')  pid ${WAIT_PID} gone, continuing ==="

MODELS="qwen2.5:3b llama3.2:3b" STEP_CAP=12 TRIALS=5 DB=runs/local.sqlite3 \
  ./scripts/local_sweep.sh
