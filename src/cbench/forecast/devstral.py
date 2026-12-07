"""Timestamped Devstral Small 2 forecast, saved BEFORE Devstral is launched.

Inputs: the measured Qwen3.5-9B report (report.json), the Devstral entry of
configs/forecast/models10.yaml (speed/output multipliers), the pricing file and the session's
hosting timeline (spend so far). Refuses to run once a Devstral model_launch is in the timeline,
and never overwrites an earlier forecast (files are created exclusively with a timestamp).
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import CATEGORIES
from ..cost import placeholders, spend_to_date
from ..telemetry import hosting
from ..util import REPO_ROOT, load_json, load_yaml, now_iso
from .estimator import LEVELS, MODELS_CFG, _cat_seconds, workload_profile

DEVSTRAL_NAME = "Devstral Small 2"
DEFAULT_OUT = REPO_ROOT / "reports" / "forecasts"
# One-off costs for a second model in the same VM session (assumptions; see RUNBOOK step V9).
SWITCH_H = {"low": 0.15, "base": 0.25, "high": 0.5}   # stop Qwen, download ~25.8 GB FP8 weights, load, smoke tests
IDLE_FRACTION = {"low": 0.02, "base": 0.05, "high": 0.10}


def forecast(qwen_report_path: Path, pricing_path: Path, session_dir: Path, devstral_model_id: str,
             out_dir: Path = DEFAULT_OUT, models_cfg: Path = MODELS_CFG) -> dict:
    tl = hosting.load(session_dir)
    if any(e.get("model") == devstral_model_id for e in tl if e["event"] == "model_launch"):
        raise RuntimeError("Devstral has already been launched in this session: a forecast made now would not be a pre-run forecast")
    rep = load_json(qwen_report_path)
    pricing = load_yaml(pricing_path)
    mc = load_yaml(models_cfg)
    dev = next(m for m in mc["models"] if m["name"] == DEVSTRAL_NAME)
    prof = workload_profile(rep)
    sp, out = dev["speed_vs_pilot"], dev["output_vs_pilot"]
    rate = float(pricing["gpu"]["hourly_usd"])
    disk_h = pricing["boot_disk"]["size_gib"] * pricing["boot_disk"]["usd_per_gib_month"] / pricing["hours_per_month"]
    fake_main = {"agentic_translation_share": {lv: 0.2 for lv in LEVELS}}  # pilot mix: 8 BFCL + 2 translation
    cats = {}
    for cat in CATEGORIES:
        n = sum(1 for c in rep["quality"]["cases"] if c["category"] == cat)
        cats[cat] = {"cases": n, "hours": {lv: n * (_cat_seconds(prof, cat, lv, fake_main, sp[lv], out[lv]) or 0) / 3600 for lv in LEVELS}}
    hours = {lv: sum(v["hours"][lv] for v in cats.values()) * (1 + IDLE_FRACTION[lv]) + SWITCH_H[lv] for lv in LEVELS}
    cost = {lv: hours[lv] * (rate * int(pricing["gpu"].get("count", 1)) + disk_h) for lv in LEVELS}
    spent = spend_to_date(pricing, tl)
    target, reserve = float(pricing["budget"]["pilot_target_usd"]), float(pricing["budget"]["reserve_usd"])
    credits = float(pricing["credits"]["promo_balance_usd"])
    spent_usd = spent["gross_usd"] or 0.0
    remaining_target = target - spent_usd
    go = cost["high"] <= remaining_target
    caution = (not go) and cost["base"] <= remaining_target
    q = rep["usage"]
    body = {
        "kind": "devstral_pre_run_forecast", "created_at": now_iso(), "model": dev["checkpoint"], "devstral_model_id": devstral_model_id,
        "based_on": {"qwen_report": str(qwen_report_path), "qwen_run_id": rep.get("run_id"), "workload_source": prof["source"],
                     "mock": rep.get("mock", False)},
        "assumptions": {
            "speed_vs_qwen": sp, "output_vs_qwen": out,
            "tool_behaviour": ("Same tools, limits and prompts as Qwen. Devstral is an instruct (non-thinking) model, so fewer "
                               "output tokens per call are expected; agentic cases may use a similar number of turns "
                               f"(Qwen used {q.get('agent_turns')} agent turns, {q.get('tool_calls')} tool calls)."),
            "tool_test_grading_time": "unchanged from the Qwen measurement (property of the workload, not the model)",
            "switch_overhead_h": SWITCH_H, "idle_fraction": IDLE_FRACTION,
            "rate_usd_per_gpu_hour": rate, "rate_status": pricing["gpu"].get("status"),
        },
        "by_category": cats, "hours": hours, "cost_usd": cost,
        "budget": {"spent_gross_usd_so_far": spent_usd, "pilot_target_usd": target, "reserve_usd": reserve,
                   "credits_usd": credits, "remaining_within_target_usd": remaining_target,
                   "decision": "go" if go else ("go with caution (high case exceeds target; watch spend)" if caution else "no-go: forecast exceeds target"),
                   "pricing_placeholders": placeholders(pricing)},
        "quality_forecast": "none (quality is not forecast; the paired comparison reports measured outcomes only)",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = body["created_at"].replace(":", "").replace("-", "").split(".")[0]
    jp, mp = out_dir / f"devstral_forecast_{stamp}.json", out_dir / f"devstral_forecast_{stamp}.md"
    with open(jp, "x") as f:  # exclusive create: never overwrite
        json.dump(body, f, indent=2)
    with open(mp, "x") as f:
        f.write(render(body))
    body["paths"] = {"json": str(jp), "md": str(mp)}
    return body


def latest_before(out_dir: Path, before_iso: str | None) -> dict | None:
    """Most recent forecast created before `before_iso` (the Devstral launch)."""
    cands = []
    for p in sorted(Path(out_dir).glob("devstral_forecast_*.json")):
        d = load_json(p)
        if before_iso is None or d["created_at"] < before_iso:
            cands.append((d["created_at"], d, p))
    if not cands:
        return None
    _, d, p = max(cands, key=lambda x: x[0])
    d["path"] = str(p)
    return d


def render(b: dict) -> str:
    f = lambda x: f"{x:.2f}"
    L = [f"# Devstral Small 2 — pre-run forecast", "", f"Created **{b['created_at']}** (before launch). Model `{b['model']}`.", ""]
    if b["based_on"]["mock"]:
        L += ["> Based on a MOCK Qwen report — NOT a usable forecast.", ""]
    L += [f"Based on Qwen run `{b['based_on']['qwen_run_id']}` ({b['based_on']['workload_source']}).", "",
          "| Category | Cases | Hours low / base / high |", "|---|---|---|"]
    for cat, v in b["by_category"].items():
        L.append(f"| {CATEGORIES[cat]} | {v['cases']} | {f(v['hours']['low'])} / {f(v['hours']['base'])} / {f(v['hours']['high'])} |")
    h, c, bu, a = b["hours"], b["cost_usd"], b["budget"], b["assumptions"]
    L += ["", f"**Total hours** (incl. switch overhead and idle): {f(h['low'])} / {f(h['base'])} / {f(h['high'])}",
          f"**Cost**: ${f(c['low'])} / ${f(c['base'])} / ${f(c['high'])} at ${a['rate_usd_per_gpu_hour']}/GPU-hour ({a['rate_status']})", "",
          "## Assumptions", "", f"- Speed multiplier vs Qwen (model-response time): {a['speed_vs_qwen']}",
          f"- Output-length multiplier vs Qwen: {a['output_vs_qwen']}", f"- Tool behaviour: {a['tool_behaviour']}",
          f"- Tool/test/grading time: {a['tool_test_grading_time']}", f"- Switch overhead (h): {a['switch_overhead_h']}", "",
          "## Budget", "", f"- Spent so far (gross): ${f(bu['spent_gross_usd_so_far'])}; pilot target ${f(bu['pilot_target_usd'])}; "
          f"remaining within target ${f(bu['remaining_within_target_usd'])}; reserve ${f(bu['reserve_usd'])}.",
          f"- **Decision: {bu['decision']}**"]
    if bu["pricing_placeholders"]:
        L.append(f"- Pricing placeholders still set: {', '.join(bu['pricing_placeholders'])} — enter the live quote first.")
    L += ["", f"Quality: {b['quality_forecast']}.", ""]
    return "\n".join(L)
