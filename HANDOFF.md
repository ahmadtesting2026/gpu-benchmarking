# Handoff: pilot runs and both Granite chains complete

Updated 2026-12-07 (after session D, Granite on AG-32). Everything below is saved locally; nothing is in git (results, reports and data are gitignored).

## What is done

**Start here (2026-12-07):** `docs/REPO_GUIDE.md` (where everything is), `docs/DECISIONS_AND_NOTES.md` (scope decisions: 10 models, H100/B300 only, Nebius only, no fresh cases, 4 h greenfield, per-model categories; quantization; commercial-cost comparison; Terminal-Bench; evaluation tools; notebooks), `docs/MODELS_AND_STATUS.md` (models, what is benchmarked), `docs/FORECAST_REPORT_INPUT.md` (costs). Dashboard tab "Questions (links)" links every question in every run.

All results, metrics, sessions and bill readings so far: **`docs/RESULTS.md`** (regenerate with `cbench results-doc`) and `reports/dashboard.html` (tabs: Runs, Run detail with chain steps, Cases, Metrics by category, Full-run cost, 10-model forecast, Sessions & billing, Compare, Models, Datasets, Metric coverage).

| Item | Status | Where |
|---|---|---|
| Pilot manifest (40 cases, 10 per category) | final, hash-locked, inputs re-verified on the VM | `manifest/pilot_manifest.frozen.json` |
| Qwen3.5-9B scored run (vLLM 0.34.0, BF16, 1x H100, concurrency 1) | complete, 40/40 recorded, 17.5 min | `results/vm_export/pilot-qwen3.5-9b/` |
| Grading | 31 cases automatic (official harnesses where practical); 9 written-answer cases graded by Claude on your instruction, with notes | `reports/pilot-qwen3.5-9b/ai_grading_notes.md` |
| Result | **14/40 passed** (Understanding 6, Code generation 3, Quality & maintenance 2, Agentic 3); 23 model failures; 3 context-limit | `reports/pilot-qwen3.5-9b/report.md` |
| 150-metric checklist | every metric has a row and a status (116 measured/derived, 9 estimates, 8 partial, 2 pending, 14 not measured, each with a reason) | `reports/pilot-qwen3.5-9b/metrics_by_category.md` |
| Per-case question / before / after / links | 40 files | `reports/pilot-qwen3.5-9b/cases/` |
| Dashboard (runs, models, datasets, metrics, cases) | regenerate with `make dashboard` | `reports/dashboard.html` |
| 10-model cost forecast (H100 and B300 only, Nebius cash) | Qwen, Devstral and Granite chains measured; the rest estimated with a decode model fitted to three measured H100 runs; 368 public + 66 fresh cases per model; B300 at $9.50 on-demand (spot floor $0.99 as a sensitivity) | `reports/forecast_plan/forecast_plan.md`, dashboard tab "10-model forecast", `docs/MODELS_AND_STATUS.md` |
| Devstral forecast (saved before launch) | $0.25 / $0.45 / $1.09, decision go | `reports/forecasts/devstral_forecast_20261206T185403.md` |
| Full-run cost model (432 cases; 434 adds about $0.01) | from measured run 1; the relaxed-limits and Devstral rows are assumptions until sessions A and B; regenerate with `cbench cost-model` | `reports/full_run_cost_432.md`, dashboard tab "Full-run cost" |
| Readiness, summary | current | `reports/READINESS.md`, `reports/summary.md` |
| Setup record for the guide | every console step, price, pitfall | `docs/nebius_setup_log.md` (+ screenshots in `docs/nebius_console_screens/`, gitignored) |
| Integrity | sha256 of every result file; one archive of the run | `reports/pilot-qwen3.5-9b/RESULT_MANIFEST.json`, `results/archive/` |

Estimated cost so far (all three sessions): about $3.4 to $3.6 gross, covered by credits ($0 cash). The Billing page last showed $3.14 up to 19:35 UTC (day 1 billed 2.60 GPU-h, 0.25 h above my timeline) and a $21.49 balance; the final bill is not imported yet. The 400 GiB disk keeps billing (about $0.04/h) until deleted.

## What is not verified or is caveated

1. **The headline 14/40 understates the model.** 7 cases were cut at the 8,192-token output cap while still thinking (G04-G07, G10, M01, M06), and several agent cases ran out of the 16,384-token context. A relaxed-limits run would separate limit effects from capability (optional: `RUN_RELAXED=1`).
2. **AI grading.** The 9 written-answer cases were graded by Claude, not a human. Spot-check any grade; borderline: U05 (F2), U06 (F1).
3. **Costs are estimates** from the timeline and the console's $0.79/GPU-hour until the Nebius bill is imported (`--billing`). Dataset transfer cost needs the bill.
4. **Not measured in run 1:** host CPU/RAM (sampler added for the next run), resume success (a deliberate interrupt test is in the relaxed run), test coverage, bug detection precision/recall, severity accuracy, maintainability, dependency correctness, requirements coverage, regression tests (no patch reached the harness).
5. **Graders:** 26/40 fully verified with a known-good and known-bad answer; the other 14 are verified in part (rubric/PR-review cases need a human decision; A09/A10 have no reference solution). SAFIM execution uses our g++ runner unless ExecEval is built (`ops/scripts/execeval.sh`).
6. **Devstral's vLLM flags have never run on a real server.** The pipeline checks them first and stops on a problem.
7. **10-model forecast:** 6 of the 10 checkpoints are unresolved and B300 numbers are provisional.

## Session A result (relaxed limits): done

`pilot-qwen3.5-9b-relaxed`: **18/40** (run 1: 14/40); paired comparison in `reports/comparison_qwen_standard_vs_relaxed/`. Raising the caps did not rescue the cut-off code answers (G04-G07, M06 hit 16,384 tokens); most of the movement looks like sampling noise. Full-run cost model now has a measured row for relaxed limits: about $4.75 per full 432-case run at the preemptible price, vs $2.73 for standard limits. Time lost to my own tooling faults is excluded from run metrics and listed in each report ("Time lost to tooling faults").

Excluded from run metrics (still billed): the 11.1-min scoring stall and the 3.8-min post-run wait (0.25 h, about $0.21). Write-up: `reports/pilot-qwen3.5-9b-relaxed/WHAT_HAPPENED.md`; all 40 questions: `reports/QUESTIONS.md`.

## Session B result (Devstral Small 2, standard limits): done

`pilot-devstral-small-2`: **16/40** (Qwen standard 14, relaxed 18); U6 G3 M4 A3; no faults. First-time download 25.8 GB in 132 s; launch to ready 96 s; scoring 14.6 min; benchmark cost $0.33 ($0.020 per pass); full 432-case run about $1.69. VM stopped 20:30 UTC. Write-up `reports/pilot-devstral-small-2/WHAT_HAPPENED.md`; comparisons `reports/comparison_qwen_vs_devstral/` and `reports/comparison_qwen_relaxed_vs_devstral/`; archive `results/archive/devstral-small-2-run-2026-12-06.tgz`. Written answers graded by Claude (borderline: U01, U04, U05, U06; M06 passes weakly).

## 10-model cost forecast (final plan, H100 and B300 only)

`cbench forecast10` -> `reports/forecast_plan/forecast_plan.md` (dashboard tab "10-model forecast"); `cbench models-status` -> `docs/MODELS_AND_STATUS.md` (models, what has been benchmarked and what has not, dataset registry). Hardware: 1x H100 for Granite, Qwen3.5-9B, Mellum, Devstral, Qwen3-Coder, GPT-OSS-120B; B300 for GLM-5.3 (4), Ergo (4), Mistral Large 4 (8), Kimi K3.1 Pro (8); counts preliminary. Prices: H100 spot $0.79, on-demand $4.50; B300 on-demand $9.50 (spot "from $0.99" is only a floor sensitivity). Everything is Nebius cash. Per model 366 public cases + 2 chains = 368 attempts, plus 66 fresh = 434; 10 models = 4,340 attempts. Totals are in the forecast file and the dashboard tab; the B300 models are almost all of the money. Measured: Qwen, Devstral, Granite chains; the others are estimates (decode model fitted to three measured H100 runs, chain hours assumed). `reports/forecast10/` is the pre-pilot record.

## Session C result (Granite 4.2 8B, chain AG-31): done

`granite-4.2-8b-ag31`: Klavis `react-classes-to-19` (8 steps, pinned commit `346719bb...`): **0 of 8 steps passed, chain not passed**. All 8 verifier logs show the model's project failing `npm ci` (ERESOLVE), so the verifier scored "did not build". 33.6 min of scoring, benchmark cost $0.66, VM stopped 23:36 UTC. The reference-solution check (steps 1, 4, 8 = 1.0; baseline = 0.0) ran first and passed, so this is a model result. Write-up `reports/granite-4.2-8b-ag31/WHAT_HAPPENED.md`; archive `results/archive/granite-4.2-8b-ag31-run-2026-12-06.tgz`. **Not yet run:** the 366 public cases for Granite (selection and adapters not built) and AG-32 (separate manual launch; the pinned checkout, manifest and `ops/scripts/granite_chain.sh AG-32` are ready). Run commands: `ops/scripts/chain_gold.sh AG-31 1,4,8` then `SPEND_LIMIT=8 nohup ops/scripts/granite_chain.sh AG-31 ...`. Chain code: `src/cbench/chain/`; model config `configs/models/granite-4.2-8b.yaml`.

## Session D result (Granite 4.2 8B, chain AG-32): done

`granite-4.2-8b-ag32`: Klavis `turso-engine-multiversion` (15 steps, pinned commit `346719bb...`): **0 of 15 steps passed, chain not passed**. Every verifier gate vetoed because no working engine binary existed (`no engine shell binary at /app/bin/limbo|tursodb`, or `SELECT 1;` exit 127). Scoring 3.29 h (00:03:47 to 03:21:15 UTC 12-07), 672 model calls, 870,991 output tokens, benchmark cost $3.05 (gross $3.23, excluded 0.22 h). Step 9 ended by loop detection, step 15 took 42 min (91 turns, context wrap-up). VM stopped about 03:22 UTC (approximate). The reference check passed on steps 1 to 3 only (see `docs/adaptations.md`). Write-up `reports/granite-4.2-8b-ag32/WHAT_HAPPENED.md`; archive `results/archive/granite-4.2-8b-ag32-run-2026-12-07.tgz` (+ .sha256). Both chains: Granite 0 of 23 steps.

**Open:** Granite's 366 public cases (selection, FreshStack and single-Klavis-step adapters not built); the 66 fresh cases (deferred); import the real Nebius bill; spot-check AI grades; delete the disk only after the user confirms; add the "ergo" model once the user sends its size and B300 prices.

## Next steps (old list; steps 1-2 below are done except the bill import)

1. VM stopped 19:55:47 UTC. Import the new Nebius bill (Billing > Usage) into `billing/`; keep the disk.
2. **Session B: Devstral** (a separate VM start; the forecast is already saved). First sync the FIXED `ops/scripts/pipeline.sh` to the VM:

```bash
nohup ops/scripts/devstral.sh > results/devstral.log 2>&1 &
```

Full steps: `ops/RUNBOOK.md`. After session B: copy back, `make dashboard`, mark `vm_released` when the console shows Stopped, delete the disk after checking the copy.
