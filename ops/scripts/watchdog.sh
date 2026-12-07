#!/usr/bin/env bash
# [VM] Max-runtime cutoff for unattended stretches. After MAX_HOURS it stops the runner
# and vLLM and marks the timeline. If NEBIUS_INSTANCE_ID is set and the `nebius` CLI is
# configured on the VM (scoped service account), it also requests a VM stop; otherwise it
# only prints an alert and YOU must stop the VM from the Mac/console.
# This is NOT a spending limit: check spend in the Nebius console as well.
#   MAX_HOURS=6 ops/scripts/watchdog.sh &
set -uo pipefail
cd "$(dirname "$0")/../.."
MAX_HOURS="${MAX_HOURS:?set MAX_HOURS}"
deadline=$(( $(date +%s) + ${MAX_HOURS%.*} * 3600 ))
echo "watchdog: cutoff at $(date -d @$deadline 2>/dev/null || date -r $deadline)"
while [ "$(date +%s)" -lt "$deadline" ]; do sleep 60; done
echo "watchdog: max runtime reached — stopping runner and vLLM"
pkill -INT -f "cbench run" || true
sleep 20
for c in $(docker ps --format '{{.Names}}' | grep '^vllm-' || true); do docker stop "$c"; done
.venv/bin/cbench hosting mark note --note "watchdog cutoff after ${MAX_HOURS} h"
if [ -n "${NEBIUS_INSTANCE_ID:-}" ] && command -v nebius >/dev/null; then
  .venv/bin/cbench hosting mark vm_stop_requested --note watchdog
  nebius compute instance stop --id "$NEBIUS_INSTANCE_ID" || echo "ALERT: nebius stop failed — stop the VM from the console NOW"
else
  echo "ALERT: VM IS STILL RUNNING AND BILLING — stop it from the Nebius console/CLI on your Mac"
fi
