#!/usr/bin/env bash
# [Mac] Live view of a run on the VM: every 30 s pull the run's results and rebuild reports/live.html (auto-refreshing).
#   ops/watch_live.sh <VM public IP> <run id>        then open reports/live.html in a browser
set -uo pipefail
cd "$(dirname "$0")/.."
IP="${1:?VM public IP}"; RUN="${2:?run id, e.g. pilot-qwen3.5-9b-relaxed}"
KEY="$HOME/.ssh/nebius_bench"; mkdir -p "results/vm_live/$RUN" results/vm_live/session
while true; do
  rsync -az -e "ssh -i $KEY -o ConnectTimeout=15" --exclude workspaces "ubuntu@$IP:~/gpu-benchmarking/results/$RUN/" "results/vm_live/$RUN/" 2>/dev/null
  rsync -az -e "ssh -i $KEY -o ConnectTimeout=15" "ubuntu@$IP:~/gpu-benchmarking/results/session/" results/vm_live/session/ 2>/dev/null
  .venv/bin/cbench dashboard --roots results/vm_export results/vm_live --out reports/live.html --live >/dev/null 2>&1
  printf "\r%s  cases recorded: %s/40   (open reports/live.html; Ctrl-C to stop)   " "$(date +%T)" "$(ls "results/vm_live/$RUN/cases" 2>/dev/null | wc -l | tr -d ' ')"
  sleep 30
done
