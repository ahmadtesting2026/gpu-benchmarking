# Repo guide: where everything is

`cbench` is this repo's own Python tool (`src/cbench/`). Every action is `cbench <command>` (run `export PATH=$PWD/.venv/bin:$PATH` first, or use `.venv/bin/cbench`). Results, data and reports are gitignored: they live on this Mac and in `results/archive/`.

## Quick finder

| I want... | Look in |
|---|---|
| Everything at a glance | `reports/dashboard.html` (open in a browser; rebuild with `cbench dashboard`) |
| Current state, what is done and open | `HANDOFF.md` |
| Every run, session and bill reading | `docs/RESULTS.md` |
| The 10 models, what is benchmarked, dataset status | `docs/MODELS_AND_STATUS.md` |
| Decisions (scope, hardware, categories per model, greenfield) and notes (commercial-cost comparison, Terminal-Bench, tools, notebooks) | `docs/DECISIONS_AND_NOTES.md` |
| The cost estimate, report-ready | `docs/FORECAST_REPORT_INPUT.md` (details: `reports/forecast_plan/forecast_plan.md`) |
| **The questions** (all 40, exactly as the model saw them) | `reports/QUESTIONS.md`; raw prompt per case: `data/cases/<ID>/visible.json` |
| **One case in full** (question, starting state, what the model did, its patch, the reference, links) | `reports/<run>/cases/<ID>.md` |
| **The model's patch** | "Model's changes" section of `reports/<run>/cases/<ID>.md`; the raw workspace: `results/vm_export/<run>/workspaces/<ID>/` |
| **Gold patches, hidden tests, reference answers** | `data/hidden/<ID>/hidden.json` (never shown to the model); also in the "what counts as correct" section of the case file |
| Chain steps (AG-31, AG-32): per-step workspace and verifier log | `results/vm_export/<run>/chains/<ID>/<step>.json`, `<step>.tgz`, `<step>_verifier/` |
| Raw result of a case (status, timing, tokens, termination) | `results/vm_export/<run>/cases/<ID>.json`; every event: `events.jsonl`; telemetry: `telemetry/` |
| Grader output per case | `results/vm_export/<run>/grading/<ID>/` |
| AI grading notes (written answers) | `reports/<run>/ai_grading_notes.md` |
| What happened in each session | `reports/<run>/WHAT_HAPPENED.md` |
| All 150 metrics for a run | `reports/<run>/metrics_by_category.md` |
| Run-vs-run comparisons | `reports/comparison_*/comparison.md` |
| Proof the graders work | `reports/grader_verification.json`, `docs/grading.md` |
| Proof the chain verifier works (reference solution) | `reports/chain_gold_AG-31/`, `reports/chain_gold_AG-32/` |
| Where we adapted a dataset | `docs/adaptations.md` |
| VM timeline (start, launch, scoring, stop, excluded time) | `results/session/hosting.jsonl` |
| Nebius bill readings | `billing/observations.yaml` |
| Nebius console steps and prices (for the setup guide) | `docs/nebius_setup_log.md` |
| Full VM procedure | `ops/RUNBOOK.md` |
| Archived runs with checksums | `results/archive/*.tgz` + `.sha256` |

Case IDs: U = Understanding, G = Generation, M = Maintenance, A = Agentic (01 to 10 each); AG-31 and AG-32 are the Klavis chains. Runs: `pilot-qwen3.5-9b`, `pilot-qwen3.5-9b-relaxed`, `pilot-devstral-small-2`, `granite-4.2-8b-ag31`, `granite-4.2-8b-ag32`.

## Top-level folders

| Folder | Contents |
|---|---|
| `configs/` | `run.default.yaml` (standard limits), `run.relaxed.yaml`, `run.granite_chain.yaml`, `run.chain_ag31/32.yaml`, `run.mock.yaml`; `models/<model>.yaml` (pinned revision, vLLM image digest, flags, precision, sampling); `pricing.nebius.yaml`; `forecast/plan10.yaml` (10-model forecast inputs; `models10.yaml`, `main432.yaml`, `workload_prior.yaml` are pre-pilot records) |
| `manifest/` | `pilot_manifest.frozen.json` (40 cases, hash-locked), `chain_ag31/32.frozen.json`, `pilot_selection.yaml` (chosen rows), `resolution_log.json`, `decisions.yaml`, `issues.md` |
| `data/` | `cases/` (visible), `hidden/` (answers, tests, gold patches), `raw/` (MLCQ, RepoTransBench), `repos/` (cloned repos at pinned commits, incl. Klavis), `harness/` (official BigCodeBench, SAFIM, ExecEval), `hf_cache/` (dataset downloads) |
| `rubrics/` | Rubrics for the written-answer cases (U01 to U10) |
| `src/cbench/` | The code (below) |
| `ops/` | `RUNBOOK.md`, `scripts/` (VM scripts, below), `watch_terminal.sh`, `watch_live.sh` |
| `tests/` | 53 tests, mock model, no GPU (`make test`) |
| `results/` | `vm_export/<run>/` (raw copies), `session/` (timeline, server logs), `archive/` |
| `reports/` | Generated: dashboard, one folder per run, comparisons, forecasts, `summary.md`, `QUESTIONS.md`, `READINESS.md` |
| `docs/` | This guide and the documents above |
| `billing/` | Bill readings |

## The code (`src/cbench/`)

| File / folder | What it does |
|---|---|
| `cli.py` | Every `cbench` command |
| `runner.py` | Runs the cases one at a time, saves each atomically, resumes, applies limits and the spend limit |
| `client.py` | Talks to the vLLM server; records tokens, latency, time to first token, cached tokens |
| `prompts.py` | Builds the exact prompt for each case |
| `agent/loop.py`, `agent/tools.py`, `agent/bfcl_loop.py` | The tool-using agent (bash, read, write, edit, search) and the BFCL function-calling loop |
| `chain/` | Klavis chains: `task.py` (reads task.toml), `backend.py` (Docker container, snapshots, verifier), `workspace.py` (tools in the container), `runner.py` (step by step), `prepare.py` (pins the repo, writes the manifest), `gold.py` (reference-solution check) |
| `graders/` | One per dataset: `bigcodebench`, `safim`, `gitchameleon`, `mlcq`, `prbench`, `polybench`, `swtbench`, `bfcl`, `repotrans`, `rubric` (written answers), `_harness.py` (shared) |
| `manifest/` | `resolve.py` (download rows at pinned revisions), `build.py` (freeze), `context.py` (context-length check), `sources/` (per-dataset readers) |
| `images.py`, `sandbox/` | Docker images for graders; isolated workspaces |
| `telemetry/` | `gpu.py`, `system.py` (CPU/RAM), `storage.py`, `vllm_metrics.py` (KV cache, prefix cache), `hosting.py` (VM timeline) |
| `cost.py` | Cost ledger: timeline hours x rates, per-run attribution, excluded time |
| `forecast/` | `plan10.py` (the 10-model forecast), `fullrun.py` (full-run cost model), `granite.py` / `devstral.py` (pre-run forecasts), `estimator.py` (shared, pre-pilot) |
| `report/` | `model_report.py` (run report), `casefiles.py` (per-case files), `metrics_catalog.py` (150 metrics), `compare.py`, `dashboard.py`, `resultsdoc.py`, `summary.py`, `modelstatus.py`, `ledger.py`, `readiness.py` |
| `smoke.py`, `mock_server.py`, `verify_graders.py`, `review.py` | Smoke tests, the mock model, grader verification, rubric review |

## The scripts (`ops/`)

| Script | Where | What it does |
|---|---|---|
| `scripts/vm_bootstrap.sh` | VM | One-time setup of a fresh VM: Docker, Python env, code (about 14 min) |
| `scripts/prepare_harnesses.sh` | VM | Clones the official evaluation harnesses at pinned commits |
| `scripts/serve_model.sh` | VM | `--check` verifies the vLLM image and flags; no flag downloads the pinned weights and starts vLLM; `--stop` stops it |
| `scripts/pipeline.sh` | VM | Unattended run for one model: flag check, serve, smoke tests, scored run, report, stop vLLM. Writes `results/PIPELINE_STATUS`. Never stops the VM |
| `scripts/run_pilot.sh` | VM | Scored run for one model; rerunning resumes |
| `scripts/qwen_relaxed.sh` | VM | Session A: Qwen at relaxed limits, with a deliberate interrupt-and-resume test |
| `scripts/devstral.sh` | VM | Session B: Devstral at standard limits |
| `scripts/granite_chain.sh` | VM | One Klavis chain (AG-31 or AG-32) for Granite; `SPEND_LIMIT`, `MAXH` |
| `scripts/klavis_checkout.sh` | VM or Mac | Clones the Klavis repo at the pinned commit (AG-31, AG-32 only) |
| `scripts/chain_images.sh` | VM or Mac | Builds the chain's agent and verifier images before the timed run (excluded setup) |
| `scripts/chain_gold.sh` | VM | Reference-solution check of the chain verifier before the model starts |
| `scripts/execeval.sh` | VM | Optional official SAFIM execution backend |
| `scripts/watchdog.sh` | VM | Maximum-runtime cutoff for unattended runs |
| `watch_terminal.sh` | Mac | Live terminal view of a run (cases, chain steps, GPU) |
| `watch_live.sh` | Mac | Live HTML view (`reports/live.html`) |

## Main commands

| Command | Output |
|---|---|
| `cbench resolve`, `freeze`, `verify-manifest`, `check-context` | Build and check the case list |
| `cbench prepare-images`, `verify-graders` | Grader images and proof |
| `cbench smoke`, `run`, `status`, `regrade`, `grade-manual` | Run and grade |
| `cbench chain-prepare`, `chain-build`, `chain-gold` | Klavis chains |
| `cbench hosting mark` | Add a timeline event (VM start or stop, excluded time) |
| `cbench report <run dir>` | `reports/<run>/` |
| `cbench compare` | `reports/comparison_*/` |
| `cbench dashboard` | `reports/dashboard.html` |
| `cbench results-doc`, `summary`, `models-status`, `readiness` | `docs/RESULTS.md`, `reports/summary.md`, `docs/MODELS_AND_STATUS.md`, `reports/READINESS.md` |
| `cbench cost-model`, `forecast10` | `reports/full_run_cost_432.md`, `reports/forecast_plan/` + `docs/FORECAST_REPORT_INPUT.md` input |
| `make test`, `make dashboard`, `make mock-run` | Tests, dashboard, mock run |
