"""Scrape the vLLM Prometheus endpoint (/metrics) for KV-cache usage, prefix-cache hits,
queue depth, and server-side TTFT/queue-time histograms. Metric names changed across vLLM
versions, so several aliases are accepted; missing ones are reported as unavailable."""
from __future__ import annotations

import csv
import re
import threading
from pathlib import Path

import httpx

from .. import UNAVAILABLE
from ..util import now_iso

ALIASES = {
    "kv_cache_usage": ["vllm:kv_cache_usage_perc", "vllm:gpu_cache_usage_perc"],
    "prefix_hits": ["vllm:prefix_cache_hits_total", "vllm:gpu_prefix_cache_hits_total", "vllm:prefix_cache_hits"],
    "prefix_queries": ["vllm:prefix_cache_queries_total", "vllm:gpu_prefix_cache_queries_total", "vllm:prefix_cache_queries"],
    "requests_waiting": ["vllm:num_requests_waiting"],
    "requests_running": ["vllm:num_requests_running"],
    "queue_time_sum": ["vllm:request_queue_time_seconds_sum"],
    "queue_time_count": ["vllm:request_queue_time_seconds_count"],
    "ttft_sum": ["vllm:time_to_first_token_seconds_sum"],
    "ttft_count": ["vllm:time_to_first_token_seconds_count"],
    "gen_tokens": ["vllm:generation_tokens_total"],
    "prompt_tokens": ["vllm:prompt_tokens_total"],
}
COLUMNS = list(ALIASES)


def metrics_url(base_url: str) -> str:
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return root + "/metrics"


def parse(text: str) -> dict:
    vals: dict[str, float] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+([-+eE0-9.naNinf]+)", line)
        if not m:
            continue
        name, val = m.group(1), m.group(3)
        try:
            vals[name] = vals.get(name, 0.0) + float(val)
        except ValueError:
            continue
    out = {}
    for key, names in ALIASES.items():
        out[key] = next((vals[n] for n in names if n in vals), None)
    return out


def scrape(base_url: str) -> dict | None:
    try:
        r = httpx.get(metrics_url(base_url), timeout=5.0)
        if r.status_code != 200:
            return None
        return parse(r.text)
    except httpx.HTTPError:
        return None


class MetricsSampler(threading.Thread):
    def __init__(self, base_url: str, out_csv: Path, interval_s: float = 5.0):
        super().__init__(daemon=True)
        self.base_url = base_url
        self.out_csv = Path(out_csv)
        self.interval = interval_s
        self._stop = threading.Event()
        self.status = {"vllm_metrics": "pending"}

    def run(self) -> None:
        first = scrape(self.base_url)
        if first is None:
            self.status = {"vllm_metrics": UNAVAILABLE, "reason": f"{metrics_url(self.base_url)} not reachable"}
            return
        new = not self.out_csv.exists()
        with open(self.out_csv, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["ts"] + COLUMNS)
            self.status = {"vllm_metrics": "sampling", "interval_s": self.interval,
                           "missing_metrics": [k for k, v in first.items() if v is None]}
            snap = first
            while True:
                w.writerow([now_iso()] + ["" if snap.get(c) is None else snap[c] for c in COLUMNS])
                f.flush()
                if self._stop.wait(self.interval):
                    break
                snap = scrape(self.base_url) or {}

    def stop(self) -> None:
        self._stop.set()


def delta(before: dict | None, after: dict | None) -> dict:
    """Per-case counter deltas (prefix cache hit rate, server TTFT/queue means)."""
    if not before or not after:
        return {"status": UNAVAILABLE, "reason": "vLLM /metrics not available"}
    out: dict = {"status": "measured"}

    def d(k):
        a, b = after.get(k), before.get(k)
        return None if a is None or b is None else a - b

    hits, queries = d("prefix_hits"), d("prefix_queries")
    out["prefix_cache_hits"] = hits if hits is not None else UNAVAILABLE
    out["prefix_cache_queries"] = queries if queries is not None else UNAVAILABLE
    out["prefix_cache_hit_rate"] = round(hits / queries, 4) if hits is not None and queries else UNAVAILABLE
    qs, qc = d("queue_time_sum"), d("queue_time_count")
    out["server_queue_time_mean_s"] = round(qs / qc, 4) if qs is not None and qc else UNAVAILABLE
    ts, tc = d("ttft_sum"), d("ttft_count")
    out["server_ttft_mean_s"] = round(ts / tc, 4) if ts is not None and tc else UNAVAILABLE
    out["kv_cache_usage_end"] = after.get("kv_cache_usage") if after.get("kv_cache_usage") is not None else UNAVAILABLE
    return out
