#!/usr/bin/env bash
# [VM] Unattended pilot for one model: (wait for grader work) -> vLLM flag check -> serve -> smoke tests -> scored run
# -> report -> stop vLLM. Stops (non-zero exit, no scoring) if --check, the server start or the smoke tests fail.
# Writes results/PIPELINE_STATUS. Does NOT stop the VM (do that from the console).
#   nohup ops/scripts/pipeline.sh qwen3.5-9b 12 7 > results/pipeline.log 2>&1 &
#   args: model id, spend limit USD (estimated gross for the session), watchdog max hours
# Optional environment:
#   RUN_ID=pilot-qwen3.5-9b-relaxed     run directory name (default pilot-<model>)
#   EXTRA_CONFIGS="configs/run.relaxed.yaml"   more --extra-config files (grading.local.yaml is always added)
#   INTERRUPT_AFTER_S=75                 kill the runner mid-run after N seconds, then resume (tests resume for real)
set -uo pipefail
cd "$(dirname "$0")/../.."
MODEL="${1:?model id}"; LIMIT="${2:-12}"; MAXH="${3:-7}"
export RUN_ID="${RUN_ID:-pilot-$MODEL}"
STATUS=results/PIPELINE_STATUS
say() { echo "[$(date -u +%H:%M:%S)] $*"; echo "$(date -u +%FT%TZ) [$RUN_ID] $*" >> "$STATUS"; }
fail() { say "FAILED: $*"; exit 1; }
EXTRA=(--extra-config configs/grading.local.yaml)
for c in ${EXTRA_CONFIGS:-}; do EXTRA+=(--extra-config "$c"); done

say "waiting for grader verification / harness processes to finish"
while pgrep -f "[c]bench verify-graders" >/dev/null || pgrep -f "[s]rc.main --dataset_name" >/dev/null \
      || pgrep -f "[r]un_evaluation.py" >/dev/null; do sleep 15; done

say "vLLM flag check"
ops/scripts/serve_model.sh "configs/models/$MODEL.yaml" --check || fail "serve_model --check"
say "serve (pull image, download weights, load model)"
ops/scripts/serve_model.sh "configs/models/$MODEL.yaml" || fail "serve_model start"
say "smoke tests"
.venv/bin/cbench smoke --model "$MODEL" || fail "smoke tests (unscored); server left running for inspection"

say "scored run $RUN_ID (spend limit $LIMIT USD, watchdog ${MAXH}h, extra configs: ${EXTRA_CONFIGS:-none})"
MAX_HOURS="$MAXH" nohup ops/scripts/watchdog.sh > results/watchdog.log 2>&1 &
if [ -n "${INTERRUPT_AFTER_S:-}" ]; then
  ops/scripts/run_pilot.sh "$MODEL" "${EXTRA[@]}" --spend-limit "$LIMIT" > "results/${RUN_ID}.first.log" 2>&1 &
  FIRST_PID=$!
  sleep "$INTERRUPT_AFTER_S"
  pkill -9 -f "[c]bench run" && say "INTERRUPTED the runner on purpose after ${INTERRUPT_AFTER_S}s (kill -9); resuming" || say "runner had already finished before the interrupt"
  wait "$FIRST_PID" 2>/dev/null || true    # wait ONLY for the killed run: a bare 'wait' would also wait for the watchdog (4 h) and hang
fi
ops/scripts/run_pilot.sh "$MODEL" "${EXTRA[@]}" --spend-limit "$LIMIT"
RC=$?
say "run finished rc=$RC"
.venv/bin/cbench storage-snapshot "end_$RUN_ID" >/dev/null 2>&1 || true
ops/scripts/serve_model.sh "configs/models/$MODEL.yaml" --stop || true
.venv/bin/cbench hosting mark results_exported --note "pipeline $RUN_ID finished; results ready to copy" >/dev/null 2>&1 || true
pkill -f "[w]atchdog.sh" || true
say "PIPELINE_DONE rc=$RC"
exit $RC
