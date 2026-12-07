# Models and benchmark status

Generated 2026-12-07T21:10:56.706+00:00 by `cbench models-status` from `configs/forecast/plan10.yaml`, the measured reports and the forecast. Hardware: NVIDIA H100 80 GB and B300 288 GB only. GPU counts are preliminary until validated against checkpoint memory, engine compatibility, context length, KV cache, concurrency and distributed-inference needs. Total parameters set the memory for weights; active parameters set per-token compute: never size memory from active parameters alone.

## 1. Scope

- 10 open-weight models, 4 categories, 25 developer subtasks, 13 public datasets, **434 cases per model** = 368 public + 66 fresh; 4,340 attempts for one complete run. Llama is excluded.
- Categories: Understanding & Communication 150, Code Generation 154, Quality & Maintenance 98, Agentic Programming 32 (the 2 long Klavis chains are in the public 368).
- Cost estimates cover the 368 public attempts and, separately, the 66 fresh cases.

## 2. Model registry

| # | Model | Origin | Size (total / active) | Precision | GPUs | Weights (GB) | Checkpoint | Categories tested | Optional cross-hardware |
|---|---|---|---|---|---|---|---|---|---|
| 1 | IBM Granite 4.2 8B | United States | 8B dense (IBM: 8B; Hugging Face metadata 8.79B) | BF16 | 1× H100 | 18 (measured) | `ibm-granite/granite-4.2-8b@a7042144 (pinned 2026-12-06)` | Understanding, Generation | 1× B300 (feasible) |
| 2 | Qwen3.5-9B | China | 9B dense | BF16 | 1× H100 | 19 (measured) | `Qwen/Qwen3.5-9B@c2022362` | Understanding, Generation | 1× B300 (feasible) |
| 3 | JetBrains Mellum 2.1 12B Thinking | Czech Republic | 12B total, 2.5B active (MoE) | BF16 | 1× H100 | 24 (estimate from parameters) | `JetBrains/Mellum2.1-12B-A2.5B-Thinking (standard checkpoint, no MTP, no speculative decoding; revision to pin)` | Generation, Maintenance | 1× B300 (feasible) |
| 4 | Mistral Devstral Small 2 24B | France | 24B dense | FP8 (official checkpoint; effective compute precision recorded in the run) | 1× H100 | 26 (measured) | `mistralai/Devstral-Small-2-24B-Instruct-2512@d9ff3a2e` | Maintenance, Agentic | 1× B300 (feasible) |
| 5 | Qwen3-Coder-30B-A3B-Instruct | China | 30.5B total, 3.3B active (MoE) | BF16 | 1× H100 | 61 (estimate from parameters) | `Qwen/Qwen3-Coder-30B-A3B-Instruct (BF16 primary; revision to pin)` | Generation, Maintenance, Agentic | 1× B300 (feasible) |
| 6 | GPT-OSS-120B | United States | 116.8B total, 5.1B active (MoE) | MXFP4 (native) | 1× H100 | 65 (estimate; MXFP4 checkpoint about 60 to 65 GB) | `openai/gpt-oss-120b (native MXFP4, medium reasoning effort; revision to pin)` | Understanding, Generation, Agentic | 1× B300 (feasible) |
| 7 | Z.ai GLM-5.3 | China | 744B total, 40B active (MoE) | FP8 | 4× B300 | 744 (estimate: parameters x 1 byte) | `zai-org/GLM-5.3 (FP8; revision to pin)` | all four | none: not practical on H100 |
| 8 | Mistral Large 4 | France | about 1T total, 49B active (52B with embeddings) | FP8 | 8× B300 | 1,000 (estimate: parameters x 1 byte) | `mistralai/Mistral-Large-4-1T-A52B (FP8; revision to pin)` | all four | none: not practical on H100 |
| 9 | Amazon Ergo | United States | 1.1T total (1,105.6B), 55B active (MoE) | MXFP4 (routed experts; attention and shared experts BF16) | 4× B300 | 626 (published download size) | `Amazon-FMR/Ergo (native MXFP4, 626 GB published; revision to pin)` | all four | none: not practical on H100 |
| 10 | Moonshot Kimi K3.1 Pro | China | about 2.8T total, 104B active (MoE) | MXFP4 weights, MXFP8 activations | 8× B300 | 1,500 (estimate: 2.8T x about 0.53 bytes) | `moonshotai/Kimi-K3.1-Pro (MXFP4 weights, MXFP8 activations; revision to pin)` | all four | none: not practical on H100 |

Rules from the benchmark spec:

- **IBM Granite 4.2 8B**: IBM. Reasoning and general-purpose instruction model; small enterprise baseline. Thinking mode on; reasoning parser plugin from the model repo.
- **Qwen3.5-9B**: Alibaba/Qwen. Record whether thinking mode is enabled and freeze the mode before the scored run (frozen: thinking on).
- **JetBrains Mellum 2.1 12B Thinking**: JetBrains. Standard Thinking checkpoint; no speculative decoding and no separate MTP checkpoint in the baseline.
- **Mistral Devstral Small 2 24B**: Mistral AI. Official FP8 checkpoint; record the effective compute precision.
- **Qwen3-Coder-30B-A3B-Instruct**: Alibaba/Qwen. BF16 primary (an FP8 checkpoint is a separate optional precision experiment). 61 GB of weights on one H100 must be validated.
- **GPT-OSS-120B**: OpenAI. Native MXFP4, do not convert to BF16 or quantize further. Medium reasoning effort is the baseline, high is optional. Record reasoning tokens separately from answer tokens.
- **Z.ai GLM-5.3**: Z.ai / Zhipu AI. FP8; official repository https://github.com/zai-org/GLM-5.
- **Mistral Large 4**: Mistral AI. FP8; validate distributed-inference compatibility, actual tensor precision and available KV cache before the full run.
- **Amazon Ergo**: Amazon. Native MXFP4 primary (MXFP8 and BF16 variants exist). MXFP4 reduces storage and memory, not the parameter count. Published context 1M, benchmark context 16,384.
- **Moonshot Kimi K3.1 Pro**: Moonshot AI. Native MXFP4 weights with MXFP8 activations; validate the official serving config, runtime compatibility and the actual checkpoint size.

Fit notes (preliminary):

- **Qwen3-Coder-30B-A3B-Instruct**: 61 GB of weights on an 80 GB card leaves about 10 GB for KV cache at 0.90 memory use: validate at the chosen context.
- **GPT-OSS-120B**: about 65 GB of weights on one 80 GB card: tight, validate KV cache at 16,384 context.
- **Z.ai GLM-5.3**: 744 GB on 4 x 288 GB = 1,152 GB leaves about 400 GB for KV cache and buffers: plausible, unconfirmed.
- **Mistral Large 4**: about 1 TB on 8 x 288 GB = 2,304 GB: plausible, unconfirmed; inter-GPU fabric and actual tensor precision must be validated.
- **Amazon Ergo**: 626 GB on 4 x 288 GB = 1,152 GB leaves about 500 GB for KV cache: plausible. MXFP4 reduces storage and memory, not the 1.1T parameter count. Benchmark context is limited to 16,384 tokens (published maximum 1M).
- **Moonshot Kimi K3.1 Pro**: about 1.5 TB on 8 x 288 GB = 2,304 GB: plausible, unconfirmed; actual checkpoint size and serving config must be validated.

## 3. What has been benchmarked and what has not

| Model | Benchmarked so far | Not yet run |
|---|---|---|
| IBM Granite 4.2 8B | AG-31 (8 steps): 0/8 steps passed, chain not passed; AG-32 (15 steps): 0/15 steps passed, chain not passed | the 366 public main cases and the 66 fresh cases |
| Qwen3.5-9B | 40-case pilot: 14/40 passed; 40-case pilot (relaxed limits): 18/40 passed | the 2 Klavis chains and the 366 public main cases (only the 40-case pilot subset ran); the 66 fresh cases |
| JetBrains Mellum 2.1 12B Thinking | nothing | everything: no run, no pinned revision, not launched |
| Mistral Devstral Small 2 24B | 40-case pilot: 16/40 passed | the 2 Klavis chains and the 366 public main cases (only the 40-case pilot subset ran); the 66 fresh cases |
| Qwen3-Coder-30B-A3B-Instruct | nothing | everything: no run, no pinned revision, not launched |
| GPT-OSS-120B | nothing | everything: no run, no pinned revision, not launched |
| Z.ai GLM-5.3 | nothing | everything: no run, no pinned revision, not launched |
| Mistral Large 4 | nothing | everything: no run, no pinned revision, not launched |
| Amazon Ergo | nothing | everything: no run, no pinned revision, not launched |
| Moonshot Kimi K3.1 Pro | nothing | everything: no run, no pinned revision, not launched |

Pilot result summary: Qwen3.5-9B 14/40 (standard limits) and 18/40 (relaxed limits); Devstral Small 2 16/40; Granite 4.2 8B 0 of 23 chain steps (0/8 and 0/15). One attempt per case; differences of a few cases are within noise. Written answers were graded by Claude, not by a human.

Optional runs not done and not in the cost totals: GPT-OSS-120B at high reasoning effort; every cross-hardware run (H100 models on 1× B300).

## 4. Dataset registry and case allocation

| Dataset | Understanding | Generation | Maintenance | Agentic | Total | Adapter / grader status | Pilot cases run | Notes |
|---|---|---|---|---|---|---|---|---|
| SWE-QA-Pro | 20 | 0 | 0 | 0 | 20 | built (repo Q&A, read-only agent) | 4 | rubric graded by Claude (AI-graded), human spot-check pending; 16 more rows to select |
| Long Code Arena | 40 | 0 | 0 | 0 | 40 | built (commit messages and module summaries) | 6 | rubric graded by Claude; 34 more rows to select |
| SWE-PRBench | 20 | 0 | 20 | 0 | 40 | built for the review task (maintenance); the understanding variant is not adapted | 2 | use distinct cases for the two categories; hide review comments and PR descriptions |
| FreshStack | 20 | 0 | 0 | 0 | 20 | NOT built (retrieval benchmark, needs a grounded Q&A adaptation) | 0 | give every model identical documentation; do not mix retrieval quality with generation quality |
| SWT-Bench | 10 | 0 | 10 | 0 | 20 | built for test generation (maintenance); the diagnosis variant is not adapted | 2 | generated tests must fail on the buggy version and pass on the fixed one |
| BigCodeBench (Instruct) | 0 | 40 | 0 | 0 | 40 | built | 3 | hidden unit tests, pass@1 |
| SAFIM | 0 | 80 | 0 | 0 | 80 | built (block, control, API) | 5 | executed with our g++ runner unless ExecEval is built; label adapted FIM for models without native FIM tokens; report autocomplete latency separately |
| GitChameleon 2.0 | 0 | 20 | 0 | 0 | 20 | built | 2 | pin package versions; identical version docs to every model |
| Multi-step SWE (Klavis) | 0 | 4 | 8 | 2 | 14 | chains built and run (AG-31, AG-32); the 12 single steps are NOT built | 0 | report step-level and whole-chain success separately; keep the two chains identifiable |
| SWE-PolyBench (Verified) | 0 | 0 | 10 | 0 | 10 | built | 2 | hidden regression and targeted tests |
| MLCQ | 0 | 0 | 40 | 0 | 40 | built (code smells) | 4 | broader architectural debt needs separately authored cases |
| BFCL (multi-turn) | 0 | 0 | 0 | 20 | 20 | built (pinned release and evaluator) | 8 | pin a specific BFCL release |
| RepoTransBench | 0 | 0 | 0 | 4 | 4 | built (Python to Java, whole project) | 2 | no substitute dataset without approval |
| Fresh custom cases | 40 | 10 | 10 | 6 | 66 | NOT authored (66 cases, deferred) | 0 | report public and fresh scores separately |
| **Total** | **150** | **154** | **98** | **32** | **434** | | 40 | |

The public datasets sum to 368 (the fresh row is the other 66). The 40-case pilot covered 10 cases per category; the other 326 main rows are not selected yet (the 2 chains are separate) (`cbench select434` is not built).

## 5. Cost summary (details: `reports/forecast_plan/forecast_plan.md`)

- Prices (USD per GPU-hour): H100 spot $0.79, H100 on-demand $4.50, B300 on-demand $9.50.
- Public scope (3,680 attempts), H100 at spot and B300 at on-demand, low / base / high: **$2,168 / $4,122 / $15,291**; everything on-demand $2,355 / $4,372 / $15,911.
- Full scope (4,340 attempts): **$2,203 / $4,231 / $15,885**.
- The B300 models are 99% of the base public-scope cost; the six H100 models together cost about $56 at spot (base).

## 6. Open items

- Pin revisions for every checkpoint not yet pinned (Mellum, GPT-OSS, Mistral Large 4, GLM-5.3, Ergo, Kimi, Qwen3-Coder) and read the real checkpoint sizes.
- Validate the preliminary GPU counts (GLM-5.3 4× B300, Mistral Large 4 8× B300, Ergo 4× B300, Kimi 8× B300) and the single-H100 fit of Qwen3-Coder and GPT-OSS-120B.
- Live Nebius B300 spot price and capacity (the headline uses on-demand $9.50).
- Build the selection of the 328 remaining public rows, the FreshStack adaptation, the 12 single Klavis steps and the other-category variants of SWE-PRBench and SWT-Bench.
- Author the 66 fresh cases (deferred); import the real Nebius bill; spot-check AI grades; delete the disk only after confirmation.
