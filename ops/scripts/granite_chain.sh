#!/usr/bin/env bash
# [VM] One Klavis chain for Granite 4.2 8B: AG-31 (React, 8 steps) or AG-32 (Rust/Turso, 15 steps). A separate VM session each; never chained.
#   nohup ops/scripts/granite_chain.sh AG-31 > results/granite_ag31.log 2>&1 &
# Environment: SPEND_LIMIT (USD, estimated gross for the session; default 8), MAXH (watchdog hours, default 12).
# Needs the saved Granite forecast and the pinned Klavis checkout (data/repos/klavis-multistep-swe at the pinned commit).
set -uo pipefail
cd "$(dirname "$0")/../.."
ID="${1:?AG-31 or AG-32}"
ls reports/forecasts/granite_forecast_*.md >/dev/null 2>&1 || { echo "no Granite forecast saved: run 'cbench forecast-granite' first"; exit 1; }
ops/scripts/klavis_checkout.sh || exit 1
LOW=$(echo "$ID" | tr 'A-Z' 'a-z' | tr -d '-')
.venv/bin/cbench chain-prepare "$ID" || exit 1    # writes data/cases for this VM; keeps the frozen manifest
# images are built first (setup, excluded from the run); a cached build takes seconds
ops/scripts/chain_images.sh "$ID" || { echo "image build failed: not starting the model"; exit 1; }
RUN_ID="granite-4.2-8b-${LOW}" EXTRA_CONFIGS="configs/run.granite_chain.yaml configs/run.chain_${LOW}.yaml" \
  ops/scripts/pipeline.sh granite-4.2-8b "${SPEND_LIMIT:-8}" "${MAXH:-12}"
RC=$?
echo "GRANITE_CHAIN_DONE $ID rc=$RC $(date -u +%FT%TZ)" | tee -a results/PIPELINE_STATUS
exit $RC
