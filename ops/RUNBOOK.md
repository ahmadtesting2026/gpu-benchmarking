# Nebius pilot runbook

Every command has a tag:
- **[Mac]** runs on your laptop in the repo root.
- **[VM]** runs on the Nebius GPU VM over SSH in `~/gpu-benchmarking`.
- **[Console]** is a click path in the Nebius web console.

The GPU is billed from VM creation until it is **Stopped**, whether or not anything is running. The boot disk is billed until it is **deleted**. Nothing in this repo creates, starts or stops a VM for you, except the optional watchdog in step 7.4.

Budget: US$25 promotional credits, target ≤ US$20 all-in, about US$5 in reserve.

---

## 0. Before you rent anything (free)

```bash
[Mac] make setup && make test && make mock-run        # offline; MOCK reports land in reports/sample_MOCK/
[Mac] .venv/bin/cbench readiness                      # reports/READINESS.md: what is and isn't verified
```

## 1. Decisions that must be made before the final freeze

These are listed in `reports/READINESS.md` and in `manifest/issues_proposals.md`.

1. Approve or replace **U07**. Position 203 does not exist; the proposal is row 40. Edit `manifest/decisions.yaml` → `replacements.U07.approved: true`.
2. **MLCQ M01–M04** are all "none". Approve the M02/M04 replacements or keep them as they are. Keeping them means recording the choice under `decided:`.
3. **M09/M10** context: approve 40,960 tokens for every model, or keep 16,384 and accept that context-limit failures are expected.
4. **A09/A10** context: 32,768 proposed.
5. **A10** sort order: record `"A10:sort_order_ambiguity": "codepoint"` or `"case-insensitive"`.
6. Review and approve the **U01–U10 rubrics** by setting `status: approved` in each `rubrics/U*.yaml`, and put your name in `decisions.yaml → rubrics_approved_by`.

```bash
[Mac] .venv/bin/cbench resolve && .venv/bin/cbench check-context && .venv/bin/cbench freeze --final
[Mac] .venv/bin/cbench verify-manifest
```

`cbench run` refuses a provisional manifest unless you pass `--allow-provisional`.

## 2. Nebius pre-flight checks (free)

| Check | Where | Write it to |
|---|---|---|
| Promotional credit balance (AI Cloud credits, not Token Factory) | [Console] Billing → Credits | `configs/pricing.nebius.yaml → credits.promo_balance_usd` |
| Region with H100 **preemptible/spot** capacity | [Console] Compute → Create VM → GPU platform list | `region` |
| Live spot H100 $/hour in that region | [Console] pricing shown in the create-VM form, or nebius.com/prices | `gpu.hourly_usd`, then set `gpu.status: quoted` |
| GPU quota ≥ 1 H100 in that region | [Console] Quotas (request it if it is 0; approval can take time) | — |
| Network SSD $/GiB-month | [Console] / price list | `boot_disk.usd_per_gib_month`, `status: quoted` |
| Egress pricing | price list | `transfer.*` |

```bash
[Mac] .venv/bin/cbench forecast                       # 10-model forecast from the planning prior (no GPU needed)
```

The Qwen pilot plans for about 3–6 GPU-hours, including startup. At about $1–2/h that is well under $20. Recompute with your live rate. Set `quote_checked_at` to now.

**Disk size: 400 GiB SSD** (about $0.04/h). The breakdown is in READINESS.md: about 155 GB expected use (weights for both models, vLLM and grader images, SWE-bench-style build caches, and a Python env that includes torch + CUDA libraries). Many lines are estimates, so 200 GiB would run about 80% full. A disk can be grown later but never shrunk.

## 3. Create the VM (billing starts here)

[Console] Compute → Virtual machines → Create:
- Platform: **NVIDIA H100 NVLink (gpu-h100-sxm)**, preset **1 GPU - 16 CPUs - 200 GiB RAM**, tab **Preemptible**. Max price: the form only offers "Follows spot price", so there is no cap. Check the console's cost page about once an hour; on-demand ($4.50/h) is the practical ceiling.
- Boot image: the Ubuntu 22.04 **with NVIDIA drivers / CUDA** GPU image.
- Boot disk: **400 GiB SSD** (the form defaults to 1280 GiB, which costs about $0.13/h).
- Public IP: yes. SSH key: yours. Username: `ubuntu`, or whatever the image uses.

If you use the Nebius CLI instead, check the flags with `nebius compute instance create --help`. The console is the reference.

```bash
[Mac] .venv/bin/cbench hosting mark vm_allocated --at <ISO time the console shows as created>
[Mac] .venv/bin/cbench hosting mark disk_created --at <same time>
```

Use the console timestamps. The session timeline lives in `results/session/hosting.jsonl` and is copied to the VM in the next step.

## 4. Copy code to the VM (no data, no secrets)

```bash
[Mac] rsync -az --exclude .venv --exclude data --exclude 'results/mock*' --exclude reports \
        ./ ubuntu@<VM_IP>:~/gpu-benchmarking/
[Mac] ssh ubuntu@<VM_IP>
```

## 5. Bootstrap (CPU only: vLLM is not running yet)

```bash
[VM] cd ~/gpu-benchmarking && ops/scripts/vm_bootstrap.sh       # checks nvidia-smi and docker --gpus, installs uv + Python 3.12 env
[VM] newgrp docker                                               # pick up docker group membership (or log out and back in)
[VM] .venv/bin/cbench hosting mark vm_ssh_ready
[VM] ops/scripts/prepare_harnesses.sh                            # SWE-PolyBench + SWT-bench at pinned commits
[VM] .venv/bin/cbench storage-snapshot after_bootstrap           # disk usage per stage goes into the report
[VM] .venv/bin/cbench resolve                                    # re-downloads the PINNED dataset revisions on the VM
[VM] .venv/bin/cbench verify-manifest                            # inputs must match the frozen hashes, or it stops here
```

If `verify-manifest` reports an input hash mismatch, **stop**. The datasets differ from what was frozen. Do not score.

## 6. Grader verification on x86 (gate; CPU only)

```bash
[VM] .venv/bin/cbench storage-snapshot before_grader_images
[VM] .venv/bin/cbench hosting mark grader_verification_start
[VM] .venv/bin/cbench prepare-images --x86 --extra-config configs/grading.local.yaml
[VM] .venv/bin/cbench verify-graders --extra-config configs/grading.local.yaml --strict
[VM] .venv/bin/cbench hosting mark grader_verification_end
[VM] .venv/bin/cbench storage-snapshot after_grader_images
[VM] .venv/bin/cbench readiness
```

Optional, for exact SAFIM execution scoring (G04–G07): `ops/scripts/execeval.sh build` (~15–30 min billed, x86 image), then `ops/scripts/execeval.sh start`, and add `--extra-config configs/grading.execeval.yaml` to the commands below. Without it G04–G07 use our own g++ runner, which is documented in `docs/adaptations.md`. If you use ExecEval, re-run `verify-graders --only G04 G05 G06 G07` first.

**Gate:** every case must be `verified`, `negative_only` (A09/A10: no reference translation exists) or `auto_part_verified` (human-graded U and PR-review cases). If any case shows `failed` or `error`, stop and decide: fix it, replace the case (`decisions.yaml` then re-freeze), or run without it. A case that was dropped is reported as unsupported.

This step bills GPU-hours while the GPU sits idle. Expect about 20–40 minutes, mostly image builds.

## 7. Qwen3.5-9B scored pilot

```bash
[VM] tmux new -s pilot
[VM] ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml --check      # digest + every serve flag + mistral_common/vLLM versions
[VM] ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml              # downloads 19.3 GB at the pinned revision; marks model_launch/endpoint_ready
[VM] .venv/bin/cbench smoke --model qwen3.5-9b                               # unscored: plain request + tool round trip; must print OK twice
```

### 7.1 Start the run

```bash
[VM] MAX_HOURS=6 nohup ops/scripts/watchdog.sh > results/watchdog.log 2>&1 &      # optional unattended cutoff (7.4)
[VM] ops/scripts/run_pilot.sh qwen3.5-9b --extra-config configs/grading.local.yaml --spend-limit 14
```

`--spend-limit` stops new cases once the *estimated* gross spend for the session, from the timeline and your quoted rates, reaches the limit. Cases not started are reported as `budget_cutoff`. 14 leaves room for Devstral and storage. Set it from your quote.

### 7.2 Monitor (second tmux pane: `Ctrl-b c`)

```bash
[VM]  .venv/bin/cbench status results/pilot-qwen3.5-9b
[VM]  .venv/bin/cbench cost
[VM]  nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv -l 10
[VM]  docker logs -f --tail 20 vllm-qwen3.5-9b
[Mac] ssh -L 8000:127.0.0.1:8000 ubuntu@<VM_IP>    # optional: curl http://127.0.0.1:8000/metrics from the Mac
```

Also watch spend in [Console] Billing. The repo's figures are estimates until you import the bill.

### 7.3 Interruption / resume

A spot preemption **stops** the VM. The disk and every completed case file survive. Each case is written atomically after it finishes.

```bash
[Console] start the VM again (billing resumes)
[VM] .venv/bin/cbench hosting mark idle_start --at <preemption time>; .venv/bin/cbench hosting mark idle_end
[VM] ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml    # weights are already on disk
[VM] ops/scripts/run_pilot.sh qwen3.5-9b --extra-config configs/grading.local.yaml --spend-limit 14   # same command = resume
```

Completed cases are skipped and never re-scored. A case that was mid-attempt is retried as an infrastructure retry, and its cost is kept.

### 7.4 Watchdog

`watchdog.sh` stops the runner and vLLM after `MAX_HOURS`. It can also stop the VM, but only if `NEBIUS_INSTANCE_ID` is set **and** the `nebius` CLI is configured on the VM with a scoped service account. Otherwise it only prints an alert, and the VM keeps billing until you stop it. The first run should be attended.

### 7.5 Report

```bash
[VM] .venv/bin/cbench report results/pilot-qwen3.5-9b --out reports/pilot-qwen3.5-9b   # run_pilot.sh already does this
[VM] .venv/bin/cbench grade-manual --run-dir results/pilot-qwen3.5-9b --list            # blinded U/PR-review packets (can be done later on the Mac)
```

## 8. Devstral: a separate decision

Make the decision first and save the forecast **before** launch:

```bash
[VM] .venv/bin/cbench forecast-devstral --qwen-report reports/pilot-qwen3.5-9b/report.json
```

This writes `reports/forecasts/devstral_forecast_<timestamp>.md` with a go / go-with-caution / no-go decision against the remaining target. It refuses to run once Devstral has been launched. Proceed only if you choose to.

```bash
[VM] ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml --stop
[VM] ops/scripts/serve_model.sh configs/models/devstral-small-2.yaml --check
[VM] ops/scripts/serve_model.sh configs/models/devstral-small-2.yaml          # ~25.8 GB consolidated FP8 weights
[VM] .venv/bin/cbench smoke --model devstral-small-2
[VM] ops/scripts/run_pilot.sh devstral-small-2 --extra-config configs/grading.local.yaml --spend-limit 19
[VM] ops/scripts/serve_model.sh configs/models/devstral-small-2.yaml --stop
[VM] .venv/bin/cbench compare reports/pilot-qwen3.5-9b/report.json reports/pilot-devstral-small-2/report.json
```

## 9. Export and verify

```bash
[VM]  .venv/bin/cbench hosting mark results_exported
[VM]  tar czf ~/pilot_export.tgz results reports manifest configs && sha256sum ~/pilot_export.tgz
[Mac] rsync -az ubuntu@<VM_IP>:~/pilot_export.tgz . && shasum -a 256 pilot_export.tgz     # hashes must match
[Mac] tar xzf pilot_export.tgz
```

## 10. Stop the VM and confirm it

```bash
[Console] Compute → VM → Stop. Wait until the status reads **Stopped** (or delete the VM)
[Mac] .venv/bin/cbench hosting mark vm_stop_requested
[Mac] .venv/bin/cbench hosting mark vm_released --at <time the console shows Stopped>
```

Refresh the console and confirm **Stopped**. A VM that is "Stopping" is still billed.

## 11. Disk, bill, final reports

```bash
[Console] Compute → Disks → delete the boot disk once you have copied everything (it bills while stopped)
[Mac] .venv/bin/cbench hosting mark disk_deleted --at <time>
[Console] Billing → export the charges for the session; enter them in billing.yaml:
          gpu_usd, storage_usd, transfer_usd, credits_applied_usd, net_paid_usd
[Mac] .venv/bin/cbench report results/pilot-qwen3.5-9b --billing billing.yaml --out reports/pilot-qwen3.5-9b
[Mac] .venv/bin/cbench cost-model                        # full-run cost from every measured run
[Mac] .venv/bin/cbench forecast10                         # 10-model forecast, H100 and B300 (measured rows picked up automatically)
[Mac] .venv/bin/cbench models-status                      # docs/MODELS_AND_STATUS.md
[Mac] .venv/bin/cbench readiness
[Mac] .venv/bin/cbench summary --qwen-report reports/pilot-qwen3.5-9b/report.json --devstral-report reports/pilot-devstral-small-2/report.json --comparison reports/comparison_qwen_vs_devstral/comparison.json
[Mac] .venv/bin/cbench dashboard                          # keep results/vm_export/session in sync with results/session first (the report reads it)
```

Grade the blinded packets (`cbench grade-manual`), then regenerate the reports. Until then, U cases and PR-review cases show as pending.

---

## Day 2, session A: relaxed-limits Qwen run (then STOP the VM and document)

Prepared in advance (no GPU needed): `configs/run.relaxed.yaml` (limits floor), the CPU/RAM sampler, and the interrupt-and-resume test.

```bash
[Console] Compute -> Virtual machines -> Start. Wait for Running; copy the NEW public IP (it can change on restart).
[Mac]  .venv/bin/cbench hosting mark vm_allocated --at <time the console shows Running>
[Mac]  rsync -az -e "ssh -i ~/.ssh/nebius_bench" --exclude .venv --exclude data --exclude 'results/*' --exclude reports --exclude docs/nebius_console_screens --exclude .git ./ ubuntu@<IP>:~/gpu-benchmarking/
[Mac]  rsync -az -e "ssh -i ~/.ssh/nebius_bench" results/session/hosting.jsonl ubuntu@<IP>:~/gpu-benchmarking/results/session/
[VM]   cd ~/gpu-benchmarking && nohup ops/scripts/qwen_relaxed.sh > results/qwen_relaxed.log 2>&1 &
[VM]   tail -f results/PIPELINE_STATUS        # milestones; stops at the first failure
```

`qwen_relaxed.sh` runs `pilot-qwen3.5-9b-relaxed` (context floor 32,768, output floor 16,384). The runner is killed on purpose after 75 s and then resumed, which gives a real resume success rate. About 25-40 minutes, roughly $0.5. It then stops, with vLLM stopped and the VM still running.
After it: copy `results/` and `reports/` back, `make dashboard`, mark `vm_stop_requested`/`vm_released` when the console shows **Stopped**, update the docs. Keep the disk (the weights are on it).

## Day 2, session B: Devstral (a separate VM start)

Needs the saved forecast (`reports/forecasts/devstral_forecast_*.md`, already created before launch). Same start/sync steps as session A, then:

```bash
[VM]   nohup ops/scripts/devstral.sh > results/devstral.log 2>&1 &
```

It checks Devstral's vLLM flags first, downloads about 25.8 GB of FP8 weights, runs smoke tests, then the 40 cases at the standard limits. Afterwards: copy back, `make dashboard`, stop the VM, then delete the disk once everything is confirmed on the Mac.

**Done 2026-12-06 (20:08 to 20:30 UTC):** 16/40, download 132 s (25.8 GB), launch to ready 96 s, scoring 14.6 min, benchmark cost $0.33. Lessons: copy `results/session/` into `results/vm_export/session/` before `make dashboard` (the report reads that folder), and stop the VM right after the copy.
