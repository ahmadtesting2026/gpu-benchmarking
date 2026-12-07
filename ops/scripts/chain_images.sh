#!/usr/bin/env bash
# [VM or Mac] Build the agent image and every step's verifier image for one chain BEFORE the timed run. Image building is one-time
# setup, not model work: it is recorded as an excluded 'verification' interval, so it never counts in the run's time or cost metrics.
#   ops/scripts/chain_images.sh AG-32
set -uo pipefail
cd "$(dirname "$0")/../.."
ID="${1:?AG-31 or AG-32}"
ops/scripts/klavis_checkout.sh || exit 1
.venv/bin/cbench hosting mark excluded_start --phase verification --reason "building chain images for $ID (one-time setup, not model time)" >/dev/null 2>&1 || true
.venv/bin/cbench chain-build "$ID"
RC=$?
.venv/bin/cbench hosting mark excluded_end >/dev/null 2>&1 || true
.venv/bin/cbench hosting mark images_prepared --note "chain images for $ID rc=$RC" >/dev/null 2>&1 || true
echo "CHAIN_IMAGES_DONE $ID rc=$RC $(date -u +%FT%TZ)" | tee -a results/PIPELINE_STATUS
exit $RC
