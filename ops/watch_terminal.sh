#!/usr/bin/env bash
# [Mac] Live terminal view of a run on the VM, refreshed every 5 s (Ctrl-C to stop; the run is not affected).
#   ops/watch_terminal.sh <VM public IP> <run id>
#   e.g. ops/watch_terminal.sh <VM_IP> pilot-qwen3.5-9b-relaxed   (chains: granite-4.2-8b-ag31)
IP="${1:?VM public IP}"; RUN="${2:?run id}"
KEY="$HOME/.ssh/nebius_bench"
REMOTE=$(cat <<PYEOF
cd ~/gpu-benchmarking
python3 - <<'INNER'
import json, glob, os, subprocess, time
run = "$RUN"
cases = sorted(glob.glob(f"results/{run}/cases/*.json"), key=os.path.getmtime)
rows = [json.load(open(p)) for p in cases]
pas = sum(r["status"] == "pass" for r in rows)
print(f"RUN {run}    {time.strftime('%H:%M:%S', time.gmtime())} UTC")
print(f"cases recorded: {len(rows)}    passed so far: {pas}")

print()
print("latest cases:")
for r in rows[-6:]:
    t = r.get("timing") or {}; u = r.get("usage") or {}
    print(f"  {r['pilot_id']:4s} {r['status']:14s} {str(r.get('termination')):16s} wall {t.get('wall_s', 0):6.1f}s  calls {u.get('model_calls')}  out_tok {u.get('completion_tokens')}")
import glob as _g
for cdir in sorted(_g.glob(f"results/{run}/chains/*")):
    steps = sorted(_g.glob(cdir + "/*.json"), key=os.path.getmtime)
    print(f"\nchain {os.path.basename(cdir)}: {len(steps)} step(s) verified")
    for sp in steps[-10:]:
        d = json.load(open(sp))
        print(f"  {d.get('step','?'):34s} {d.get('status','?'):6s} reward {d.get('reward')}  agent {d.get('agent_s')}s  verifier {d.get('verifier_s')}s  turns {d.get('turns')}")
ev = f"results/{run}/events.jsonl"
if os.path.exists(ev):
    last = [json.loads(l) for l in open(ev) if l.strip()][-1]
    cur = last.get("pilot_id", "")
    age = time.time() - os.path.getmtime(ev)
    print(f"\nlast event: {last['event']} {cur}  ({age:.0f}s ago)" + ("   <-- NO EVENT FOR A WHILE" if age > 240 else ""))
print()
g = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,power.draw,temperature.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip()
if g:
    u, m, p, t = [x.strip() for x in g.split(",")]
    print(f"GPU: {u}% util   {int(m):,} MiB   {float(p):.0f} W   {t} C")
print("pipeline: " + (open('results/PIPELINE_STATUS').read().strip().splitlines() or [''])[-1][:150])
INNER
PYEOF
)
while true; do
  out=$(ssh -i "$KEY" -o ConnectTimeout=10 -o BatchMode=yes "ubuntu@$IP" "$REMOTE" 2>&1) || out="cannot reach the VM at $IP ($(date +%T))"
  printf '\033[2J\033[H%s\n' "$out"
  sleep "${WATCH_INTERVAL:-10}"
done
