#!/usr/bin/env bash
# [VM] SESSION B (unattended): Devstral Small 2 at the STANDARD limits (directly comparable with Qwen run 1).
# Run only after the Devstral forecast exists (reports/forecasts/devstral_forecast_*.md; saved before launch).
#   nohup ops/scripts/devstral.sh > results/devstral.log 2>&1 &
set -uo pipefail
cd "$(dirname "$0")/../.."
ls reports/forecasts/devstral_forecast_*.md >/dev/null 2>&1 || { echo "no Devstral forecast saved: run 'cbench forecast-devstral' first"; exit 1; }
RUN_ID=pilot-devstral-small-2 ops/scripts/pipeline.sh devstral-small-2 "${SPEND_LIMIT:-8}" 5
RC=$?
echo "DEVSTRAL_DONE rc=$RC $(date -u +%FT%TZ)" | tee -a results/PIPELINE_STATUS
exit $RC
