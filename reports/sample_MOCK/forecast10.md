> **MOCK — workload from the mock run, not measured.**

# 10-model × 432-case cost forecast

Generated 2026-12-06T05:16:28.603+00:00. Workload source: **MOCK (not measured)** (run mock-pilot). Concurrency 1.

> Workload is NOT measured yet: every number below is a planning assumption.

| Model | Checkpoint | Site / hardware | Precision | Memory fit | GPU-hours (low / base / high) | Cost (low / base / high) | Evidence |
|---|---|---|---|---|---|---|---|
| Granite 4.2 8B | UNRESOLVED | AI Farm, 1× H100 | bf16 (assumed) | likely (8B BF16 ~16 GB) — unconfirmed | 0.3 / 0.5 / 1.3 | 0.3 × R_AIF_H100 / 0.5 × R_AIF_H100 / 1.3 × R_AIF_H100 | analogy, assumption, assumption (workload not yet measured) |
| Mellum 2.1 Thinking | UNRESOLVED | AI Farm, 1× H100 | unknown | unconfirmed (size not verified) | 0.3 / 0.5 / 1.3 | 0.3 × R_AIF_H100 / 0.5 × R_AIF_H100 / 1.3 × R_AIF_H100 | assumption, assumption (workload not yet measured) |
| Devstral Small 2 | mistralai/Devstral-Small-2-24B-Instruct-2512@d9ff3a2e | AI Farm, 1× H100 | fp8 weights (checkpoint-native) | confirmed by size (25.8 GB FP8 on 80 GB); replace with pilot measurement if Devstral runs | 0.3 / 0.5 / 1.3 | 0.3 × R_AIF_H100 / 0.5 × R_AIF_H100 / 1.3 × R_AIF_H100 | analogy, assumption, assumption (workload not yet measured) |
| Llama 3.3 70B | meta-llama/Llama-3.3-70B-Instruct (revision to pin; gated licence) | AI Farm, 4× H100 | bf16 TP=4 (assumed) | likely (141 GB BF16 on 320 GB) — unconfirmed | 1.0 / 2.1 / 5.3 | 1.0 × R_AIF_H100 / 2.1 × R_AIF_H100 / 5.3 × R_AIF_H100 | analogy, assumption, assumption (workload not yet measured) |
| Mistral Large 4 | UNRESOLVED | AI Farm, 8× B300 | unknown | unconfirmed | 2.1 / 4.1 / 10.5 | 2.1 × R_AIF_B300 / 4.1 × R_AIF_B300 / 10.5 × R_AIF_B300 | assumption, assumption (workload not yet measured) |
| Amazon Ergo | UNRESOLVED | AI Farm, 8× B300 | unknown | unconfirmed | 2.1 / 4.1 / 10.5 | 2.1 × R_AIF_B300 / 4.1 × R_AIF_B300 / 10.5 × R_AIF_B300 | assumption, assumption (workload not yet measured) |
| Qwen3.5-9B | Qwen/Qwen3.5-9B@c2022362 | Nebius, 1× H100 | bf16 | confirmed by size (19.3 GB); pilot measurement replaces priors | 0.3 / 0.5 / 1.3 | $0 / $0 / $1 (placeholder rate) | assumption (workload not yet measured), measured |
| Qwen3-Coder-30B-A3B-Instruct | Qwen/Qwen3-Coder-30B-A3B-Instruct (revision to pin) | Nebius, 1× H100 | bf16 (≈61 GB) or fp8 — choose; bf16 leaves limited KV-cache room | unconfirmed at bf16 with 40K context | 0.3 / 0.5 / 1.3 | $0 / $0 / $1 (placeholder rate) | analogy, assumption, assumption (workload not yet measured) |
| GLM-5.3 | UNRESOLVED | Nebius, 8× B300 | unknown | unconfirmed | 2.1 / 4.1 / 10.6 | 2.1 × R_NEB_B300 / 4.1 × R_NEB_B300 / 10.6 × R_NEB_B300 | assumption, assumption (workload not yet measured) |
| Kimi K3.1 Pro | UNRESOLVED | Nebius, 8× B300 | unknown | unconfirmed | 2.1 / 4.1 / 10.6 | 2.1 × R_NEB_B300 / 4.1 × R_NEB_B300 / 10.6 × R_NEB_B300 | assumption, assumption (workload not yet measured) |

**Total** (low / base / high):

- low: 0.41 USD + 1.8 × R_AIF_H100 + 4.2 × R_AIF_B300 + 4.2 × R_NEB_B300
- base: 0.81 USD + 3.6 × R_AIF_H100 + 8.2 × R_AIF_B300 + 8.2 × R_NEB_B300
- high: 2.07 USD + 9.2 × R_AIF_H100 + 21.1 × R_AIF_B300 + 21.2 × R_NEB_B300

Symbols: R_AIF_H100 / R_AIF_B300 = AI Farm internal $/GPU-hour; R_NEB_B300 = Nebius B300 $/GPU-hour.

- Ranges multiply speed and output-length multipliers at the same bound (low×low, high×high), so low/high are wide on purpose.
- AI Farm internal rates are not in this repo: costs stay as GPU-hours × symbol until supplied.
- B300 multi-GPU entries have weak hardware evidence: provisional ranges only.
- Unresolved checkpoints must be pinned before any of these numbers are used for a decision.
