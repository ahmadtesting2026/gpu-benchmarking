#!/usr/bin/env bash
# [VM or Mac] Sparse checkout of the Klavis Multi-step SWE repo at the PINNED commit, for AG-31 and AG-32 only. Idempotent.
set -euo pipefail
cd "$(dirname "$0")/../.."
COMMIT=346719bbb9eb9afaf16ac1eda038cff87ca9f343
D=data/repos/klavis-multistep-swe
mkdir -p data/repos
if [ ! -d "$D/.git" ]; then
  git clone --filter=blob:none --no-checkout https://github.com/Klavis-AI/Multi-step-SWE.git "$D"
fi
git -C "$D" sparse-checkout init --cone >/dev/null
git -C "$D" sparse-checkout set tasks/react-classes-to-19 tasks/turso-engine-multiversion
git -C "$D" fetch -q origin "$COMMIT" 2>/dev/null || true
git -C "$D" checkout -q "$COMMIT"
[ "$(git -C "$D" rev-parse HEAD)" = "$COMMIT" ] || { echo "Klavis checkout is not at the pinned commit"; exit 1; }
echo "klavis checkout at $COMMIT"
