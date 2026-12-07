#!/usr/bin/env bash
# [VM] SESSION A (unattended): the relaxed-limits Qwen3.5-9B run, with a deliberate interrupt-and-resume test.
# Same 40 cases, prompts and graders as run 1; limits raised by configs/run.relaxed.yaml (context floor 32,768, output
# floor 16,384). Reported as its own run (pilot-qwen3.5-9b-relaxed). Stops when done: stop the VM, then document/save.
#   nohup ops/scripts/qwen_relaxed.sh > results/qwen_relaxed.log 2>&1 &
set -uo pipefail
cd "$(dirname "$0")/../.."
RUN_ID=pilot-qwen3.5-9b-relaxed EXTRA_CONFIGS="configs/run.relaxed.yaml" INTERRUPT_AFTER_S="${INTERRUPT_AFTER_S:-75}" \
  ops/scripts/pipeline.sh qwen3.5-9b "${SPEND_LIMIT:-6}" 4
RC=$?
echo "QWEN_RELAXED_DONE rc=$RC $(date -u +%FT%TZ)" | tee -a results/PIPELINE_STATUS
exit $RC
