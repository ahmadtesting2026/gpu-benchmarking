# Open-weight coding benchmark: cost forecast, inputs for the report

Everything below is generated from `reports/forecast_plan/forecast_plan.json` (command `cbench forecast10`). Hardware: NVIDIA H100 80 GB and NVIDIA B300 288 GB only. All cost is Nebius cash. All figures are USD. Each figure is given as low / base / high.

## 1. What is being costed

- 10 open-weight models: IBM Granite 4.2 8B, Qwen3.5-9B, JetBrains Mellum 2.1 12B Thinking, Mistral Devstral Small 2 24B, Qwen3-Coder-30B-A3B-Instruct, GPT-OSS-120B, Z.ai GLM-5.3, Mistral Large 4, Amazon Ergo, Moonshot Kimi K3.1 Pro. Llama is excluded.
- Per model: 366 public main cases + 2 long multi-step chains (Klavis AG-31 with 8 steps, AG-32 with 15 steps) = **368 cases per model**, plus a **greenfield IDE evaluation of 4 hours per model** on the same VM and GPUs. The 66 fresh custom cases are not part of this benchmark.
- 3,680 attempts for 10 models. One attempt per case; concurrency 1.
- Deployments (GPU counts are preliminary until validated against checkpoint memory, engine compatibility, context length, KV cache, concurrency and distributed-inference needs):

| Model | Hardware | Precision | Params (total / active) | Weights GB (basis) |
|---|---|---|---|---|
| IBM Granite 4.2 8B | 1× H100 | BF16 | 8B dense (IBM: 8B; Hugging Face metadata 8.79B) | 18 (measured) |
| Qwen3.5-9B | 1× H100 | BF16 | 9B dense | 19 (measured) |
| JetBrains Mellum 2.1 12B Thinking | 1× H100 | BF16 | 12B total, 2.5B active (MoE) | 24 (estimate from parameters) |
| Mistral Devstral Small 2 24B | 1× H100 | FP8 (official checkpoint; effective compute precision recorded in the run) | 24B dense | 26 (measured) |
| Qwen3-Coder-30B-A3B-Instruct | 1× H100 | BF16 | 30.5B total, 3.3B active (MoE) | 61 (estimate from parameters) |
| GPT-OSS-120B | 1× H100 | MXFP4 (native) | 116.8B total, 5.1B active (MoE) | 65 (estimate; MXFP4 checkpoint about 60 to 65 GB) |
| Z.ai GLM-5.3 | 4× B300 | FP8 | 744B total, 40B active (MoE) | 744 (estimate: parameters x 1 byte) |
| Mistral Large 4 | 8× B300 | FP8 | about 1T total, 49B active (52B with embeddings) | 1,000 (estimate: parameters x 1 byte) |
| Amazon Ergo | 4× B300 | MXFP4 (routed experts; attention and shared experts BF16) | 1.1T total (1,105.6B), 55B active (MoE) | 626 (published download size) |
| Moonshot Kimi K3.1 Pro | 8× B300 | MXFP4 weights, MXFP8 activations | about 2.8T total, 104B active (MoE) | 1,500 (estimate: 2.8T x about 0.53 bytes) |

## 2. Prices used (USD per GPU-hour)

- H100 spot 0.79 (confirmed by the Nebius bill: $1.84 for 2.33 GPU-hours). H100 on-demand 4.50.
- B300 on-demand 9.50 (Nebius price list). B300 spot: the price list says 'From $0.99', which is a FLOOR, not a quote; the live price may be higher. It is used as the 'spot' case.
- Disk: Network SSD about $0.0000979 per GiB-hour, sized to the weights (400 GiB minimum; 932 to 2,025 GiB for the B300 models). Compute rates already include the VM's CPU and RAM.

## 3. Final totals

| Scenario | 368 cases + 4 h greenfield, x 10 models |
|---|---|
| A. All spot: H100 at $0.79, B300 at the $0.99 floor | **$268 / $488 / $1,750** |
| B. Mixed: H100 at spot $0.79, B300 on-demand $9.50 | $2,168 / $4,122 / $15,291 |
| C. All on-demand: H100 $4.50, B300 $9.50 | **$2,355 / $4,372 / $15,911** |

Scenario A is the lower bound (spot, with B300 at its floor price). Scenario C is the upper price scenario (no interruption risk). Scenario B exists because the B300 spot price is unconfirmed.

GPU-hours: H100 50.5 / 67.4 / 167.1; B300 223.3 / 427.0 / 1,591.2.

## 4. Per model

Cost per model (366 cases + 2 chains = 368, plus 4 h greenfield, one VM session including one-time setup), low / base / high:

| Model | Hardware | GPU-hours | Spot (H100 $0.79, B300 $0.99) | On-demand (H100 $4.50, B300 $9.50) | Evidence |
|---|---|---|---|---|---|
| IBM Granite 4.2 8B | 1× H100 | 12.3 / 14.8 / 25.1 | $10.16 / $12.28 / $20.80 | $55.64 / $67.25 / $114 | analogy, measured decode speed |
| Qwen3.5-9B | 1× H100 | 10.5 / 13.5 / 25.2 | $8.70 / $11.19 / $20.93 | $47.61 / $61.26 / $115 | measured |
| JetBrains Mellum 2.1 12B Thinking | 1× H100 | 7.0 / 10.5 / 36.0 | $5.78 / $8.72 / $29.83 | $31.62 / $47.75 / $163 | assumption, roofline decode model |
| Mistral Devstral Small 2 24B | 1× H100 | 7.9 / 9.9 / 17.6 | $6.56 / $8.21 / $14.55 | $35.90 / $44.92 / $79.67 | measured |
| Qwen3-Coder-30B-A3B-Instruct | 1× H100 | 6.3 / 8.5 / 24.0 | $5.22 / $7.04 / $19.88 | $28.57 / $38.55 / $109 | analogy, roofline decode model |
| GPT-OSS-120B | 1× H100 | 6.6 / 10.2 / 39.3 | $5.43 / $8.42 / $32.55 | $29.74 / $46.09 / $178 | assumption, roofline decode model |
| Z.ai GLM-5.3 | 4× B300 | 38.8 / 75.2 / 300.5 | $39.40 / $76.40 / $305 | $369 / $716 / $2,863 | assumption, roofline decode model |
| Mistral Large 4 | 8× B300 | 63.2 / 111.8 / 363.0 | $63.68 / $113 / $366 | $602 / $1,064 / $3,455 | analogy, roofline decode model |
| Amazon Ergo | 4× B300 | 33.9 / 66.4 / 266.7 | $34.29 / $67.25 / $270 | $322 / $632 / $2,539 | assumption, roofline decode model |
| Moonshot Kimi K3.1 Pro | 8× B300 | 87.4 / 173.7 / 660.9 | $88.72 / $176 / $671 | $833 / $1,654 / $6,295 | assumption, roofline decode model |

Where the wall-clock hours go per model (base level):

| Model | 366 cases | 2 chains | Greenfield | One-time setup | Total |
|---|---|---|---|---|---|
| IBM Granite 4.2 8B | 5.34 | 3.85 | 4.00 | 0.89 | 14.81 |
| Qwen3.5-9B | 4.57 | 3.40 | 4.00 | 0.89 | 13.50 |
| JetBrains Mellum 2.1 12B Thinking | 2.81 | 2.39 | 4.00 | 0.90 | 10.52 |
| Mistral Devstral Small 2 24B | 2.44 | 2.18 | 4.00 | 0.91 | 9.90 |
| Qwen3-Coder-30B-A3B-Instruct | 1.56 | 1.67 | 4.00 | 1.01 | 8.49 |
| GPT-OSS-120B | 2.53 | 2.23 | 4.00 | 1.02 | 10.15 |
| Z.ai GLM-5.3 | 6.47 | 4.49 | 4.00 | 2.95 | 18.79 |
| Mistral Large 4 | 3.21 | 2.62 | 4.00 | 3.68 | 13.97 |
| Amazon Ergo | 5.38 | 3.86 | 4.00 | 2.62 | 16.60 |
| Moonshot Kimi K3.1 Pro | 6.92 | 4.75 | 4.00 | 5.11 | 21.71 |

## 5. How the low / base / high figures are calculated

They are three scenarios, not a statistical interval. Each input has a good, typical and bad value; low uses all the good values together, base all the typical ones, high all the bad ones. Because the inputs compound, high is a stress case and low a best case.

| Input | Low | Base | High |
|---|---|---|---|
| Per-case time (measured Qwen3.5-9B pilot, same dataset) | smaller of mean and median | mean | larger of 1.3 x mean and (mean + p95) / 2 |
| H100 decode speed | 3,150 GB/s effective bandwidth | 2,945 GB/s plus 0.1 ms per token | 2,300 GB/s plus 1.5 ms per token |
| Multi-GPU B300 decode | 40% (4 GPUs) / 33% (8) of aggregate bandwidth, 2 ms communication | 25% / 20%, 4 ms | 15% / 12%, 7 ms |
| MoE routing overhead on one GPU | 0.5 ms per token | 1.5 ms | 3 ms |
| Output length vs Qwen3.5-9B | model value (e.g. Granite 0.8) | 1.0 (instruct models lower) | 1.4 |
| Both Klavis chains, at the Qwen pace | 2.0 h | 3.4 h (Granite's measured 3.85 h converted to the Qwen pace) | 8.5 h (a model that keeps iterating) |
| Idle fraction | 3% | 8% | 15% |
| One-time setup (plus measured 14 min VM boot and bootstrap) | 0.4 GB/s load, 3 min engine start, 0.3 h grader images | 0.195 GB/s (measured), 6 min, 0.5 h | 0.15 GB/s, 20 min, 1.3 h |

Steps: (1) per case, model-response time is scaled by the model's decode speed and output length; tool and grading time stay as measured. (2) Add the 366 public cases by dataset (FreshStack and the 12 single Klavis steps have no pilot proxy: category mean and the measured Granite chain step time). (3) Add the 2 chains, multiply scoring time by (1 + idle), add the fixed 4 h greenfield evaluation and the one-time setup (weights download and cold load, engine start, grader images, billed on all GPUs). (4) Multiply by GPU count and hourly rate, add disk.

Decode model: seconds per token = GB read per token / effective bandwidth + fixed overhead. The H100 constants are fitted to two measured runs (Qwen3.5-9B 150.5 tokens/s, Devstral Small 2 113 tokens/s) and checked on a third (Granite 4.2 8B, 125.4 tokens/s, inside the low-high band).

## 6. Why spot and on-demand differ

- Same GPU-hours, different hourly rate. H100 on-demand is 5.7 times spot ($4.50 vs $0.79). B300 on-demand is 9.6 times the spot floor ($9.50 vs $0.99).
- Because the four B300 models are about 99% of the base cost, the B300 price assumption decides the total: base cost is $488 at the spot floor and $4,122 with B300 on-demand.
- Spot VMs (preemptible) can be interrupted and the live spot price can exceed $0.99; no cost for restarts is included. Our runner saves every case or chain step and resumes without double-counting, but a long chain on 8 GPUs could lose time. On-demand has no interruption risk.
- The six H100 models together cost about $55.86 at spot (base) and $306 on-demand.
- Credits: $25.00 promotional; about $17.54 left by the timeline estimate (the real bill is not yet imported). The H100 models fit within it; the B300 models are paid cash.

## 7. What is measured and what is an estimate

- Measured: Qwen3.5-9B (14/40 standard limits, 18/40 relaxed limits on the 40-case pilot), Devstral Small 2 (16/40), Granite 4.2 8B on the two chains (0 of 8 and 0 of 15 steps; 0.56 h and 3.29 h of scoring), download speed (about 195 MB/s), vLLM load times, and the Qwen per-case times used to scale to the public cases.
- Estimated (not measured): everything for Mellum, Qwen3-Coder, GPT-OSS-120B, GLM-5.3, Mistral Large 4, Ergo and Kimi K3.1 Pro; the B300 multi-GPU decode speeds; chain hours for base and high; output lengths of unmeasured models; checkpoint sizes of Mistral Large 4, GLM-5.3 and Kimi (Ergo's 626 GB is published; the others are parameter-count estimates).
- The 12 single Klavis steps (4 generation, 8 maintenance) and the 20 FreshStack cases have no pilot data; they are priced from measured Granite chain step times and the category mean.

## 8. Caveats to state in the report

- GPU counts and single-H100 fit (Qwen3-Coder 61 GB, GPT-OSS-120B about 65 GB) are unvalidated.
- The B300 spot price 'From $0.99' is a floor and capacity for 4 or 8 B300 is unconfirmed.
- The pilot has 10 cases per category and one attempt per case; per-case means are noisy, so the ranges are wide on purpose.
- Optional runs are not in the totals: GPT-OSS-120B at high reasoning effort (about $2 / $7 / $44 more at spot) and running the H100 models on 1 B300.
- Written-answer cases in the pilots were graded by Claude, not a human.
