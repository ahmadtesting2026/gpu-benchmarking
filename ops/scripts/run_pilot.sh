#!/usr/bin/env bash
# [VM] Scored pilot for one model. Re-running the same command RESUMES the same run
# (completed cases are skipped, never re-scored). Run inside tmux.
#   ops/scripts/run_pilot.sh qwen3.5-9b [--allow-provisional] [--spend-limit 18]
set -euo pipefail
cd "$(dirname "$0")/../.."
MODEL="${1:?model id}"; shift || true
RUN_ID="${RUN_ID:-pilot-$MODEL}"
.venv/bin/cbench verify-manifest >/dev/null || { echo "manifest verification failed"; exit 1; }
.venv/bin/cbench storage-snapshot "before_run_$MODEL"
.venv/bin/cbench run --model "$MODEL" --run-id "$RUN_ID" "$@"
.venv/bin/cbench storage-snapshot "after_run_$MODEL"
.venv/bin/cbench report "results/$RUN_ID" --out "reports/$RUN_ID"
echo "report: reports/$RUN_ID/report.md"
