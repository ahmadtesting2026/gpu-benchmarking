# Coding-model benchmark pilot — summary

Generated 2026-12-06T21:04:55.147+00:00.

> **MOCK DATA — produced by the mock endpoint on synthetic fixtures. NOT measured model performance.**
> This summary shows the report format only; none of its numbers are benchmark results.

## Status

- Readiness report missing (run `cbench readiness`).

## Qwen3.5-9B

- Run complete: **18/40 passed**; 10 model failures, 0 timeouts/limits, 1 unsupported, 1 infrastructure failures, 10 awaiting human grading.
- By category: Understanding & Communication 0/10; Code Generation 6/10; Quality & Maintenance 5/10; Agentic Programming 7/10
- Cost: $0.01 gross, $0.00 after credits, 0.01 GPU-hours; cost per success $0.00.
- Median request latency 0.0055 s.
- Projected 432-case run for this model: 0.5 h (range 0.3–1.3), $0.43 at the configured rate.

## Devstral Small 2

- Not run yet.

## Comparison

- Both pass 18, only Qwen 0, only Devstral 0, both fail 11, not comparable 11. Cost difference (Devstral − Qwen) $0.00.
- With one attempt and 10 cases per category, small differences are not meaningful.

## Pre-pilot 10-model × 432-case forecast (superseded by the 9-model forecast below)

- Workload source: MOCK (not measured).
- low: 0.41 USD + 1.8 × R_AIF_H100 + 4.2 × R_AIF_B300 + 4.2 × R_NEB_B300
- base: 0.81 USD + 3.6 × R_AIF_H100 + 8.2 × R_AIF_B300 + 8.2 × R_NEB_B300
- high: 2.07 USD + 9.2 × R_AIF_H100 + 21.1 × R_AIF_B300 + 21.2 × R_NEB_B300
- Checkpoints still unresolved: Granite 4.2 8B, Mellum 2.1 Thinking, Mistral Large 4, Amazon Ergo, GLM-5.3, Kimi K3.1 Pro.

## 9-model × 434-case forecast (final plan)

- 3,888 main attempts (9 × 432) plus 2 long chains per finalist; measured rows: Qwen3.5-9B and Devstral Small 2.
- Nebius H100 cash (Qwen3.5-9B, Qwen3-Coder), low / base / high: $2.94 / $3.89 / $8.62.
- Nebius B300 (GLM-5.3, Kimi K3.1 Pro), main runs: $43 / $121 / $489 at spot (from $0.99/GPU-hour, a floor) or $1,159 base on-demand ($9.50); beyond the credits.
- AI Farm rows stay GPU-hours × an internal-rate symbol (rate not in this repo); see reports/forecast9/forecast9.md.

## Caveats

- Pilot-scale evidence (40 cases, one attempt each); not a leaderboard.
- Written-answer cases (U01-U08) and the PR-review case were graded against fixed rubrics/annotations by Claude (AI-graded, notes saved), not by a human; a spot-check is advised.
- Costs use the configured rates until the Nebius bill is imported (`--billing`).
