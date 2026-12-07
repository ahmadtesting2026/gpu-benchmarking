"""Forecasts: (1) one measured model scaled to the 432-case main benchmark, (2) the 10-model
x 432-case plan with low/base/high ranges and evidence levels.

Method (docs/cost_model.md#forecast):
  per-case seconds by category  = measured pilot wall time per case (all attempts, incl. retries)
                                  split into model-response time and everything else
                                  (tools, builds/tests, grading, runner overhead)
  model on other hardware/model = model_s x speed_vs_pilot x output_vs_pilot + other_s
  category hours                = cases x per-case seconds / 3600 / concurrency
  model hours                   = sum(categories) x (1 + idle_fraction) + startup_h
  GPU-hours                     = model hours x GPU count
  cost                          = GPU-hours x rate (+ disk for the model hours), or a formula
                                  string when the rate is an internal AI Farm rate not in this repo
Low/base/high bounds: the pilot has only 10 cases per category, so the measured per-category
mean is bracketed by min(mean, median) and max(1.3 x mean, (mean + p95) / 2).
"""
from __future__ import annotations

from pathlib import Path

from .. import CATEGORIES
from ..util import REPO_ROOT, load_yaml, median, now_iso, percentile

MAIN_CFG = REPO_ROOT / "configs" / "forecast" / "main432.yaml"
MODELS_CFG = REPO_ROOT / "configs" / "forecast" / "models10.yaml"
PRIOR_CFG = REPO_ROOT / "configs" / "forecast" / "workload_prior.yaml"
TRANSLATION_SUBTASKS = {"repo_translation"}
LEVELS = ("low", "base", "high")


def _bounds(vals: list[float]) -> dict:
    if not vals:
        return {k: None for k in LEVELS}
    m = sum(vals) / len(vals)
    return {"low": min(m, median(vals)), "base": m, "high": max(1.3 * m, (m + percentile(vals, 95)) / 2)}


def workload_profile(report: dict | None) -> dict:
    """Per-case seconds {bucket: {model_s, other_s, n, wall_bounds}} where bucket is a category,
    with agentic split into agentic_bfcl / agentic_translation. From a measured report if given,
    else the pre-pilot prior (status: assumption)."""
    if report and report.get("case_walls"):
        buckets: dict[str, list[dict]] = {}
        for pid, c in report["case_walls"].items():
            if c.get("status") == "unsupported" and not c.get("wall_s"):
                continue
            b = c["category"]
            if b == "agentic":
                b = "agentic_translation" if c.get("subtask") in TRANSLATION_SUBTASKS else "agentic_bfcl"
            buckets.setdefault(b, []).append(c)
        prof = {}
        for b, cs in buckets.items():
            walls = [c["wall_s"] for c in cs]
            ms = sum(c["model_s"] for c in cs) / len(cs)
            mean_w = sum(walls) / len(walls)
            prof[b] = {"model_s": ms, "other_s": max(mean_w - ms, 0.0), "n": len(cs), "wall_bounds_s": _bounds(walls)}
        return {"source": "measured" if not report.get("mock") else "MOCK (not measured)", "run_id": report.get("run_id"),
                "model": (report.get("model") or {}).get("id"), "buckets": prof}
    prior = load_yaml(PRIOR_CFG)
    prof = {}
    for b, v in prior["per_case_seconds"].items():
        w = v["model"] + v["tools"] + v["grading"]
        prof[b] = {"model_s": v["model"], "other_s": v["tools"] + v["grading"], "n": 0,
                   "wall_bounds_s": {"low": 0.6 * w, "base": w, "high": 2.0 * w}}
    return {"source": "prior (assumption, not measured)", "run_id": None, "model": "Qwen3.5-9B (planned)", "buckets": prof}


def _cat_seconds(prof: dict, cat: str, level: str, main: dict, speed: float = 1.0, output: float = 1.0) -> float | None:
    """Per-case seconds for a main-benchmark category at a bound level."""
    b = prof["buckets"]

    def one(key):
        v = b.get(key)
        if not v:
            return None
        base_w = v["model_s"] + v["other_s"]
        scale = (v["wall_bounds_s"][level] / base_w) if base_w and v["wall_bounds_s"][level] is not None else 1.0
        return (v["model_s"] * speed * output + v["other_s"]) * scale

    if cat != "agentic":
        return one(cat)
    bf, tr = one("agentic_bfcl"), one("agentic_translation")
    share = float(main["agentic_translation_share"][level])
    if bf is None and tr is None:
        return None
    if tr is None:
        return bf
    if bf is None:
        return tr
    return (1 - share) * bf + share * tr


def _rate(pricing: dict) -> float:
    return float(pricing["gpu"]["hourly_usd"])


def project_main_benchmark(report: dict, pricing: dict, main_cfg: Path = MAIN_CFG) -> dict:
    main = load_yaml(main_cfg)
    prof = workload_profile(report)
    conc = int(main.get("concurrency", 1))
    gpu_count = int(pricing["gpu"].get("count", 1))
    rate = _rate(pricing)
    by_cat, totals = {}, {}
    for cat, n in main["cases_by_category"].items():
        hrs = {lv: (None if (s := _cat_seconds(prof, cat, lv, main)) is None else n * s / 3600 / conc) for lv in LEVELS}
        by_cat[cat] = {"cases": n, "hours": hrs}
    for lv in LEVELS:
        scored = sum(v["hours"][lv] or 0 for v in by_cat.values())
        totals[lv] = scored * (1 + main["overhead"]["idle_fraction"][lv]) + main["overhead"]["startup_h"][lv]
    disk_hourly = pricing["boot_disk"]["size_gib"] * pricing["boot_disk"]["usd_per_gib_month"] / pricing["hours_per_month"]
    cost = {lv: totals[lv] * gpu_count * rate + totals[lv] * disk_hourly for lv in LEVELS}
    missing = [c for c, v in by_cat.items() if v["hours"]["base"] is None]
    lim = [
        f"Workload source: {prof['source']}" + (f" (run {prof['run_id']})" if prof["run_id"] else "") + ".",
        "Pilot has 10 cases per category; per-case means carry wide uncertainty, bracketed as low/base/high.",
        "Main-benchmark dataset breakdown is unknown, so each category scales by the pilot's category mix.",
        f"{main['fresh_cases']['count']} fresh cases have no pilot proxy beyond their category mean.",
        f"Agentic: translation share low/base/high = {main['agentic_translation_share']['low']}/"
        f"{main['agentic_translation_share']['base']}/{main['agentic_translation_share']['high']} (assumption).",
        f"Startup {main['overhead']['startup_h']['base']} h and idle fraction {main['overhead']['idle_fraction']['base']} (base) are assumptions.",
    ]
    if pricing["gpu"].get("status") == "placeholder":
        lim.append(f"GPU rate {rate}/h is a PLACEHOLDER until the live Nebius quote is entered.")
    if missing:
        lim.append(f"No measured cases for: {', '.join(missing)} — excluded from the totals (understates hours).")
    return {"method": (f"Measured per-case wall time (all attempts) by category × main-benchmark case counts, concurrency {conc}, "
                       f"plus idle fraction and one startup. Disk is charged for the same hours."),
            "by_category": by_cat, "total_hours": totals, "total_cost_usd": cost, "rate_usd_per_gpu_hour": rate,
            "gpu_count": gpu_count, "concurrency": conc, "limitations": lim, "workload_source": prof["source"]}


# ---------------------------------------------------------------------------------------------
# 10-model forecast
# ---------------------------------------------------------------------------------------------

def _model_rate(m: dict, rates: dict, pricing: dict) -> tuple[float | None, str, str]:
    """Returns (rate or None, formula symbol, rate status)."""
    gpu = m["hardware"]["gpu"].upper()
    site = "aifarm" if m["site"].lower().replace(" ", "") == "aifarm" else "nebius"
    key = f"{site}_{gpu.lower()}_" + ("internal_usd_per_gpu_hour" if site == "aifarm" else "usd_per_gpu_hour")
    r = rates.get(key) or {}
    if r.get("from_pricing_file"):
        return _rate(pricing), "R_NEB_H100", pricing["gpu"].get("status", "unknown")
    return r.get("value"), r.get("formula_symbol", key.upper()), r.get("status", "missing")


def forecast_models10(report: dict | None, pricing: dict, models_cfg: Path = MODELS_CFG, main_cfg: Path = MAIN_CFG) -> dict:
    main, mc = load_yaml(main_cfg), load_yaml(models_cfg)
    prof = workload_profile(report)
    conc = int(main.get("concurrency", 1))
    rows, sym_totals, known_cost = [], {}, {lv: 0.0 for lv in LEVELS}
    for m in mc["models"]:
        sp, out = m["speed_vs_pilot"], m["output_vs_pilot"]
        hours = {}
        for lv in LEVELS:
            s = sum(n * (_cat_seconds(prof, cat, lv, main, sp[lv], out[lv]) or 0) for cat, n in main["cases_by_category"].items())
            hours[lv] = s / 3600 / conc * (1 + main["overhead"]["idle_fraction"][lv]) + main["overhead"]["startup_h"][lv]
        g = int(m["hardware"]["count"])
        gpu_h = {lv: hours[lv] * g for lv in LEVELS}
        rate, sym, rstat = _model_rate(m, mc["rates"], pricing)
        if rate is not None:
            cost = {lv: gpu_h[lv] * rate for lv in LEVELS}
            for lv in LEVELS:
                known_cost[lv] += cost[lv]
            formula = None
        else:
            cost = {lv: None for lv in LEVELS}
            formula = {lv: f"{gpu_h[lv]:.1f} × {sym}" for lv in LEVELS}
            for lv in LEVELS:
                sym_totals.setdefault(sym, {k: 0.0 for k in LEVELS})[lv] += gpu_h[lv]
        unresolved = "UNRESOLVED" in str(m["checkpoint"])
        ev = sorted({sp.get("evidence", "assumption"), out.get("evidence", "assumption")})
        if prof["source"].startswith("prior") or prof["source"].startswith("MOCK"):
            ev = sorted(set(ev) | {"assumption (workload not yet measured)"})
        rows.append({"name": m["name"], "checkpoint": m["checkpoint"], "checkpoint_resolved": not unresolved,
                     "site": m["site"], "hardware": f"{g}× {m['hardware']['gpu']}", "precision": m["precision"],
                     "memory_fit": m["memory_fit"], "model_hours": hours, "gpu_hours": gpu_h, "rate": rate,
                     "rate_symbol": sym, "rate_status": rstat, "cost_usd": cost, "cost_formula": formula,
                     "evidence": ev, "notes": [x for x in (sp.get("note"), out.get("note")) if x]})
    return {"generated_at": now_iso(), "workload_source": prof["source"], "workload_run": prof["run_id"],
            "cases": main["total"], "cases_by_category": main["cases_by_category"], "concurrency": conc,
            "models": rows, "known_cost_usd": known_cost, "formula_gpu_hours": sym_totals,
            "total_formula": {lv: " + ".join([f"{known_cost[lv]:.2f} USD"] + [f"{v[lv]:.1f} × {s}" for s, v in sym_totals.items()])
                              for lv in LEVELS},
            "notes": ["Ranges multiply speed and output-length multipliers at the same bound (low×low, high×high), "
                      "so low/high are wide on purpose.",
                      "AI Farm internal rates are not in this repo: costs stay as GPU-hours × symbol until supplied.",
                      "B300 multi-GPU entries have weak hardware evidence: provisional ranges only.",
                      "Unresolved checkpoints must be pinned before any of these numbers are used for a decision."]}


def _f(x, d=1):
    return "—" if x is None else f"{x:,.{d}f}"


def render_models10(f: dict) -> str:
    L = ["# 10-model × 432-case cost forecast", "", f"Generated {f['generated_at']}. Workload source: **{f['workload_source']}**"
         + (f" (run {f['workload_run']})" if f["workload_run"] else "") + f". Concurrency {f['concurrency']}.", ""]
    if not f["workload_source"].startswith("measured"):
        L += ["> Workload is NOT measured yet: every number below is a planning assumption.", ""]
    L += ["| Model | Checkpoint | Site / hardware | Precision | Memory fit | GPU-hours (low / base / high) | Cost (low / base / high) | Evidence |",
          "|---|---|---|---|---|---|---|---|"]
    for r in f["models"]:
        gh = " / ".join(_f(r["gpu_hours"][lv]) for lv in LEVELS)
        cost = (" / ".join(f"${_f(r['cost_usd'][lv], 0)}" for lv in LEVELS) if r["rate"] is not None
                else " / ".join(r["cost_formula"][lv] for lv in LEVELS))
        if r["rate"] is not None and r["rate_status"] == "placeholder":
            cost += " (placeholder rate)"
        L.append(f"| {r['name']} | {r['checkpoint']} | {r['site']}, {r['hardware']} | {r['precision']} | {r['memory_fit']} | {gh} | {cost} | {', '.join(r['evidence'])} |")
    L += ["", "**Total** (low / base / high):", ""]
    for lv in LEVELS:
        L.append(f"- {lv}: {f['total_formula'][lv]}")
    L += ["", "Symbols: R_AIF_H100 / R_AIF_B300 = AI Farm internal $/GPU-hour; R_NEB_B300 = Nebius B300 $/GPU-hour.", ""]
    for n in f["notes"]:
        L.append(f"- {n}")
    return "\n".join(L) + "\n"
