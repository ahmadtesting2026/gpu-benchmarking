#!/usr/bin/env bash
# [VM] Check our verifier plumbing with Klavis's reference solution BEFORE vLLM starts (CPU only; about 10 min of verifier per step).
#   ops/scripts/chain_gold.sh AG-31 1,4,8
set -uo pipefail
cd "$(dirname "$0")/../.."
ID="${1:?AG-31 or AG-32}"; STEPS="${2:-1,4,8}"; CUM="${3:-}"   # third argument --cumulative for AG-32
ops/scripts/klavis_checkout.sh || exit 1
.venv/bin/cbench hosting mark grader_verification_start --note "chain gold check $ID steps $STEPS" >/dev/null 2>&1 || true
.venv/bin/cbench chain-gold "$ID" --steps "$STEPS" $CUM
RC=$?
.venv/bin/cbench hosting mark grader_verification_end --note "chain gold check $ID rc=$RC" >/dev/null 2>&1 || true
echo "CHAIN_GOLD_DONE $ID rc=$RC $(date -u +%FT%TZ)" | tee -a results/PIPELINE_STATUS
exit $RC
