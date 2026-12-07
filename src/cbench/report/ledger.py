"""Everything we did, as data: VM sessions, what ran in each, excluded time, Nebius page readings, plumbing checks.

Used by the dashboard ("Sessions and billing" tab) and by `cbench results-doc` (docs/RESULTS.md). All numbers come from the
hosting timeline, the run reports and billing/observations.yaml; nothing is typed in by hand.
"""
from __future__ import annotations

from pathlib import Path

from ..telemetry import hosting
from ..util import REPO_ROOT, load_json, load_yaml


def sessions(session_dir: Path, pricing: dict) -> list[dict]:
    tl = hosting.load(session_dir)
    rate = float(pricing["gpu"]["hourly_usd"]) * int(pricing["gpu"].get("count", 1))
    disk_h = pricing["boot_disk"]["size_gib"] * pricing["boot_disk"]["usd_per_gib_month"] / pricing["hours_per_month"]
    wins, open_ = [], None
    for e in tl:
        if e["event"] == "scoring_start":
            if open_ is None or open_[1] != e.get("run_id"):
                open_ = (e["ts"], e.get("run_id"), e.get("model"))
        elif e["event"] == "scoring_end" and open_:
            wins.append((open_[0], e["ts"], open_[1], open_[2]))
            open_ = None
    ex = hosting.excluded(tl)
    out = []
    for i, (a, b) in enumerate(hosting.allocation_intervals(tl), 1):
        h = hosting.hours_between(a, b) or 0.0
        inside = [w for w in wins if a <= w[0] and w[1] <= b]
        exs = [x for x in ex if a <= x["ts"] <= b]
        out.append({"n": i, "start": a, "end": b, "hours": h, "gpu_usd": h * rate, "disk_usd_while_running": h * disk_h,
                    "runs": [{"run_id": w[2], "model": w[3], "scoring_h": hosting.hours_between(w[0], w[1])} for w in inside],
                    "excluded": [{"start": x.get("start"), "phase": x["phase"], "hours": x["hours"], "reason": x["reason"], "basis": x.get("basis")} for x in exs],
                    "excluded_h": sum(x["hours"] for x in exs)})
    return out


def billing_observations() -> list[dict]:
    p = REPO_ROOT / "billing" / "observations.yaml"
    return (load_yaml(p) or {}).get("observations", []) if p.exists() else []


def gold_checks() -> list[dict]:
    out = []
    for p in sorted((REPO_ROOT / "reports").glob("chain_gold_*/chain_gold.json")):
        out.append(load_json(p))
    return out


def chain_steps(run_dir: Path) -> dict:
    res = {}
    for d in sorted((run_dir / "chains").glob("*")) if (run_dir / "chains").exists() else []:
        res[d.name] = [load_json(f) for f in sorted(d.glob("[0-9]*.json"))]
    return res
