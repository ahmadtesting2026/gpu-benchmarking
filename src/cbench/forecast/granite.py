"""Timestamped Granite 4.2 8B pre-run forecast, saved BEFORE any Granite launch (public cases, AG-31, AG-32).

Public cases: the measured Qwen3.5-9B workload scaled by Granite's measured decode speed (configs/forecast/plan10.yaml).
Chains: no chain has ever been run, so these are scenarios on the task's own time caps (task.toml), not measurements:
  low = the model gives up after about 15 min per step, base = about 45 min (React) or 60 min (Rust) per step,
  high = every step uses its whole agent cap. Verifier time per step: 10 min typical, the task's cap in the high case.
"""
from __future__ import annotations

from pathlib import Path

from ..chain.task import CHAINS, load_task
from ..util import REPO_ROOT, atomic_write_json, atomic_write_text, load_json, load_yaml, now_iso
from . import plan10
from .estimator import LEVELS

OUT = REPO_ROOT / "reports" / "forecasts"
STEP_AGENT_H = {"AG-31": {"low": 0.25, "base": 0.75}, "AG-32": {"low": 0.25, "base": 1.0}}
VERIFIER_TYPICAL_H = 10 / 60
PUBLIC_CASES, MAIN_CASES = 366, 432


def build(pricing_path: Path, session_dir: Path, repo_dir: Path | None = None, out_dir: Path = OUT) -> dict:
    pricing = load_yaml(pricing_path)
    rate = float(pricing["gpu"]["hourly_usd"])
    disk_h = pricing["boot_disk"]["size_gib"] * pricing["boot_disk"]["usd_per_gib_month"] / pricing["hours_per_month"]
    per_h = rate + disk_h
    m10 = plan10.build(REPO_ROOT / "reports", pricing_path, session_dir)
    g = next(r for r in m10["models"] if r["name"] == "IBM Granite 4.2 8B")
    public_h = {lv: g["hours"]["main_public"][lv] * g["gpu_count"] for lv in LEVELS}
    repo = Path(repo_dir or REPO_ROOT / "data" / "repos" / "klavis-multistep-swe")
    chains = {}
    for pid, (name, n) in CHAINS.items():
        t = load_task(repo / "tasks" / name)
        cap_a, cap_v = sum(s.agent_timeout_s for s in t.steps) / 3600, sum(s.verifier_timeout_s for s in t.steps) / 3600
        h = {"low": n * (STEP_AGENT_H[pid]["low"] + VERIFIER_TYPICAL_H), "base": n * (STEP_AGENT_H[pid]["base"] + VERIFIER_TYPICAL_H),
             "high": cap_a + cap_v}
        chains[pid] = {"task": name, "steps": n, "agent_cap_h": cap_a, "verifier_cap_h": cap_v, "hours": h,
                       "cost_usd": {lv: h[lv] * per_h for lv in LEVELS},
                       "per_step": [(s.name, s.agent_timeout_s, s.verifier_timeout_s) for s in t.steps]}
    credits_left = m10["credits"]["remaining_estimate_usd"]
    body = {"kind": "granite_pre_run_forecast", "created_at": now_iso(), "model": g["checkpoint"], "rate_usd_per_gpu_hour": rate,
            "all_in_usd_per_hour": per_h, "public_cases": {"cases": PUBLIC_CASES, "hours": public_h, "cost_usd": {lv: public_h[lv] * per_h for lv in LEVELS}},
            "chains": chains, "credits_remaining_estimate_usd": credits_left,
            "setup": {"note": "weights download about 17.6 GB (about 90-150 s) plus a 1-3 min vLLM launch, each session; first launch also pulls grader/verifier images (not costed here)"},
            "assumptions": ["Granite is a thinking model (card): output length like Qwen, so the public-case estimate uses Qwen's workload x Granite's multipliers.",
                            "Chain hours are scenarios, not measurements: nothing like this has been run by us. The high case equals the task's published caps.",
                            "Disk is included at the 400 GiB rate. Verifier images build on the VM (about 2 GB base each); first builds take extra minutes."]}
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = now_iso().replace("-", "").replace(":", "")[:15].replace("T", "T")
    jp, mp = out_dir / f"granite_forecast_{ts}.json", out_dir / f"granite_forecast_{ts}.md"
    atomic_write_json(jp, body)
    L = [f"# Granite 4.2 8B pre-run forecast ({body['created_at']})", "", f"Model: {g['checkpoint']}. Rate ${rate:.2f}/GPU-hour (+ disk) = ${per_h:.3f}/h all-in on Nebius spot. Credits left (estimate): ${credits_left:.2f}.", "",
         "| Piece | Hours low / base / high | Cost low / base / high |", "|---|---|---|",
         f"| {PUBLIC_CASES} public cases (standard limits) | {' / '.join(f'{public_h[lv]:.1f}' for lv in LEVELS)} | {' / '.join(f'${public_h[lv] * per_h:.2f}' for lv in LEVELS)} |"]
    for pid, c in chains.items():
        L.append(f"| {pid} {c['task']} ({c['steps']} steps) | {' / '.join(f'{c['hours'][lv]:.1f}' for lv in LEVELS)} | {' / '.join(f'${c['cost_usd'][lv]:.2f}' for lv in LEVELS)} |")
    L += ["", "Chain caps from each task.toml: " + "; ".join(f"{pid}: agent {c['agent_cap_h']:.0f} h + verifier {c['verifier_cap_h']:.1f} h" for pid, c in chains.items()), ""]
    L += [f"- {a}" for a in body["assumptions"]] + ["- " + body["setup"]["note"]]
    atomic_write_text(mp, "\n".join(L) + "\n")
    return {"md": str(mp), "json": str(jp), **body}
