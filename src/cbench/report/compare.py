"""Paired comparison of two model runs on the same frozen manifest (Qwen vs Devstral).

Built from the two standalone report.json files plus the pre-run Devstral forecast. Each
case is paired by pilot ID; only cases with a final grade in BOTH runs enter paired counts.
"""
from __future__ import annotations

from pathlib import Path

from .. import CATEGORIES
from ..forecast.devstral import latest_before
from ..telemetry import hosting
from ..util import atomic_write_json, atomic_write_text, load_json, now_iso

FINAL = {"pass", "fail_model", "timeout", "context_limit", "unsupported"}


def _usd(x):
    return "undefined" if x is None else f"${x:,.2f}"


def build(report_a: Path, report_b: Path, out_dir: Path, forecasts_dir: Path | None = None, session_dir: Path | None = None) -> dict:
    a, b = load_json(report_a), load_json(report_b)
    if a["manifest"]["sha256"] != b["manifest"]["sha256"]:
        raise RuntimeError("reports use different manifests: a paired comparison is not valid")
    ca = {c["pilot_id"]: c for c in a["quality"]["cases"]}
    cb = {c["pilot_id"]: c for c in b["quality"]["cases"]}
    pairs, changed = [], []
    counts = {"both_pass": 0, "a_only": 0, "b_only": 0, "both_fail": 0, "not_comparable": 0}
    by_cat = {cat: dict(counts) for cat in CATEGORIES}
    for pid in sorted(ca):
        x, y = ca[pid], cb.get(pid)
        sx, sy = x["status"], (y or {}).get("status", "not_run")
        if sx not in FINAL or sy not in FINAL:
            k = "not_comparable"
        elif sx == "pass" and sy == "pass":
            k = "both_pass"
        elif sx == "pass":
            k = "a_only"
        elif sy == "pass":
            k = "b_only"
        else:
            k = "both_fail"
        counts[k] += 1
        by_cat[x["category"]][k] += 1
        pairs.append({"pilot_id": pid, "category": x["category"], "a": sx, "b": sy, "pair": k})
        if sx != sy:
            changed.append({"pilot_id": pid, "category": x["category"], "a": sx, "b": sy})
    wa, wb = a.get("case_walls", {}), b.get("case_walls", {})
    for c in changed:
        c["wall_s_a"], c["wall_s_b"] = (wa.get(c["pilot_id"]) or {}).get("wall_s"), (wb.get(c["pilot_id"]) or {}).get("wall_s")
    cost = {}
    for tag, r in (("a", a), ("b", b)):
        m, al = r["cost"]["model"], r["cost"]["allocation"]
        cost[tag] = {"model": r["model"]["id"], "gross_usd": m["gross_usd"], "net_usd": m["net_usd"],
                     "assigned_gpu_hours": m["assigned_gpu_hours"], "passes": al["passes"],
                     "cost_per_success_usd": al["cost_per_success_usd"], "pass_rate": r["quality"]["pass_rate_assigned"],
                     "complete": r["complete"], "pending_manual": len(r["pending_manual"]), "mock": r.get("mock", False)}
    fc = None
    if forecasts_dir and Path(forecasts_dir).exists():
        launch = None
        if session_dir:
            tl = hosting.load(session_dir)
            launch = next((e["ts"] for e in tl if e["event"] == "model_launch" and e.get("model") == b["model"]["id"]), None)
        f = latest_before(Path(forecasts_dir), launch)
        if f:
            actual_h = b["cost"]["model"]["assigned_hours"]
            fc = {"forecast_path": f["path"], "forecast_created_at": f["created_at"], "devstral_launch_at": launch,
                  "made_before_launch": (launch is None) or (f["created_at"] < launch),
                  "hours_forecast": f["hours"], "hours_actual": actual_h, "cost_forecast_usd": f["cost_usd"],
                  "cost_actual_usd": b["cost"]["model"]["gross_usd"],
                  "within_range": f["hours"]["low"] <= actual_h <= f["hours"]["high"] if actual_h else None}
    out = {"generated_at": now_iso(), "a": a["model"]["id"], "b": b["model"]["id"], "run_a": a["run_id"], "run_b": b["run_id"],
           "mock": a.get("mock") or b.get("mock"), "manifest_sha256": a["manifest"]["sha256"], "paired": counts,
           "by_category": by_cat, "cases": pairs, "changed": changed, "cost": cost,
           "cost_difference_usd": (cost["b"]["gross_usd"] - cost["a"]["gross_usd"]), "forecast_vs_actual": fc,
           "notes": ["One scored attempt per case: case-level differences include sampling noise; 10 cases per category "
                     "cannot establish small differences.",
                     "Cases pending manual grading or with infrastructure failures are excluded from paired counts."]}
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(out_dir / "comparison.json", out)
    atomic_write_text(out_dir / "comparison.md", render(out))
    return out


def render(o: dict) -> str:
    L = [f"# Paired comparison: {o['a']} (A) vs {o['b']} (B)", ""]
    if o["mock"]:
        from ..mock import MOCK_BANNER

        L += [f"> **{MOCK_BANNER}**", ""]
    p = o["paired"]
    L += [f"Runs `{o['run_a']}` vs `{o['run_b']}`, same manifest `{o['manifest_sha256'][:12]}`.", "",
          f"- Both pass: **{p['both_pass']}**, only A: **{p['a_only']}**, only B: **{p['b_only']}**, both fail: {p['both_fail']}, "
          f"not comparable: {p['not_comparable']}", "",
          "| Category | Both pass | Only A | Only B | Both fail | Not comparable |", "|---|---|---|---|---|---|"]
    for cat, v in o["by_category"].items():
        L.append(f"| {CATEGORIES[cat]} | {v['both_pass']} | {v['a_only']} | {v['b_only']} | {v['both_fail']} | {v['not_comparable']} |")
    L += ["", "## Cases that changed", ""]
    L += [f"- {c['pilot_id']} ({CATEGORIES[c['category']]}): A {c['a']} → B {c['b']}" for c in o["changed"]] or ["- none"]
    ca, cb = o["cost"]["a"], o["cost"]["b"]
    L += ["", "## Cost", "", "| | A | B |", "|---|---|---|",
          f"| Gross cost | {_usd(ca['gross_usd'])} | {_usd(cb['gross_usd'])} |",
          f"| Net after credits | {_usd(ca['net_usd'])} | {_usd(cb['net_usd'])} |",
          f"| Assigned GPU-hours | {ca['assigned_gpu_hours']:.2f} | {cb['assigned_gpu_hours']:.2f} |",
          f"| Passes | {ca['passes']} | {cb['passes']} |",
          f"| Cost per success | {_usd(ca['cost_per_success_usd'])} | {_usd(cb['cost_per_success_usd'])} |",
          f"| Run complete | {ca['complete']} | {cb['complete']} |", "",
          f"Cost difference (B − A): {_usd(o['cost_difference_usd'])}", ""]
    fc = o["forecast_vs_actual"]
    L += ["## Forecast vs actual (B)", ""]
    if fc:
        L += [f"- Forecast saved {fc['forecast_created_at']} (launch {fc['devstral_launch_at']}; made before launch: {fc['made_before_launch']}).",
              f"- Hours forecast {fc['hours_forecast']['low']:.2f} / {fc['hours_forecast']['base']:.2f} / {fc['hours_forecast']['high']:.2f}, "
              f"actual {fc['hours_actual']:.2f} — within range: {fc['within_range']}.",
              f"- Cost forecast base {_usd(fc['cost_forecast_usd']['base'])}, actual {_usd(fc['cost_actual_usd'])}."]
    else:
        L.append("- No pre-launch forecast found.")
    L += [""] + [f"- {n}" for n in o["notes"]]
    return "\n".join(L) + "\n"
