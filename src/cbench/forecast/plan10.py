"""The 10-model cost forecast for the final benchmark plan. Hardware: NVIDIA H100 80 GB and B300 288 GB only; all cost is Nebius cash.

Scope per model: 366 public main cases + 2 Klavis chains = 368 public attempts; the 66 fresh cases are a separate line, so the
full benchmark is 434 cases per model and 4,340 attempts for 10 models.

Method (docs/cost_model.md#forecast-10):
  per-case seconds   = measured Qwen3.5-9B pilot time of the SAME sub-task (dataset), split into model-response and other time;
                       sub-tasks without a pilot proxy (FreshStack, fresh cases) use the category mean, single Klavis steps use the
                       measured Granite chain step time.
  other model        = model_s x speed x output + other_s, speed from a decode model fitted on three measured runs, output length from
                       measured (Devstral) or analogy/assumption multipliers.
  one-time setup     = weights download + cold load + engine start + grader images, scaled by checkpoint size (one VM start per model).
  cost               = GPU-hours x rate + disk for the same hours.
Every row carries its evidence level; nothing here is a measured result for a model that has not been run.
"""
from __future__ import annotations

from pathlib import Path

from ..util import REPO_ROOT, load_json, load_yaml, now_iso
from .estimator import _bounds, workload_profile

CFG = REPO_ROOT / "configs" / "forecast" / "plan10.yaml"
LV = ("low", "base", "high")
KEY = {"low": "fast", "base": "base", "high": "slow"}      # low hours = fast decode, high hours = slow decode
TRANSLATION = "repo_translation"


def _reports(reports_dir: Path) -> dict:
    out = {}
    for p in Path(reports_dir).glob("*/report.json"):
        r = load_json(p)
        if not r.get("mock") and r.get("case_walls") and p.parent.name == r.get("run_id"):
            out[r["run_id"]] = r
    return out


def _subtask_profile(report: dict) -> dict:
    b: dict[str, list[dict]] = {}
    for c in report["case_walls"].values():
        if c.get("status") == "unsupported" and not c.get("wall_s"):
            continue
        b.setdefault(c["subtask"], []).append(c)
    out = {}
    for k, cs in b.items():
        walls = [c["wall_s"] for c in cs]
        ms = sum(c["model_s"] for c in cs) / len(cs)
        mean_w = sum(walls) / len(walls)
        out[k] = {"model_s": ms, "other_s": max(mean_w - ms, 0.0), "n": len(cs), "wall_bounds_s": _bounds(walls)}
    return out


def _tok_time_ms(m: dict, cfg: dict, lv: str, gpu: str | None = None, count: int | None = None) -> float:
    """Seconds-per-token model for single-stream decode, in milliseconds, at a bound level (low/base/high)."""
    d, k = cfg["decode"], KEY[lv]
    gpu = gpu or m["hardware"]["gpu"]
    count = count or int(m["hardware"]["count"])
    gb = float(m["gb_per_token"]["value"])
    moe = d["moe_overhead_ms"][k] if m.get("moe") else 0.0
    if gpu == "H100":
        return gb / d["h100"]["eff_bw_gb_s"][k] * 1000 + d["h100"]["overhead_ms"][k] + moe
    if count == 1:
        return gb / d["b300_single"]["eff_bw_gb_s"][k] * 1000 + d["b300_single"]["overhead_ms"][k] + moe
    eff = d["b300_multi"]["efficiency"][count][k]
    return gb / (count * cfg["hardware"]["B300"]["bandwidth_gb_s"] * eff) * 1000 + d["b300_multi"]["overhead_ms"][k]


def _speed(m: dict, cfg: dict, lv: str, **kw) -> float:
    t_ref = 1000.0 / cfg["decode"]["reference_tok_s"]
    return _tok_time_ms(m, cfg, lv, **kw) / t_ref * cfg["decode"]["non_decode_factor"][KEY[lv]]


def _case_s(prof: dict, bucket: str, lv: str, speed: float, out: float, cat_prof: dict, cat: str) -> float:
    v = prof.get(bucket) or cat_prof[cat if cat != "agentic" else "agentic_bfcl"]
    base_w = v["model_s"] + v["other_s"]
    scale = (v["wall_bounds_s"][lv] / base_w) if base_w and v["wall_bounds_s"][lv] is not None else 1.0
    return (v["model_s"] * speed * out + v["other_s"]) * scale


def _klavis_step_s(cfg: dict, lv: str, speed: float, out: float) -> float:
    ch = cfg["chains"]
    step = ch["hours_at_pace"][KEY[lv]] * 3600 / ch["steps_total"]
    return step * (ch["model_share"] * speed * out + (1 - ch["model_share"]))


def _main_hours(m: dict, cfg: dict, prof: dict, cat_prof: dict, lv: str, speed: float, out: float, part: str = "public") -> float:
    tot = 0.0
    if part == "public":
        for cat, mix in cfg["workload"]["public"].items():
            for bucket, n in mix.items():
                if bucket == "klavis_step":
                    tot += n * _klavis_step_s(cfg, lv, speed, out)
                elif bucket == "__category_mean__":
                    tot += n * _case_s({}, bucket, lv, speed, out, cat_prof, cat)
                else:
                    tot += n * _case_s(prof, bucket, lv, speed, out, cat_prof, cat)
    else:
        for cat, n in cfg["workload"]["fresh"].items():
            tot += n * _case_s({}, "__category_mean__", lv, speed, out, cat_prof, cat)
    return tot / 3600


def _setup_hours(m: dict, cfg: dict, lv: str) -> float:
    s, k = cfg["setup"], KEY[lv]
    w = float(m["weights_gb"]["value"])
    return 2 * w / s["load_gb_per_s"][k] / 3600 + s["engine_fixed_min"][k] / 60 + s["verify_h"][k] + s["bootstrap_h"]


def _disk_gib(m: dict, cfg: dict) -> float:
    h = cfg["setup"]["disk_headroom"]
    return max(400.0, float(m["weights_gb"]["value"]) * h["factor"] + h["extra_gib"])


def _sessions_hours(session_dir: Path | None) -> tuple[float, float]:
    """(VM hours, hours from first to last timeline event) from the measured hosting timeline."""
    if not session_dir or not Path(session_dir).exists():
        return 0.0, 0.0
    from ..telemetry import hosting

    tl = hosting.load(session_dir)
    vm = sum(hosting.hours_between(a, b) or 0.0 for a, b in hosting.allocation_intervals(tl))
    ts = sorted(e["ts"] for e in tl if e.get("ts"))
    span = (hosting.hours_between(ts[0], ts[-1]) or 0.0) if ts else 0.0
    return vm, span


def build(reports_dir: Path, pricing_path: Path, session_dir: Path | None = None, cfg_path: Path = CFG) -> dict:
    cfg, pricing = load_yaml(cfg_path), load_yaml(pricing_path)
    reps = _reports(reports_dir)
    q, dv = reps.get("pilot-qwen3.5-9b"), reps.get("pilot-devstral-small-2")
    if not q:
        raise SystemExit("the measured Qwen3.5-9B pilot report is required (reports/pilot-qwen3.5-9b/report.json)")
    prof = _subtask_profile(q)
    cat_prof = workload_profile(q)["buckets"]
    rates = {"h100_spot": float(pricing["gpu"]["hourly_usd"]), "h100_on_demand": float(cfg["rates"]["h100_on_demand"]),
             "b300_on_demand": float(cfg["rates"]["b300_on_demand"]), "b300_spot_floor": float(cfg["rates"]["b300_spot_floor"])}
    disk_gib_h = pricing["boot_disk"]["usd_per_gib_month"] / pricing["hours_per_month"]
    chain_runs = [reps[r] for r in ("granite-4.2-8b-ag31", "granite-4.2-8b-ag32") if r in reps]
    chain_h_measured = sum((r.get("time") or {}).get("scoring_window_h", 0) for r in chain_runs)
    # measured Devstral multipliers (model-response time ratio split into per-token speed and output length)
    dev = None
    if dv:
        qm = sum(c["model_s"] for c in q["case_walls"].values())
        dm = sum(c["model_s"] for c in dv["case_walls"].values())
        qt, dt = q["usage"]["completion_tokens"], dv["usage"]["completion_tokens"]
        dev = {"out": dt / qt, "speed": (dm / qm) / (dt / qt)}

    rows = []
    for m in cfg["models"]:
        g = int(m["hardware"]["count"])
        gpu = m["hardware"]["gpu"]
        out = {lv: float(m["output_vs_pilot"][KEY[lv]]) for lv in LV}
        evidence = [m["output_vs_pilot"].get("evidence", "assumption"), "roofline decode model"]
        if m["name"] == "Qwen3.5-9B":
            speed, out, evidence = {lv: 1.0 for lv in LV}, {lv: 1.0 for lv in LV}, ["measured"]
        elif m.get("measured_run") == "pilot-devstral-small-2" and dev:
            speed, out, evidence = {lv: dev["speed"] for lv in LV}, {lv: dev["out"] for lv in LV}, ["measured"]
        elif m.get("measured_tok_s"):
            speed = {lv: cfg["decode"]["reference_tok_s"] / m["measured_tok_s"] for lv in LV}
            evidence = [m["output_vs_pilot"].get("evidence", "assumption"), "measured decode speed"]
        else:
            speed = {lv: _speed(m, cfg, lv) for lv in LV}
        rr = reps.get(m.get("measured_run") or "")
        tps_meas = (rr["latency"]["generation_tps"]["median"] if rr else m.get("measured_tok_s"))
        main = {lv: _main_hours(m, cfg, prof, cat_prof, lv, speed[lv], out[lv]) for lv in LV}
        fresh = {lv: _main_hours(m, cfg, prof, cat_prof, lv, speed[lv], out[lv], "fresh") for lv in LV}
        ch = cfg["chains"]
        if m.get("chains_measured") and chain_runs:
            chains, chain_ev = {lv: chain_h_measured for lv in LV}, "measured (AG-31 + AG-32)"
        else:
            chains = {lv: ch["hours_at_pace"][KEY[lv]] * (ch["model_share"] * speed[lv] * out[lv] + 1 - ch["model_share"]) for lv in LV}
            chain_ev = "anchored on Granite's measured chain time; high is an assumption"
        setup = {lv: _setup_hours(m, cfg, lv) for lv in LV}
        idle = {lv: cfg["idle_fraction"][KEY[lv]] for lv in LV}
        gf = float(cfg.get("greenfield_hours_per_model", 0.0))
        pub = {lv: (main[lv] + chains[lv]) * (1 + idle[lv]) + setup[lv] + gf for lv in LV}
        full = {lv: (main[lv] + fresh[lv] + chains[lv]) * (1 + idle[lv]) + setup[lv] + gf for lv in LV}
        dgib = _disk_gib(m, cfg)
        row = {"name": m["name"], "checkpoint": m["checkpoint"], "gpu": gpu, "gpu_count": g, "hardware": f"{g}× {gpu}",
               "precision": m["precision"], "params": m["params"], "weights_gb": m["weights_gb"], "disk_gib": dgib,
               "feasibility": m.get("feasibility"), "evidence": evidence, "chain_evidence": chain_ev,
               "speed_vs_pilot": speed, "output_vs_pilot": out,
               "tok_s_single_stream": {lv: (tps_meas if tps_meas else 1000.0 / _tok_time_ms(m, cfg, lv)) for lv in LV},
               "hours": {"main_public": main, "chains": chains, "greenfield": {lv: gf for lv in LV}, "fresh": fresh, "setup": setup, "public_total": pub, "full_total": full}}
        for scope, hrs in (("public", pub), ("full", full)):
            gpu_h = {lv: hrs[lv] * g for lv in LV}
            row[f"gpu_hours_{scope}"] = gpu_h
            if gpu == "H100":
                row[f"cost_{scope}"] = {"spot": {lv: gpu_h[lv] * rates["h100_spot"] + dgib * disk_gib_h * hrs[lv] for lv in LV},
                                        "on_demand": {lv: gpu_h[lv] * rates["h100_on_demand"] + dgib * disk_gib_h * hrs[lv] for lv in LV}}
            else:
                row[f"cost_{scope}"] = {"on_demand": {lv: gpu_h[lv] * rates["b300_on_demand"] + dgib * disk_gib_h * hrs[lv] for lv in LV},
                                        "spot_floor": {lv: gpu_h[lv] * rates["b300_spot_floor"] + dgib * disk_gib_h * hrs[lv] for lv in LV}}
        # optional extras (not in totals)
        extras = []
        if m.get("optional_extra"):
            mult = float(m["optional_extra"]["output_multiplier"])
            hi = {lv: _main_hours(m, cfg, prof, cat_prof, lv, speed[lv], out[lv] * mult) * (1 + idle[lv]) * g for lv in LV}
            extras.append({"what": f"{m['optional_extra']['name']} (main 366 cases only, output x{mult:g})", "gpu_hours": hi,
                           "cost_usd": {lv: hi[lv] * (rates["h100_spot"] if gpu == "H100" else rates["b300_on_demand"]) for lv in LV}})
        if gpu == "H100":         # same model on one B300 (cross-hardware)
            sp_b = {lv: _speed(m, cfg, lv, gpu="B300", count=1) for lv in LV}
            hb = {lv: ((_main_hours(m, cfg, prof, cat_prof, lv, sp_b[lv], out[lv]) + chains[lv]) * (1 + idle[lv]) + setup[lv]) for lv in LV}
            extras.append({"what": "same model on 1× B300 at $9.50 (public 368 attempts)", "gpu_hours": hb,
                           "cost_usd": {lv: hb[lv] * rates["b300_on_demand"] for lv in LV}})
        row["optional"] = extras
        if gpu == "B300":
            row["cross_hardware_note"] = "not on H100: the weights alone need more than one 80 GB card, so this is not a practical deployment"
        rows.append(row)

    def tot(scope, mix):
        out = {}
        for lv in LV:
            s = 0.0
            for r in rows:
                c = r[f"cost_{scope}"]
                s += (c["spot"][lv] if r["gpu"] == "H100" else c["on_demand"][lv]) if mix == "mixed" else \
                     (c["on_demand"][lv] if mix == "all_on_demand" else (c["spot"][lv] if r["gpu"] == "H100" else c["spot_floor"][lv]))
            out[lv] = s
        return out

    totals = {sc: {"mixed": tot(sc, "mixed"), "all_on_demand": tot(sc, "all_on_demand"), "b300_spot_floor": tot(sc, "spot_floor")}
              for sc in ("public", "full")}
    by_gpu = {sc: {g: {lv: sum(r[f"gpu_hours_{sc}"][lv] for r in rows if r["gpu"] == g) for lv in LV} for g in ("H100", "B300")}
              for sc in ("public", "full")}
    # Qwen category-based cross-check (the earlier method) on the same 366 cases
    cat_counts = {c: sum(v.values()) for c, v in cfg["workload"]["public"].items()}
    xs = 0.0
    for c, n in cat_counts.items():
        key = c if c != "agentic" else None
        if key:
            v = cat_prof[key]
            xs += n * (v["model_s"] + v["other_s"])
        else:
            share = cfg["workload"]["public"]["agentic"]["repo_translation"] / n
            bf, tr = cat_prof["agentic_bfcl"], cat_prof["agentic_translation"]
            xs += n * ((1 - share) * (bf["model_s"] + bf["other_s"]) + share * (tr["model_s"] + tr["other_s"]))
    qrow = next(r for r in rows if r["name"] == "Qwen3.5-9B")
    klavis_h = sum(n for mix in cfg["workload"]["public"].values() for b, n in mix.items() if b == "klavis_step") * _klavis_step_s(cfg, "base", 1.0, 1.0) / 3600
    # credits
    vm_h, span_h = _sessions_hours(session_dir)
    spent = vm_h * rates["h100_spot"] + span_h * 400 * disk_gib_h
    credits = float(pricing["credits"]["promo_balance_usd"])
    sv = {"vm_hours": vm_h, "timeline_hours": span_h, "spent_estimate_usd": spent, "credits_usd": credits, "remaining_estimate_usd": credits - spent}
    notes = [
        "Hardware is H100 80 GB and B300 288 GB only. GPU counts are preliminary until checked against checkpoint memory, engine support, context length, KV cache, concurrency and distributed-inference requirements.",
        "Prices (USD per GPU-hour): H100 spot $0.79, H100 on-demand $4.50, B300 on-demand $9.50 (the stated B300 assumption). The console's B300 spot 'from $0.99' is a floor and appears only as a sensitivity.",
        "Measured: Qwen3.5-9B and Devstral Small 2 (40-case pilots, scaled to the 366 public cases by sub-task) and Granite's two chains. Everything else is a planning estimate: speed from a decode model fitted to three measured H100 runs, output length from analogy or assumption.",
        "B300 multi-GPU decode speed has no measurement behind it; its efficiency and communication overhead are assumptions, so the B300 rows are wide on purpose.",
        "Each model needs one VM session: setup (weights download and cold load at the measured 195 MB/s, engine start, grader images) is billed on all GPUs. Staging the weights on a cheaper machine could cut the B300 setup cost; not assumed here.",
        f"The 2 long chains at {cfg['chains']['hours_at_pace']['fast']} / {cfg['chains']['hours_at_pace']['base']} / {cfg['chains']['hours_at_pace']['slow']} h (both, at the Qwen pace): base is Granite's measured 3.85 h converted to the Qwen pace; low and high (a model that keeps iterating) are assumptions. Their theoretical cap is about {cfg['chains']['theoretical_cap_hours']} h; the runner's spend limit is the guard.",
        f"Greenfield IDE evaluation: a fixed {float(cfg.get('greenfield_hours_per_model', 0)):g} wall-clock hours per model on the same VM and GPUs, included in every total (no extra setup).",
        "The 66 fresh cases are priced at the category-mean proxy (no pilot case exists for them).",
        f"The plan's own figure of 9 to 33 warm hours per model compares with {min(r['hours']['public_total']['base'] for r in rows):.0f} to {max(r['hours']['public_total']['base'] for r in rows):.0f} wall-clock hours here (base level, public scope including setup); the plan's H100 dollar range of $7.11 to $26.07 at spot compares with the H100 rows above.",
    ]
    return {"generated_at": now_iso(), "rates": rates, "scope": {"models": len(rows), "public_attempts_per_model": 368, "main_public": 366,
            "chains": 2, "fresh": 66, "full_per_model": 434, "public_all": 368 * len(rows), "full_all": 434 * len(rows)},
            "models": rows, "totals": totals, "gpu_hours_by_type": by_gpu, "credits": sv,
            "cross_check": {"qwen_category_based_main_hours_base": xs / 3600, "qwen_dataset_based_main_hours_base": qrow["hours"]["main_public"]["base"],
                            "klavis_single_step_hours_base": klavis_h,
                            "note": "same 366 cases, Qwen3.5-9B, base level, scoring only: the dataset-weighted figure replaces the earlier category-mean method"},
            "chain_measured_hours": chain_h_measured, "notes": notes}


def _h(x, d=1):
    return "—" if x is None else f"{x:,.{d}f}"


def _usd(x):
    return "—" if x is None else (f"${x:,.2f}" if x < 100 else f"${x:,.0f}")


def _tri(d, f):
    return " / ".join(f(d[lv]) for lv in LV)


def render(m: dict) -> str:
    r, s = m["rates"], m["scope"]
    L = ["# 10-model cost forecast (H100 80 GB and B300 288 GB, Nebius cash)", "",
         f"Generated {m['generated_at']}. Low / base / high everywhere. Per model: **{s['public_attempts_per_model']} public attempts** ({s['main_public']} main cases + {s['chains']} Klavis chains), "
         f"plus {s['fresh']} fresh cases = **{s['full_per_model']}**; {s['models']} models = {s['public_all']:,} public attempts, {s['full_all']:,} in full.", "",
         f"Prices (USD per GPU-hour): H100 spot ${r['h100_spot']:.2f}, H100 on-demand ${r['h100_on_demand']:.2f}, B300 on-demand ${r['b300_on_demand']:.2f}; B300 spot floor ${r['b300_spot_floor']:.2f} only as a sensitivity.", "",
         "## Totals", "", "| Scope | H100 models at spot, B300 at $9.50 on-demand | everything on-demand | B300 at the $0.99 spot floor (lower bound) |", "|---|---|---|---|"]
    for sc, name in (("public", "Public: 366 cases + 2 chains, 10 models (3,680 attempts)"), ("full", "Full: public + 66 fresh, 10 models (4,340 attempts)")):
        t = m["totals"][sc]
        L.append(f"| {name} | **{_tri(t['mixed'], _usd)}** | {_tri(t['all_on_demand'], _usd)} | {_tri(t['b300_spot_floor'], _usd)} |")
    g = m["gpu_hours_by_type"]
    L += ["", f"GPU-hours, public scope: H100 {_tri(g['public']['H100'], _h)}; B300 {_tri(g['public']['B300'], _h)}. Full scope: H100 {_tri(g['full']['H100'], _h)}; B300 {_tri(g['full']['B300'], _h)}.", ""]
    comp = {k: {lv: sum(x["hours"][k][lv] * x["gpu_count"] for x in m["models"]) for lv in LV} for k in ("main_public", "chains", "fresh", "setup")}
    L += ["GPU-hours by part, all 10 models (the two chains and the B300 setup are the biggest uncertainties):", "",
          "| Part | low / base / high GPU-hours |", "|---|---|"] + [f"| {k} | {_tri(v, _h)} |" for k, v in comp.items()] + [""]
    c = m["credits"]
    L += [f"Credits: ${c['credits_usd']:.2f} promotional, about ${c['remaining_estimate_usd']:.2f} left by the timeline estimate (the real bill is not imported). The H100 models fit; the B300 models do not, so they are cash.", "",
          "## Per model (public scope = 366 cases + 2 chains, one VM session including setup)", "",
          "| Model | Hardware, precision | Single-stream tok/s | GPU-hours | Cost | Evidence |", "|---|---|---|---|---|---|"]
    for x in m["models"]:
        cp = x["cost_public"]
        if x["gpu"] == "H100":
            cost = _tri(cp["spot"], _usd) + " spot<br>" + _tri(cp["on_demand"], _usd) + " on-demand"
        else:
            cost = _tri(cp["on_demand"], _usd) + " on-demand $9.50<br>" + _tri(cp["spot_floor"], _usd) + " at the $0.99 floor"
        L.append(f"| {x['name']} | {x['hardware']}, {x['precision']} | {_tri(x['tok_s_single_stream'], lambda v: f'{v:,.0f}')} | {_tri(x['gpu_hours_public'], _h)} | {cost} | {', '.join(x['evidence'])} |")
    L += ["", "## Where the hours go (wall-clock hours per model, base level)", "",
          "| Model | Main 366 | 2 chains | Fresh 66 | One-time setup | Public total | Full total |", "|---|---|---|---|---|---|---|"]
    for x in m["models"]:
        h = x["hours"]
        L.append(f"| {x['name']} | {h['main_public']['base']:.2f} | {h['chains']['base']:.2f} | {h['fresh']['base']:.2f} | {h['setup']['base']:.2f} | {h['public_total']['base']:.2f} | {h['full_total']['base']:.2f} |")
    L += ["", "## Full scope (434 cases per model)", "", "| Model | GPU-hours | Cost (H100 spot / B300 on-demand) |", "|---|---|---|"]
    for x in m["models"]:
        cf = x["cost_full"]
        L.append(f"| {x['name']} | {_tri(x['gpu_hours_full'], _h)} | {_tri(cf['spot'] if x['gpu'] == 'H100' else cf['on_demand'], _usd)} |")
    L += ["", "## Fit and feasibility (preliminary GPU counts)", ""]
    for x in m["models"]:
        w = x["weights_gb"]
        L.append(f"- **{x['name']}** ({x['hardware']}): weights {w['value']:,.0f} GB ({w['basis']}), disk {x['disk_gib']:,.0f} GiB." + (f" {x['feasibility'].rstrip('.')}." if x["feasibility"] else "") + (f" Not on H100: {x['cross_hardware_note'].split(': ',1)[1]}." if x.get("cross_hardware_note") else ""))
    L += ["", "## Optional extras (not in the totals)", ""]
    for x in m["models"]:
        for e in x["optional"]:
            L.append(f"- {x['name']}: {e['what']}: {_tri(e['gpu_hours'], _h)} GPU-hours = {_tri(e['cost_usd'], _usd)}.")
    cc = m["cross_check"]
    L += ["", "## Cross-check", "", f"- Qwen3.5-9B scoring hours for the 366 public cases: {cc['qwen_dataset_based_main_hours_base']:.2f} h by dataset (used) vs {cc['qwen_category_based_main_hours_base']:.2f} h by category mean (earlier method); the difference is mostly the 12 single Klavis steps, {cc['klavis_single_step_hours_base']:.1f} h at the base step time, which the category mean treats as ordinary cases.",
          f"- Granite chain time measured: {m['chain_measured_hours']:.2f} h for both chains (0 of 23 steps passed).", "", "## Notes", ""]
    L += [f"- {n}" for n in m["notes"]]
    return "\n".join(L) + "\n"
