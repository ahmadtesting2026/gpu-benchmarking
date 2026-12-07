# Metrics

- **Per call (client side):** TTFT (first streamed token, including reasoning tokens), request latency, finish reason, usage tokens. Usage is `unavailable` if the server omits it. Generation tokens/s = completion tokens ÷ (latency − TTFT).
- **Per case:** wall time over all attempts. It splits into model-response time (sum of call latencies), tool time, build/test time inside agent loops, grading time, and unattributed runner time. Also recorded: turns, tool calls and errors, invalid tool calls, edits, builds, length truncations, infra retries.
- **Server:** vLLM `/metrics` deltas per case: prefix-cache hits/queries, queue time, server TTFT, KV-cache usage. Missing metrics are recorded as `unavailable` with a reason, never as 0.
- **GPU:** `nvidia-smi` every 2 s (utilisation, memory, power). `unavailable` on hosts without it.
- **Hosting timeline:** `results/session/hosting.jsonl` holds allocation, downloads, verification, model launch/ready, smoke, scoring, idle, stop and disk events. Allocated time comes from this timeline, independently of the case times. Overlapping activity is never summed.
- **Reported:** median and p95 of latency/TTFT, per-category wall time, slowest and most expensive cases with a one-line explanation from the logs, and time unattributed against allocated hours.
