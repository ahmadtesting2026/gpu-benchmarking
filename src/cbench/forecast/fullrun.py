"""Full-run cost model: what the whole main benchmark (default 432 cases: 150/154/98/30) costs per model run.

GPU-hours for one model run on an already set-up VM
    = scoring hours  (cases x measured per-case wall time, by category)  x (1 + idle fraction)
    + bring-up hours (model load; weights download only the first time)
A fresh VM adds a ONE-TIME setup (boot, bootstrap, grader images + verification) shared by every run in that session.
Cost = GPU-hours x hourly rate + disk. GPU inference, KV cache and model calls are inside the GPU rate.

Every row is built from a run's measured per-case times when that run exists; otherwise from the planning multipliers in
configs/forecast/models10.yaml (flagged 'assumption'). New runs found in results/ are picked up automatically.
"""
from __future__ import annotations

from pathlib import Path

from .. import CATEGORIES
from ..util import REPO_ROOT, load_json, load_yaml, now_iso
from .estimator import LEVELS, MAIN_CFG, MODELS_CFG, _cat_seconds, workload_profile

RATES = [("Nebius preemptible (console price list)", None), ("Nebius on-demand (console price list)", 4.50)]
# assumption: idle fraction (waiting, restarts between steps) and clean grader-image build/verification time
IDLE = {"low": 0.03, "base": 0.08, "high": 0.15}
VERIFY_H = {"low": 0.3, "base": 0.5, "high": 1.3}   # run 1 took 1.27 h including three mistakes; clean is estimated
PLANNED = [  # (label, run_id, model name in models10.yaml, speed/output source, note)
    ("Qwen3.5-9B, standard limits (16,384 context, 8,192 output)", "pilot-qwen3.5-9b", "Qwen3.5-9B", 1.0, 1.0,
     "measured in run 1"),
    ("Qwen3.5-9B, relaxed limits (32,768 / 16,384)", "pilot-qwen3.5-9b-relaxed", "Qwen3.5-9B", None, None,
     "session A: the 7 answers cut at 8,192 tokens and the context-limited agents will run longer"),
    ("Devstral Small 2, standard limits", "pilot-devstral-small-2", "Devstral Small 2", None, None, "session B"),
]


def _sec(prof, main, speed, out):
    return {lv: {cat: _cat_seconds(prof, cat, lv, main, speed, out) for cat in main["cases_by_category"]} for lv in LEVELS}


def _scale_cases(counts: dict, total: int | None) -> dict:
    s = sum(counts.values())
    if not total or total == s:
        return dict(counts)
    out = {k: round(v * total / s) for k, v in counts.items()}
    out[max(counts, key=counts.get)] += total - sum(out.values())   # extra cases go to the biggest category
    return out


def build(reports_dir: Path, pricing_path: Path, cases_total: int | None = None, relaxed_factor: tuple = (1.15, 1.6, 2.5)) -> dict:
    main, models, pricing = load_yaml(MAIN_CFG), load_yaml(MODELS_CFG), load_yaml(pricing_path)
    counts = _scale_cases(main["cases_by_category"], cases_total)
    n_total = sum(counts.values())
    spot = float(pricing["gpu"]["hourly_usd"])
    disk_h = pricing["boot_disk"]["size_gib"] * pricing["boot_disk"]["usd_per_gib_month"] / pricing["hours_per_month"]
    rates = [(name, spot if r is None else r) for name, r in RATES]
    reports = {}
    for p in Path(reports_dir).glob("*/report.json"):
        r = load_json(p)
        if not r.get("mock") and r.get("case_walls"):
            reports[r["run_id"]] = r
    base_rep = reports.get("pilot-qwen3.5-9b")
    rows = []
    for label, run_id, mname, speed, outm, note in PLANNED:
        rep = reports.get(run_id)
        src = "measured" if rep else "assumption"
        if rep:
            prof = workload_profile(rep)
            sec = _sec(prof, main, 1.0, 1.0)
            cold_s = (rep.get("extra") or {}).get("first_launch_to_ready_s")
            if not isinstance(cold_s, (int, float)):   # e.g. "unavailable" when the first launch was not this run's
                cold_s = (rep.get("extra") or {}).get("cold_start_s") or sum(x["seconds"] for x in (rep.get("startup_stages") or []) if isinstance(x.get("seconds"), (int, float))) or None
            pass_rate = rep["quality"]["pass_rate_assigned"] if not rep["quality"]["overall"].get("pending_manual") else None
            wh = None
        else:
            if not base_rep:
                continue
            prof = workload_profile(base_rep)
            m = next(x for x in models["models"] if x["name"] == mname)
            sp, om = m["speed_vs_pilot"], m["output_vs_pilot"]
            if run_id.endswith("relaxed"):   # longer thinking and longer agent histories: scale the measured per-case time
                sec = {lv: {c: v * f for c, v in _sec(prof, main, 1.0, 1.0)[lv].items()} for lv, f in zip(LEVELS, relaxed_factor)}
            else:
                sec = {lv: {cat: _cat_seconds(prof, cat, lv, main, sp[lv], om[lv]) for cat in counts} for lv in LEVELS}
            cold_s = {"Devstral Small 2": 150}.get(mname, 76)    # Devstral: larger FP8 model, assumption
            pass_rate, wh = None, None
        dl_h = {"Devstral Small 2": 25.8e9 / 200e6 / 3600}.get(mname, 19.3e9 / 200e6 / 3600)   # first-time weights download at ~200 MB/s (measured for Qwen)
        r = {"label": label, "run_id": run_id, "source": src, "note": note, "pass_rate": pass_rate, "by_level": {}}
        for lv in LEVELS:
            scoring_h = sum(counts[c] * (sec[lv][c] or 0) for c in counts) / 3600
            bring_h = (cold_s or 76) / 3600
            gpu_h = scoring_h * (1 + IDLE[lv]) + bring_h
            r["by_level"][lv] = {"scoring_h": scoring_h, "bring_up_h": bring_h, "first_time_download_h": dl_h, "gpu_hours": gpu_h,
                                 "disk_usd": gpu_h * disk_h,
                                 "cost_usd": {name: gpu_h * rate + gpu_h * disk_h for name, rate in rates},
                                 "per_case_usd": {name: (gpu_h * rate + gpu_h * disk_h) / n_total for name, rate in rates}}
        if pass_rate:
            r["cost_per_pass_usd"] = {name: r["by_level"]["base"]["cost_usd"][name] / (n_total * pass_rate) for name, _ in rates}
        rows.append(r)
    one_time = {"vm_boot_h": 1.38 / 60, "bootstrap_h": 12.7 / 60, "verification_h": VERIFY_H,
                "note": "fresh VM only: boot 1.4 min and bootstrap 12.7 min are measured; grader-image build and verification took 1.27 h "
                        "in run 1 (including three mistakes); a clean run is estimated at 0.3 / 0.5 / 1.3 h. Shared by every run in the session; "
                        "zero if the VM and disk already exist."}
    one_time["total_h"] = {lv: one_time["vm_boot_h"] + one_time["bootstrap_h"] + VERIFY_H[lv] for lv in LEVELS}
    one_time["cost_usd"] = {name: {lv: one_time["total_h"][lv] * (rate + disk_h) for lv in LEVELS} for name, rate in rates}
    per_case_h = rows[0]["by_level"]["base"]["scoring_h"] / n_total if rows else 0
    return {"generated_at": now_iso(), "cases_total": n_total, "cases_by_category": counts, "rates": rates, "idle_fraction": IDLE,
            "disk_usd_per_hour": disk_h, "rows": rows, "one_time_fresh_vm": one_time,
            "marginal_per_extra_case_usd_base": {name: per_case_h * (rate + disk_h) * (1 + IDLE["base"]) for name, rate in rates},
            "notes": [f"Case counts: {counts} (sum {n_total}). The planned benchmark sums to 432; two more cases would add about the marginal cost shown.",
                      "Scoring time comes from run-1 per-case wall times by category (low = median, base = mean, high = between the mean and p95). "
                      "Agentic uses the pilot mix scaled by the translation share in configs/forecast/main432.yaml.",
                      "Run 1 used the standard limits: 7 answers were cut at 8,192 tokens and several agents ended at the context limit, so it likely "
                      "UNDERSTATES a full run with relaxed limits. Session A replaces the relaxed-limits row with a measured one.",
                      f"(Superseded: the relaxed-limits row is now measured; the pre-run assumption was) per-case time x {relaxed_factor[0]} / {relaxed_factor[1]} / {relaxed_factor[2]} (low/base/high). "
                      "Devstral (session B) is now measured; the pre-run assumption was: speed x1.3-2.0 slower than Qwen per token but about 0.4-0.8x the output tokens (instruct model, no thinking trace).",
                      "Pass rate in cost-per-pass is the pilot's 10-case-per-category rate: noisy; use it for orientation, not ranking.",
                      "All hardware is NVIDIA H100 80 GB or B300 288 GB on Nebius; B300 rows are in reports/forecast_plan/forecast_plan.md."]}


def render(m: dict) -> str:
    L = [f"# Full-run cost model ({m['cases_total']} cases)", "", f"Generated {m['generated_at']}. Cases by category: {m['cases_by_category']}.", ""]
    names = [n for n, _ in m["rates"]]
    L += ["## Cost of one full model run (VM and disk already set up)", "",
          "| Run | Source | GPU-hours (low / base / high) | " + " | ".join(f"{n}: cost low / base / high" for n in names) + " | Per case (base) | Per passed case (base) |",
          "|---|---|---|" + "---|" * len(names) + "---|---|"]
    for r in m["rows"]:
        b = r["by_level"]
        g = " / ".join(f"{b[l]['gpu_hours']:.2f}" for l in LEVELS)
        c = " | ".join(" / ".join(f"${b[l]['cost_usd'][n]:.2f}" for l in LEVELS) for n in names)
        pc = f"${b['base']['per_case_usd'][names[0]]:.4f} / ${b['base']['per_case_usd'][names[1]]:.4f}"
        pp = (f"${r['cost_per_pass_usd'][names[0]]:.2f} / ${r['cost_per_pass_usd'][names[1]]:.2f}" if r.get("cost_per_pass_usd") else "after the run")
        L.append(f"| {r['label']} | {r['source']} | {g} | {c} | {pc} | {pp} |")
    o = m["one_time_fresh_vm"]
    L += ["", "## One-time cost of a fresh VM (shared by all runs in that session)", "",
          "| | GPU-hours (low / base / high) | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names),
          f"| Boot + bootstrap + grader images and verification | {' / '.join(f'{o['total_h'][l]:.2f}' for l in LEVELS)} | " +
          " | ".join(" / ".join(f"${o['cost_usd'][n][l]:.2f}" for l in LEVELS) for n in names) + " |", "", o["note"], "",
          "## Marginal cost", "", f"One extra case (base, at the Qwen standard-limits mix): " +
          ", ".join(f"{n} ${m['marginal_per_extra_case_usd_base'][n]:.4f}" for n in names) + ".", "",
          f"Disk: ${m['disk_usd_per_hour']:.3f}/hour while it exists (included above for the run duration; it keeps billing between runs until deleted).", "",
          "## Notes", ""] + [f"- {n}" for n in m["notes"]]
    return "\n".join(L) + "\n"
