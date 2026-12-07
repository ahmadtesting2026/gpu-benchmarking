# Decisions and notes

Decisions made with the user, with dates, plus answers to recurring questions. Results and costs themselves are in `docs/RESULTS.md`, `docs/MODELS_AND_STATUS.md` and `docs/FORECAST_REPORT_INPUT.md`.

## Scope decisions

| Date | Decision |
|---|---|
| 2026-12-07 | **10 models.** Llama removed, GPT-OSS-120B added (OpenAI, MoE, 116.8B total / 5.1B active, native MXFP4). |
| 2026-12-07 | **Hardware: NVIDIA H100 80 GB and B300 288 GB only.** No A100, H200 or other types. 1x H100: Granite 4.2 8B, Qwen3.5-9B, Mellum 2.1 12B, Devstral Small 2, Qwen3-Coder 30B-A3B, GPT-OSS-120B. B300: GLM-5.3 (4), Amazon Ergo (4), Mistral Large 4 (8), Kimi K3.1 Pro (8). Counts are preliminary until validated. |
| 2026-12-07 | **Everything runs on Nebius** and is reported as Nebius cash (no AI Farm). |
| 2026-12-07 | **Prices:** H100 spot $0.79, H100 on-demand $4.50, B300 on-demand $9.50 per GPU-hour. B300 spot is "From $0.99", a floor, used only as the all-spot scenario. |
| 2026-12-07 | **The 66 fresh cases are not part of the benchmark.** Each model gets up to 368 cases (366 public + 2 Klavis chains). |
| 2026-12-07 | **Greenfield IDE evaluation: 4 wall-clock hours per model** on the same VM session. Priced in the forecast; the test itself is not built yet. |
| 2026-12-07 | **Per-model categories** (each model is tested only on the categories it suits). See below. The cost forecast still prices all four categories for every model until it is re-run with this assignment. |
| 2026-12-06 | Granite 4.2 8B: AG-31 and AG-32 chains run as separate VM sessions; seeded-random selection for unspecified public rows, pilot rows included. |

## Categories per model

| Model | Categories |
|---|---|
| IBM Granite 4.2 8B | Understanding & Communication, Code Generation |
| Qwen3.5-9B | Understanding & Communication, Code Generation |
| JetBrains Mellum 2.1 12B Thinking | Code Generation, Quality & Maintenance |
| Mistral Devstral Small 2 24B | Quality & Maintenance, Agentic Programming |
| Qwen3-Coder-30B-A3B | Code Generation, Quality & Maintenance, Agentic Programming |
| GPT-OSS-120B | Understanding & Communication, Code Generation, Agentic Programming |
| Z.ai GLM-5.3 | all four |
| Mistral Large 4 | all four |
| Amazon Ergo | all four |
| Moonshot Kimi K3.1 Pro | all four |

Reasons: small general models suit explanation and short code (Granite scored 0 of 23 chain steps); Mellum is built for completion and IDE code quality; Devstral is an agentic software-engineering model; Qwen3-Coder is a coding and agent model; GPT-OSS is strong at reasoning and tool use; the frontier models are the high-capability baseline. Caveat: the original spec said every model runs all four categories. Models that skip a category cannot be ranked on it, and "not tested" must never be shown as a failure. A shared core (for example SWE-QA-Pro, BigCodeBench, SWE-PolyBench, BFCL) would keep an overall ranking possible.

## Precision and quantization (default)

- Quantized (publisher's pre-quantized checkpoints, nothing quantized by us): Devstral (FP8), GLM-5.3 (FP8), Mistral Large 4 (FP8), GPT-OSS-120B (MXFP4), Amazon Ergo (MXFP4), Kimi K3.1 Pro (MXFP4 weights, MXFP8 activations).
- Full BF16: Granite 4.2 8B, Qwen3.5-9B, Mellum 2.1, Qwen3-Coder.
- KV cache is BF16 for every model. FP8 KV cache is possible but would be a declared deviation.
- Amazon Ergo at 4-bit is still 1.1T total / 55B active parameters; 626 GB of weights (pure 4-bit would be about 553 GB; block scales plus BF16 attention and shared experts and FP32 embeddings add the rest).
- Optional precision experiment: Qwen3-Coder FP8 vs BF16.

## Comparing open-weight GPU cost with commercial APIs

Open-weight cost is GPU-hours x hourly rate (fixed per hour, idle included); commercial cost is tokens x price (variable). Compare them three ways:
1. **Cost per successful task** on the same cases and graders (the main number; it includes quality).
2. **Effective price per million tokens** of the GPU = hourly cost / tokens per hour at a realistic load (one request at a time makes the GPU look expensive; batching many users lowers it).
3. **Break-even volume** = monthly GPU cost / API price per token: below it the API is cheaper, above it self-hosting is.
Include idle and setup time, storage, engineering time and data-control policy on the GPU side; cached-input pricing and rate limits on the API side. Tokens are not equal across models (tokenizers, verbosity), so per-token prices alone mislead. Commercial baselines can run through the same `cbench` runner via the approved gateway; a token price table and per-token cost path still need building.

## Other benchmarks and tools considered

- **Terminal-Bench 2.0** (tbench.ai, 89 hard terminal tasks, Harbor framework, released November 2025): end-to-end terminal work across sysadmin, security, data, ML and software. Same task format as Klavis, so our chain runner could run it with a small adapter. Low signal for small models (about 15% pass). If added: 10 to 20 tasks in Agentic Programming for the agentic models only, reported separately. Not adopted yet.
- **Evaluation and observability tools:** Opik (Comet), Langfuse, Arize Phoenix, LangSmith, Braintrust, W&B Weave, DeepEval, Promptfoo trace and score LLM applications; Inspect AI, lm-evaluation-harness and HELM are model-benchmarking frameworks. None is a single industry standard. `cbench` stays the benchmark engine (pinned cases, hidden answers, official graders, GPU telemetry, cost per success); an exporter to a self-hosted Langfuse or Opik could be added for browsing transcripts and human review. LangSmith's hosted version sends data to LangChain's servers.
- **Notebooks:** not used. Runs are scripts so they are repeatable, unattended and testable, and a notebook left open on a GPU VM keeps billing. Notebooks work on Nebius (Jupyter over an SSH tunnel, or Nebius standalone applications), but are only recommended on the Mac for exploring the JSON results.

## Open items

- Re-run the cost forecast with the per-model categories.
- Build the remaining public-case selection, the FreshStack adapter, the 12 single Klavis steps and the greenfield test.
- Live B300 spot price and capacity; pinned revisions and real checkpoint sizes for Mistral Large 4, GLM-5.3 and Kimi.
- Import the final Nebius bill; human spot-check of AI-graded answers; delete the disk after confirmation.
