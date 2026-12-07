# Results so far: every run, session and bill reading

Generated 2026-12-07T15:29:16.661+00:00 by `cbench results-doc` from `reports/*/report.json`, the hosting timeline and `billing/observations.yaml`. Re-run it after every session. Nothing here is typed in by hand. Per-run detail: `reports/<run>/report.md`, all 150 metrics by category in `reports/<run>/metrics_by_category.md`, each case in `reports/<run>/cases/<ID>.md`, the story of each session in `reports/<run>/WHAT_HAPPENED.md`; everything together in `reports/dashboard.html`.

Costs are estimates from the timeline and the $0.79/GPU-hour quote until the Nebius bill is imported; credits cover all of it (net cash $0).

## 1. Results by run

| Run | Model | Passed | Understanding | Generation | Maintenance | Agentic | Model fail | Context limit | Pending |
|---|---|---|---|---|---|---|---|---|---|
| `pilot-qwen3.5-9b` | Qwen3.5-9B | **14/40** | 6/10 | 3/10 | 2/10 | 3/10 | 23 | 3 | 0 |
| `pilot-qwen3.5-9b-relaxed` | Qwen3.5-9B | **18/40** | 7/10 | 3/10 | 3/10 | 5/10 | 21 | 1 | 0 |
| `pilot-devstral-small-2` | Devstral Small 2 (24B Instruct 2512) | **16/40** | 6/10 | 3/10 | 4/10 | 3/10 | 22 | 2 | 0 |
| `granite-4.2-8b-ag31` | IBM Granite 4.2 8B | **0/1** | 0/0 | 0/0 | 0/0 | 0/1 | 1 | 0 | 0 |
| `granite-4.2-8b-ag32` | IBM Granite 4.2 8B | **0/1** | 0/0 | 0/0 | 0/0 | 0/1 | 1 | 0 | 0 |

One attempt per case; 10 cases per category in the pilot, so differences of a few cases are within noise. Written-answer cases were graded by Claude (AI-graded, notes in `reports/<run>/ai_grading_notes.md`), not by a human. The Granite run is the single finalist chain AG-31 (8 steps), not the 40-case pilot.

## 2. Time, speed and hardware

| Run | Scoring window h | Startup h | Model-response h | Median request s | p95 request s | Median TTFT s | Tokens/s (median) | Prompt tokens | Output tokens | Model calls | Tool calls | Tool errors | GPU util mean % | GPU mem peak GiB | Prefix-cache hit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `pilot-qwen3.5-9b` | 0.29 | 0.93 | 0.280 | 0.71 | 19.3 | 0.076 | 151 | 1,676,512 | 147,534 | 243 | 225 | 3 | 93.7 | 69.9 | 73.5% |
| `pilot-qwen3.5-9b-relaxed` | 0.49 | 0.08 | 0.390 | 0.68 | 21.2 | 0.086 | 150 | 3,107,805 | 202,627 | 302 | 283 | 7 | 79.5 | 69.9 | 78.5% |
| `pilot-devstral-small-2` | 0.24 | 0.09 | 0.126 | 0.59 | 7.8 | 0.294 | 113 | 2,049,034 | 37,126 | 257 | 230 | 27 | 45.3 | 72.1 | 80.8% |
| `granite-4.2-8b-ag31` | 0.56 | 0.08 | 0.501 | 1.17 | 54.3 | 0.099 | 121 | 3,613,859 | 188,941 | 183 | 226 | 0 | 89.5 | 71.8 | 93.2% |
| `granite-4.2-8b-ag32` | 3.29 | 0.10 | 2.152 | 4.34 | 51.2 | 0.067 | 125 | 10,936,708 | 870,991 | 672 | 1159 | 0 | 65.1 | 71.8 | 95.5% |

Startup and the vLLM launch stages (seconds):

| Run | Container + engine | Weight load | KV-cache sizing | CUDA graphs | Warm-up |
|---|---|---|---|---|---|
| `pilot-qwen3.5-9b` | 26.1 | 4.2 | 20.0 | 5.0 | 10.5 |
| `pilot-qwen3.5-9b-relaxed` | 31.8 | 93.9 | 24.0 | 6.0 | 11.4 |
| `pilot-devstral-small-2` | 28.0 | 7.5 | 38.0 | 7.0 | 9.8 |
| `granite-4.2-8b-ag31` | 4,270.1 | 88.2 | 20.0 | 7.0 | -4,327.4 |
| `granite-4.2-8b-ag32` | 21.4 | 88.2 | 20.0 | 7.0 | 11.7 |

## 3. Cost

| Run | Billed share | Excluded (billed, not counted) | Benchmark cost | Assigned GPU-h | Cost per pass |
|---|---|---|---|---|---|
| `pilot-qwen3.5-9b` | $2.24 | $0.73 (0.88 h) | **$1.51** | 1.47 | $0.11 |
| `pilot-qwen3.5-9b-relaxed` | $0.82 | $0.21 (0.25 h) | **$0.61** | 0.62 | $0.03 |
| `pilot-devstral-small-2` | $0.35 | $0.02 (0.03 h) | **$0.32** | 0.34 | $0.02 |
| `granite-4.2-8b-ag31` | $1.10 | $0.43 (0.52 h) | **$0.67** | 0.64 | undefined (no passes) |
| `granite-4.2-8b-ag32` | $3.43 | $0.18 (0.22 h) | **$3.25** | 3.39 | undefined (no passes) |

## 4. VM sessions and time excluded from metrics

| # | Running (UTC) | Hours | GPU cost | What ran | Excluded h |
|---|---|---|---|---|---|
| 1 | 12-06 05:11 to 12-06 07:32 | 2.35 | $1.86 | `pilot-qwen3.5-9b` (0.29 h scoring) | 0.88 |
| 2 | 12-06 19:04 to 12-06 19:55 | 0.86 | $0.68 | `pilot-qwen3.5-9b-relaxed` (0.67 h scoring) | 0.25 |
| 3 | 12-06 20:08 to 12-06 20:30 | 0.37 | $0.29 | `pilot-devstral-small-2` (0.24 h scoring) | 0.03 |
| 4 | 12-06 22:26 to 12-06 23:36 | 1.16 | $0.91 | `granite-4.2-8b-ag31` (0.56 h scoring) | 0.52 |
| 5 | 12-06 23:45 to 12-07 03:22 | 3.61 | $2.85 | `granite-4.2-8b-ag32` (3.29 h scoring) | 0.22 |
| | **Total** | **8.35** | **$6.60** | | **1.89** |

Excluded time is billed but removed from each run's startup, runtime, idle, GPU/KV/CPU averages and cost per success:

| When (UTC) | Phase | Hours | Basis | What happened |
|---|---|---|---|---|
|  | verification | 0.77 |  | grader verification took 1.27 h; about 0.5 h is a clean run. The rest (estimated) came from my mistakes: wrong SWT-bench gold recipe, stale result parsing, relative paths, PolyBench numpy/sklearn crash, Maven URL |
| 12-06 06:52 | launch | 0.11 |  | serve --check ran vLLM without --gpus all (my script bug), then hf download took all patterns as filenames and fetched an incomplete model (my script bug); fixed and relaunched |
| 12-06 19:10 | scoring | 0.18 |  | pipeline.sh bug (mine): a bare 'wait' also waited for the 4-hour watchdog after the deliberate kill, so no case ran until I released it |
| 12-06 19:52 | post_run | 0.06 |  | waiting for the VM to be stopped after the results were already copied (excluded at the user's request; part of it was my slow hand-off) |
| 12-06 20:28 | post_run | 0.03 |  | waiting for the VM to be stopped after the run finished (results copy plus hand-off); excluded consistently with session A |
| 12-06 22:28 | verification | 0.33 |  | planned plumbing check (Klavis reference solution on steps 1, 4, 8 plus a baseline control): one-time setup before the model loaded, billed but not model time |
| 12-06 23:24 | post_run | 0.18 |  | VM left running after the chain finished and the results were copied (waiting for the VM to be stopped) |
| 12-06 23:46 | verification | 0.10 |  | building chain images for AG-32 (one-time setup, not model time) |
| 12-06 23:53 | verification | 0.10 |  | reference-solution check for AG-32 (first attempt used a wrong whole-tree assumption, my mistake; corrected cumulative check followed) |
| 12-07 00:00 | verification | 0.00 |  | building chain images for AG-32 (one-time setup, not model time) |
| 12-07 03:21 | post_run | 0.02 |  | waiting for the VM stop after results were copied (post_run) |

The 400 GiB disk bills about $0.04/hour continuously, including while the VM is stopped, until it is deleted.

## 5. Nebius Billing > Usage readings (observations, not an imported bill)

| Screen | Page covers to (UTC) | GPU-h | GPU cost | Disk cost | Total | Balance | Note |
|---|---|---|---|---|---|---|---|
| 29 | 12-06 19:03 | 2.60 | $2.08 | $0.55 | **$2.63** | $21.83 | day 1 only (sessions A, B, C not in it); day 1 billed 2.60 GPU-h against 2.35 h in my timeline |
| 32 | 12-06 19:35 | 3.14 | $2.57 | $0.57 | **$3.14** | $21.49 | day 1 plus the first 31 minutes of session A |
| 33 | 12-06 20:08 | 3.45 | $2.82 | $0.59 | **$3.41** | $21.48 | day 1 plus all of session A; session A billed 0.85 GPU-h against 0.86 h in my timeline |
| 35 | 12-06 22:37 | 4.00 | $3.30 | $0.69 | **$3.99** | $20.52 | day 1 + sessions A and B in full + the first 11 minutes of session C; 2.60 + 0.86 + 0.37 + 0.18 = 4.01 h expected from my timeline, 4.00 billed: sessions A, B and C agree within 0.01 h (day 1 is the only gap, +0.25 h billed) |

The page lags the clock. Day 1 billed 2.60 GPU-h against 2.35 h in the timeline (about 0.25 h / $0.20 low); sessions A and B agree with the timeline within 0.01 h each (latest reading, screen 35). The final bill for all sessions is still to be imported (then `--billing` replaces the estimates).

## 6. Harness checks

`AG-31` (Klavis commit `346719bbb9eb`): our verifier path against the task's own reference solution: **all as expected** (3 reference step(s) checked)

| Kind | Step | Reward | Expected | Verifier s |
|---|---|---|---|---|
| negative-baseline | 01-react16-hooks | 0.0 | <1.0 | 59.1 |
| reference | 01-react16-hooks | 1.0 | 1.0 | 298.7 |
| reference | 04-react18-createroot | 1.0 | 1.0 | 411.2 |
| reference | 08-router-7-and-budgets | 1.0 | 1.0 | 408.6 |

`AG-32` (Klavis commit `346719bbb9eb`): our verifier path against the task's own reference solution: **all as expected** (3 reference step(s) checked)

| Kind | Step | Reward | Expected | Verifier s |
|---|---|---|---|---|
| negative-baseline | 01-baseline-engine | 0.0 | <1.0 | 0.7 |
| reference-cumulative | 01-baseline-engine | 1.0 | 1.0 | 1.5 |
| reference-cumulative | 02-checkpointing-and-json | 1.0 | 1.0 | 1.2 |
| reference-cumulative | 03-transactions-and-ctes | 1.0 | 1.0 | 1.4 |

## 7. Comparisons, cost model and forecasts

- `comparison_qwen_relaxed_vs_devstral`: both pass 14, only A 4, only B 2, both fail 20 (`comparison_qwen_relaxed_vs_devstral/comparison.md`).
- `comparison_qwen_standard_vs_relaxed`: both pass 14, only A 0, only B 4, both fail 22 (`comparison_qwen_standard_vs_relaxed/comparison.md`).
- `comparison_qwen_vs_devstral`: both pass 12, only A 2, only B 4, both fail 22 (`comparison_qwen_vs_devstral/comparison.md`).
- Full-run cost model (432 cases): `reports/full_run_cost_432.md`.
- 10-model cost forecast (H100 and B300, 368 public + 66 fresh cases per model): `reports/forecast_plan/forecast_plan.md`; models and what is benchmarked: `docs/MODELS_AND_STATUS.md`.
- Pre-run forecasts saved before launch: `reports/forecasts/` (Devstral, Granite).
- All 40 pilot questions with source links: `reports/QUESTIONS.md`.

## 8. Not done yet

- Granite on the 366 public cases (selection, adapters for FreshStack and the 12 single Klavis steps not built) (AG-32 is done: 0 of 15 steps).
- The 66 fresh cases (deferred by decision).
- Real Nebius bill import for sessions B and C; human spot-check of AI-graded answers; deleting the disk (after your confirmation).
