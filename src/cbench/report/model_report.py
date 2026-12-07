"""Standalone per-model report (used for the Qwen primary report; works for any model run).

Reads raw results first (cases/, attempts/, events, telemetry, hosting timeline) and writes
  <out>/report.md     readable summary
  <out>/report.json   machine-readable (everything in the markdown and more)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

from .. import CATEGORIES, UNAVAILABLE
from ..cost import allocate_cases, assign_to_model, load_billing, session_costs
from ..mock import MOCK_BANNER
from ..runner import load_manifest
from ..store import RunStore
from ..telemetry import gpu as gpu_tel
from ..telemetry import hosting
from ..util import atomic_write_json, atomic_write_text, load_json, load_yaml, median, now_iso, percentile

STATUS_ORDER = ["pass", "fail_model", "timeout", "context_limit", "unsupported", "infra_failure", "pending_manual",
                "budget_cutoff", "not_run"]
STATUS_LABEL = {"pass": "passed", "fail_model": "model failure", "timeout": "timeout", "context_limit": "context limit",
                "unsupported": "unsupported", "infra_failure": "infrastructure failure", "pending_manual": "pending manual grade",
                "budget_cutoff": "budget cutoff (not run)", "not_run": "not run (interrupted)"}


def _f(x, nd=2, unit=""):
    if x is None:
        return "n/a"
    if isinstance(x, str):
        return x
    return f"{x:,.{nd}f}{unit}"


def _usd(x):
    return "undefined" if x is None else f"${x:,.2f}"


def explain_case(r: dict, att: dict | None) -> str:
    """One-line explanation grounded in the attempt log."""
    u, a, t = r.get("usage") or {}, r.get("agent") or {}, r.get("timing") or {}
    bits = [f"{u.get('model_calls', 0)} model calls ({_f(t.get('model_s'), 1)} s)"]
    ct = u.get("completion_tokens")
    if isinstance(ct, int):
        bits.append(f"{ct:,} output tokens")
    if a.get("tool_calls"):
        bits.append(f"{a['tool_calls']} tool calls ({_f(a.get('tool_wait_s'), 1)} s tools, {_f(a.get('build_test_wait_s'), 1)} s build/test)")
    if t.get("grading_s"):
        bits.append(f"grading {_f(t['grading_s'], 1)} s")
    if r.get("infra_retries"):
        bits.append(f"{r['infra_retries']} infrastructure retr{'y' if r['infra_retries'] == 1 else 'ies'}")
    if u.get("length_truncations"):
        bits.append(f"{u['length_truncations']} responses cut at the output limit")
    bits.append(f"ended by {r.get('termination')}")
    g = r.get("grade") or {}
    if g.get("reason"):
        bits.append(f"grader: {g['reason']}")
    return "; ".join(bits)


def _examples(results: dict, attempts: dict) -> dict:
    ex = defaultdict(list)
    for pid, r in sorted(results.items()):
        a, g = r.get("agent") or {}, r.get("grade") or {}
        last = (attempts.get(pid) or [{}])[-1]
        out = (last.get("output") or {})
        final = (out.get("final_text") or "").strip().replace("\n", " ")[:300]
        if r["status"] == "fail_model" and not a.get("invalid_tool_calls"):
            ex["reasoning_or_answer_errors"].append({"pilot_id": pid, "why": g.get("reason"), "answer_excerpt": final})
        if a.get("invalid_tool_calls") or a.get("malformed_responses"):
            errs = [e for e in out.get("tool_events", []) if not e.get("ok")][:3]
            ex["invalid_tool_use"].append({"pilot_id": pid, "invalid_calls": a.get("invalid_tool_calls"),
                                           "malformed": a.get("malformed_responses"),
                                           "first_errors": [f"{e.get('name')}: {e.get('error')}" for e in errs]})
        if r["status"] in ("timeout", "context_limit") or a.get("loop_detected"):
            ex["timeouts_limits_loops"].append({"pilot_id": pid, "termination": r.get("termination"), "status": r["status"]})
        if g.get("tests_total") and r["status"] == "fail_model":
            ex["test_failures"].append({"pilot_id": pid, "tests": f"{g.get('tests_passed')}/{g.get('tests_total')}", "why": g.get("reason")})
        if r["status"] == "pass" and (a.get("tool_errors") or r.get("infra_retries")):
            ex["successful_recovery"].append({"pilot_id": pid, "tool_errors": a.get("tool_errors"),
                                              "infra_retries": r.get("infra_retries")})
    return {k: v[:4] for k, v in ex.items()}


def _provisional(results: dict) -> list[dict]:
    """Automatic pre-scores for cases awaiting a human grade (rubric keyword match / PR-review location match)."""
    out = []
    for pid, r in sorted(results.items()):
        if r["status"] != "pending_manual":
            continue
        d = (r.get("grade") or {}).get("detail") or {}
        if d.get("review_kind") == "prbench":
            n, tot = d.get("provisional_location_matches", 0), d.get("substantive_total") or 0
            out.append({"pilot_id": pid, "kind": "PR review (location match)", "score": f"{n}/{tot}", "provisional_pass": n >= 1})
        else:
            sc, th = d.get("provisional_auto_score"), d.get("pass_threshold", 0.6)
            out.append({"pilot_id": pid, "kind": f"rubric (keywords, rubric {d.get('rubric_status', '?')})",
                        "score": sc, "provisional_pass": sc is not None and sc >= th})
    return out



def _csv_rows(path: Path) -> list[dict]:
    import csv

    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _stats(vals: list[float]) -> dict:
    vals = [v for v in vals if v is not None]
    if not vals:
        return UNAVAILABLE
    return {"n": len(vals), "mean": sum(vals) / len(vals), "p50": median(vals), "p95": percentile(vals, 95),
            "p99": percentile(vals, 99) if len(vals) >= 100 else "n<100 (not reported)", "max": max(vals), "min": min(vals)}


def extra_metrics(run_dir: Path, results: dict, attempts: dict, tl: list, model_id: str, view: dict | None = None, exclude: list | None = None) -> dict:
    """Metrics that are in the raw data but not in the main sections: full latency distribution, tokens per category,
    context utilisation, GPU temperature/power, KV-cache usage, queueing, warm restart. Missing -> 'unavailable'."""
    calls = [(pid, c) for pid, atts in attempts.items() for a in atts for c in ((a.get("output") or {}).get("calls") or [])]
    ev = {"request_latency_s": _stats([_fnum(c.get("latency_s")) for _, c in calls]),
          "ttft_s": _stats([_fnum(c.get("ttft_s")) for _, c in calls]),
          "generation_tps": _stats([_fnum(c.get("generation_tps")) for _, c in calls])}
    by_cat: dict = {}
    for pid, r in results.items():
        cat = r["category"]
        d = by_cat.setdefault(cat, {"cases": 0, "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0,
                                    "passes": 0, "pass_tokens": 0})
        d["cases"] += 1
        pt = ct = rt = 0
        for a in attempts.get(pid, []):
            for c in ((a.get("output") or {}).get("calls") or []):
                pt += c.get("prompt_tokens") if isinstance(c.get("prompt_tokens"), int) else 0
                ct += c.get("completion_tokens") if isinstance(c.get("completion_tokens"), int) else 0
                rt += c.get("reasoning_tokens") if isinstance(c.get("reasoning_tokens"), int) else 0
        d["prompt_tokens"] += pt
        d["completion_tokens"] += ct
        d["reasoning_tokens"] += rt
        if r["status"] == "pass":
            d["passes"] += 1
            d["pass_tokens"] += pt + ct
    for d in by_cat.values():
        d["avg_input_per_case"] = d["prompt_tokens"] / d["cases"]
        d["avg_output_per_case"] = d["completion_tokens"] / d["cases"]
        d["tokens_per_successful_task"] = (d["pass_tokens"] / d["passes"]) if d["passes"] else None
    ctx = []
    for pid, r in results.items():
        lim = (r.get("limits") or {}).get("context_tokens")
        mp = max([c.get("prompt_tokens") for a in attempts.get(pid, []) for c in ((a.get("output") or {}).get("calls") or [])
                  if isinstance(c.get("prompt_tokens"), int)] or [0])
        if lim:
            ctx.append({"pilot_id": pid, "max_prompt_tokens": mp, "context_limit": lim, "utilisation": round(mp / lim, 3)})
    ctx.sort(key=lambda x: -x["utilisation"])
    skip = lambda rows: [r for r in rows if not any(a <= r["ts"] <= b for a, b in (exclude or []))]
    g = skip(_csv_rows(run_dir / "telemetry" / "gpu.csv"))
    gpu = ({"temperature_c": _stats([_fnum(x.get("temperature.gpu")) for x in g]),
            "power_w": _stats([_fnum(x.get("power.draw")) for x in g]),
            "memory_util_pct": _stats([_fnum(x.get("utilization.memory")) for x in g])} if g else UNAVAILABLE)
    v = skip(_csv_rows(run_dir / "telemetry" / "vllm_metrics.csv"))
    last = v[-1] if v else {}
    qs, qc = _fnum(last.get("queue_time_sum")), _fnum(last.get("queue_time_count"))
    vllm = ({"kv_cache_usage": _stats([_fnum(x.get("kv_cache_usage")) for x in v]),
             "requests_running_max": max([_fnum(x.get("requests_running")) or 0 for x in v]),
             "requests_waiting_max": max([_fnum(x.get("requests_waiting")) or 0 for x in v]),
             "server_queue_time_mean_s": (qs / qc) if qs is not None and qc else UNAVAILABLE} if v else UNAVAILABLE)
    view = view or {}
    warm = view.get("warm_s") if view.get("warm_s") is not None else UNAVAILABLE
    cold = view.get("cold_s") if view.get("cold_s") is not None else UNAVAILABLE
    return {"latency_distribution": ev, "tokens_by_category": by_cat, "context_utilisation_top": ctx[:8],
            "gpu_extra": gpu, "vllm_server": vllm, "warm_restart_s": warm, "first_launch_to_ready_s": cold,
            "system_cpu_ram": {"status": UNAVAILABLE, "reason": "host CPU/RAM utilisation was not sampled in this run"}}


def _run_view(tl: list[dict], run_id: str, model_id: str) -> dict:
    """The hosting events that belong to THIS run when a session holds several runs (e.g. a standard and a relaxed run of
    the same model): its scoring window, the endpoint_ready and model_launch that preceded it, earlier failed launches,
    the smoke test, and any warm restart after it."""
    wins, open_ = [], None
    for e in tl:
        if e["event"] == "scoring_start":
            if open_ is None or open_[1] != e.get("run_id"):   # a resumed run restarts scoring: keep the first start
                open_ = (e["ts"], e.get("run_id"))
        elif e["event"] == "scoring_end" and open_:
            wins.append((open_[0], e["ts"], open_[1] or e.get("run_id")))
            open_ = None
    mine = next((w for w in wins if w[2] == run_id), wins[0] if wins else None)
    ev = lambda name: [e["ts"] for e in tl if e["event"] == name and e.get("model") in (None, model_id)]
    if not mine:
        return {"wins": wins, "mine": None}
    s_ts, e_ts = mine[0], mine[1]
    prior_end = max([e["ts"] for e in tl if e["event"] == "scoring_end" and e["ts"] < s_ts], default=None)   # any model
    next_start = min([w[0] for w in wins if w[0] > e_ts], default=None)
    readies = [t for t in ev("endpoint_ready") if t <= s_ts]
    ready_ts = readies[-1] if readies else None
    launches_all = [t for t in ev("model_launch") if ready_ts and t <= ready_ts]
    last_launch = launches_all[-1] if launches_all else None
    prev_ready = max([t for t in readies if last_launch and t < last_launch], default=None)
    failed = [t for t in launches_all if t < (last_launch or "") and (prev_ready is None or t > prev_ready)]
    smokes = [t for t in ev("smoke_start") if t <= s_ts and (prior_end is None or t > prior_end)]
    smoke_end = next((t for t in ev("smoke_end") if smokes and t >= smokes[-1]), None)
    vm_allocs = [e["ts"] for e in tl if e["event"] == "vm_allocated" and e["ts"] <= (ready_ts or s_ts)]
    first_run = prior_end is None
    start_ts = (vm_allocs[0] if vm_allocs else None) if first_run else (vm_allocs[-1] if vm_allocs and vm_allocs[-1] > prior_end else last_launch)
    warm_ready = next((t for t in ev("endpoint_ready") if t > e_ts and (next_start is None or t < next_start)), None)
    warm_launch = max([t for t in ev("model_launch") if warm_ready and e_ts < t <= warm_ready], default=None)
    return {"wins": wins, "mine": mine, "first_run": first_run, "ready_ts": ready_ts, "last_launch": last_launch,
            "failed_launch_h": hosting.hours_between(failed[0], last_launch) if failed else None, "start_ts": start_ts,
            "smoke": (smokes[-1] if smokes else None, smoke_end), "prior_end": prior_end,
            "cold_s": (hosting.hours_between(last_launch, ready_ts) or 0) * 3600 if last_launch and ready_ts else None,
            "warm_s": (hosting.hours_between(warm_launch, warm_ready) or 0) * 3600 if warm_launch and warm_ready else None}


def _startup_stages(lines: list[str], launch_ts: str | None, ready_ts: str | None) -> list[dict] | None:
    """Stage durations of one vLLM launch from the server log's own timestamps (log lines carry 'MM-DD HH:MM:SS' in UTC)."""
    import re
    from ..util import parse_iso

    if not (lines and launch_ts and ready_ts):
        return None
    day = parse_iso(ready_ts).date()

    def at(pattern):
        for l in lines:
            m = re.search(r"(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)", l)
            if m and re.search(pattern, l):
                from datetime import datetime, timezone
                return datetime(day.year, int(m[1]), int(m[2]), int(m[3]), int(m[4]), int(m[5]), tzinfo=timezone.utc)
        return None

    t_launch, t_ready = parse_iso(launch_ts), parse_iso(ready_ts)
    t_init, t_loaded, t_kv, t_graph = at(r"Initializing a V1 LLM engine"), at(r"Model loading took"), at(r"Available KV cache memory"), at(r"Graph capturing finished")
    wl = next((float(m[1]) for l in lines if (m := re.search(r"Model loading took [\d.]+ GiB memory and ([\d.]+) seconds", l))), None)
    gc = next((float(m[1]) for l in lines if (m := re.search(r"Graph capturing finished in ([\d.]+) secs", l))), None)
    sec = lambda a, b: round((b - a).total_seconds(), 1) if a and b else None
    out = [{"stage": "Container start and engine initialisation", "seconds": sec(t_launch, t_init)},
           {"stage": "Weight load (from the on-disk copy)", "seconds": round(wl, 1) if wl is not None else sec(t_init, t_loaded)},
           {"stage": "Memory profiling and KV-cache sizing", "seconds": sec(t_loaded, t_kv)},
           {"stage": "CUDA-graph capture", "seconds": gc if gc is not None else sec(t_kv, t_graph)},
           {"stage": "Final warm-up until the API answered", "seconds": sec(t_graph, t_ready) if t_graph else sec(t_kv, t_ready)}]
    return [x for x in out if x["seconds"] is not None]


def build(run_dir: Path, pricing_path: Path, out_dir: Path, session_dir: Path | None = None,
          billing_path: Path | None = None, other_models: list[str] | None = None, budget_target: float | None = None) -> dict:
    store = RunStore(run_dir)
    meta = store.load_meta()
    if meta is None:
        raise SystemExit(f"{run_dir} is not a run directory")
    mock = bool(meta.get("mock"))
    model_id = meta["model"]["id"]
    results = store.all_results()
    attempts = {pid: store.load_attempts(pid) for pid in results}
    manifest = load_manifest(meta["manifest_path"])
    assigned = manifest["cases"]
    summary = load_json(run_dir / "run_summary.json") if (run_dir / "run_summary.json").exists() else {}
    events = store.events()
    budget_stop = any(e["event"] == "budget_cutoff" for e in events)
    session_dir = Path(session_dir or Path(meta["run_config"]["output_dir"]) / "session")
    tl = hosting.load(session_dir)
    pricing = load_yaml(pricing_path)
    billing = load_billing(billing_path)

    # -- quality -------------------------------------------------------------------
    rows = []
    for c in assigned:
        r = results.get(c["pilot_id"])
        st = r["status"] if r else ("budget_cutoff" if budget_stop else "not_run")
        rows.append({"pilot_id": c["pilot_id"], "category": c["category"], "subtask": c["subtask"], "status": st})
    by_cat = {}
    for cat in CATEGORIES:
        cs = [x for x in rows if x["category"] == cat]
        cnt = Counter(x["status"] for x in cs)
        by_cat[cat] = {"assigned": len(cs), **{s: cnt.get(s, 0) for s in STATUS_ORDER}}
    total = {"assigned": len(rows), **{s: sum(v[s] for v in by_cat.values()) for s in STATUS_ORDER}}
    complete = (summary.get("complete") is True) and total["not_run"] == 0 and total["budget_cutoff"] == 0

    # -- cost ----------------------------------------------------------------------
    sess = session_costs(pricing, tl, billing)
    view = _run_view(tl, meta["run_id"], model_id)
    models_in_session = sorted({e.get("model") for e in tl if e["event"] == "model_launch" and e.get("model")} | {model_id})
    mcost = assign_to_model(sess, tl, model_id, models_in_session)
    if view["mine"] and len(view["wins"]) > 1:
        # several runs in the ledger: a run gets its own scoring window plus a share of the *shared* hours of the VM
        # session it ran in (hours outside every scoring window), split among that session's runs by window length
        wh = lambda w: hosting.hours_between(w[0], w[1]) or 0.0
        sessions = hosting.allocation_intervals(tl)
        mine_w = view["mine"]
        sess_iv = next((iv for iv in sessions if iv[0] <= mine_w[0] and mine_w[1] <= iv[1]), None)
        if sess_iv:
            in_sess = [w for w in view["wins"] if sess_iv[0] <= w[0] and w[1] <= sess_iv[1]]
            win_total = sum(wh(w) for w in in_sess)
            shared = max(0.0, (hosting.hours_between(*sess_iv) or 0.0) - win_total)
            mine_h = wh(mine_w)
            assigned = mine_h + (shared * mine_h / win_total if win_total else 0.0)
            alloc_h = sess["allocated_hours"] or 0.0
            frac = assigned / alloc_h if alloc_h else 0.0
            gross = sum(sess["lines_usd"].values()) * frac
            credits = sess["credits_applied_usd"] * frac
            mcost = {**mcost, "share": round(frac, 4), "model_specific_hours": round(mine_h, 4), "shared_hours_total": round(shared, 4),
                     "assigned_hours": round(assigned, 4), "assigned_gpu_hours": round(assigned * sess["gpu_count"], 4),
                     "gross_usd": round(gross, 4), "credits_applied_usd": round(credits, 4), "net_usd": round(max(0.0, gross - credits), 4),
                     "rule": "this run's scoring window plus a share of its VM session's hours outside any scoring window, split by window length"}
    # -- time lost to tooling faults: still billed, but excluded from this run's metrics -------------------------------
    sess_ivs = hosting.allocation_intervals(tl)
    mine_w = view.get("mine")
    sess_iv = next((iv for iv in sess_ivs if mine_w and iv[0] <= mine_w[0] and mine_w[1] <= iv[1]), None)
    lo, hi = (sess_iv[0], sess_iv[1]) if sess_iv else ("", (mine_w[1] if mine_w else "9"))
    prior = view.get("prior_end") or ""
    # an exclusion belongs to this run if it falls in the VM session the run ran in and after the previous run in that session ended
    ex_items = [x for x in hosting.excluded(tl) if lo <= x["ts"] <= hi and x["ts"] > prior]
    ex_ints = [(x["start"], x["end"]) for x in ex_items if x.get("start")]   # measured intervals: telemetry inside them is skipped
    ex_h = sum(x["hours"] for x in ex_items)
    ex_phase = lambda ph: sum(x["hours"] for x in ex_items if x["phase"] == ph)
    disk_rate_h = (sess["lines_usd"]["storage"] / sess["disk_hours"]) if sess.get("disk_hours") else 0.0
    ex_cost = ex_h * (sess["gpu_hourly_usd"] * sess["gpu_count"] + disk_rate_h)
    billed_gross = mcost["gross_usd"]
    mcost = {**mcost, "billed_gross_usd": billed_gross, "excluded_usd": round(ex_cost, 4), "excluded_hours": round(ex_h, 4),
             "gross_usd": round(max(0.0, billed_gross - ex_cost), 4), "assigned_hours": round(mcost["assigned_hours"] - ex_h, 4),
             "assigned_gpu_hours": round(mcost["assigned_gpu_hours"] - ex_h * sess["gpu_count"], 4)}
    alloc = allocate_cases(results, mcost, sess["gpu_hourly_usd"], sess["gpu_count"])

    # -- timing ----------------------------------------------------------------------
    def tsum(key):
        return sum((r.get("timing") or {}).get(key, 0) or 0 for r in results.values())

    case_wall = sum(sum((a.get("wall_s") or 0) for a in r.get("attempts", [])) for r in results.values())
    if view["mine"]:
        startup_h = hosting.hours_between(view["start_ts"], view["ready_ts"])
        smoke_h = hosting.hours_between(*view["smoke"]) if view["smoke"][0] else None
        scoring_h = hosting.hours_between(view["mine"][0], view["mine"][1])
    else:
        startup_h = hosting.hours_between(hosting.first(tl, "vm_allocated"), hosting.first(tl, "endpoint_ready", model_id))
        smoke_h = hosting.hours_between(hosting.first(tl, "smoke_start", model_id), hosting.last(tl, "smoke_end", model_id))
        scoring_h = hosting.hours_between(hosting.first(tl, "scoring_start", model_id), hosting.last(tl, "scoring_end", model_id))
    scoring_gross_h = scoring_h
    if startup_h is not None:
        startup_h = max(0.0, startup_h - ex_phase("verification") - ex_phase("launch"))
    if scoring_h is not None:
        scoring_h = max(0.0, scoring_h - ex_phase("scoring"))
    idle_h = hosting.idle_hours(tl)
    assigned_h = mcost["assigned_hours"]
    accounted = (startup_h or 0) + (smoke_h or 0) + case_wall / 3600 + idle_h
    time_breakdown = {
        "model_responses_h": tsum("model_s") / 3600, "tools_h": sum((r.get("agent") or {}).get("tool_wait_s", 0) for r in results.values()) / 3600,
        "builds_tests_h": sum((r.get("agent") or {}).get("build_test_wait_s", 0) for r in results.values()) / 3600,
        "grading_h": tsum("grading_s") / 3600, "runner_overhead_in_cases_h": tsum("unattributed_s") / 3600,
        "failed_or_retried_attempts_h": (case_wall - tsum("wall_s")) / 3600,
        "startup_h": startup_h, "smoke_tests_h": smoke_h, "idle_h": idle_h, "scoring_window_h": scoring_h,
        "scoring_window_gross_h": scoring_gross_h, "excluded_h": ex_h,
        "assigned_allocated_h": assigned_h,
        "unattributed_h": (assigned_h - accounted) if assigned_h else None,
    }

    # -- model loading phases and storage ---------------------------------------------
    rate_h = sess["gpu_hourly_usd"] * sess["gpu_count"]
    def paired_hours(start_ev, end_ev, **kw):
        """Sum of start->end intervals (an event pair per attempt), so a failed attempt is counted once, not merged."""
        total, open_at, any_ = 0.0, None, False
        for e in tl:
            if kw.get("model") and e.get("model") not in (None, kw["model"]):
                continue
            if e["event"] == start_ev:
                open_at = e["ts"]
            elif e["event"] == end_ev and open_at:
                total += hosting.hours_between(open_at, e["ts"]) or 0.0
                open_at, any_ = None, True
        return total if any_ else None

    ready_ts, last_launch = view.get("ready_ts"), view.get("last_launch")
    failed_launch_h = view.get("failed_launch_h")
    gv = ((hosting.hours_between(hosting.first(tl, "grader_verification_start"), hosting.last(tl, "grader_verification_end"))
           if view.get("first_run", True) else None))
    phase_hours = [
        ("Weights download (all attempts)", paired_hours("weights_download_start", "weights_download_end", model=model_id) if view.get("first_run", True) else None),
        ("vLLM start to endpoint ready (image start, weight load, KV-cache allocation, graph capture; last launch only)",
         hosting.hours_between(last_launch, ready_ts)),
        ("Earlier failed launch attempt(s), before the successful one", failed_launch_h),
        ("Smoke tests", hosting.hours_between(*view["smoke"]) if view.get("smoke") and view["smoke"][0] else None),
        ("Grader verification (first start to last end)", gv),
    ]
    phase_defs = [(n, None, None) for n, _ in phase_hours]
    phases = []
    cut = {"Earlier failed launch attempt(s), before the successful one": ex_phase("launch"),
           "Grader verification (first start to last end)": ex_phase("verification")}
    for (name, a_, b_), (_, h_) in zip(phase_defs, phase_hours):
        ex_here = min(h_ or 0.0, cut.get(name, 0.0)) if h_ is not None else 0.0
        h_adj = (h_ - ex_here) if h_ is not None else None
        phases.append({"phase": name, "hours": h_adj, "hours_billed": h_, "excluded_h": ex_here,
                       "gpu_cost_usd": (h_adj * rate_h) if h_adj is not None else None})
    from ..telemetry import storage as storage_tel

    snaps = storage_tel.load(session_dir)
    storage = ({"snapshots": snaps, "peak_used_gb": max(x["disk_used_gb"] for x in snaps), "disk_total_gb": snaps[-1]["disk_total_gb"]}
               if snaps else {"status": UNAVAILABLE, "reason": "no storage snapshots recorded (cbench storage-snapshot)"})
    cands = [session_dir / f"server_{meta['run_id']}_load.log"] + ([session_dir / f"server_{model_id}_load_first_launch.log"] if view.get("first_run", True) else []) \
        + [session_dir / f"server_{model_id}_load.log"]
    vllm_log = next((c for c in cands if c.exists()), None)
    all_lines = vllm_log.read_text().splitlines() if vllm_log else []
    vllm_load = all_lines[:25] if vllm_log else UNAVAILABLE
    startup_stages = _startup_stages(all_lines, view.get("last_launch"), view.get("ready_ts")) if vllm_log else None

    # -- latency -------------------------------------------------------------------
    all_calls = [c for atts in attempts.values() for a in atts for c in ((a.get("output") or {}).get("calls") or [])]
    ttft = [c["ttft_s"] for c in all_calls if isinstance(c.get("ttft_s"), (int, float))]
    lat = [c["latency_s"] for c in all_calls if isinstance(c.get("latency_s"), (int, float))]
    tps = [c["generation_tps"] for c in all_calls if isinstance(c.get("generation_tps"), (int, float))]
    latency = {"ttft_s": {"median": median(ttft), "p95": percentile(ttft, 95), "n": len(ttft)} if ttft else UNAVAILABLE,
               "request_latency_s": {"median": median(lat), "p95": percentile(lat, 95), "n": len(lat)},
               "generation_tps": {"median": median(tps), "n": len(tps)} if tps else UNAVAILABLE}
    walls = {pid: (r.get("timing") or {}).get("wall_s") for pid, r in results.items()}
    per_cat_wall = {}
    for cat in CATEGORIES:
        w = [walls[p] for p, r in results.items() if r["category"] == cat and walls.get(p) is not None]
        per_cat_wall[cat] = {"median_s": median(w), "p95_s": percentile(w, 95), "n": len(w), "total_s": sum(w)}
    case_walls = {pid: {"category": r["category"], "subtask": r.get("subtask"), "status": r["status"],
                        "wall_s": sum((a.get("wall_s") or 0) for a in r.get("attempts", [])) or (r.get("timing") or {}).get("wall_s") or 0,
                        "model_s": (r.get("timing") or {}).get("model_s") or 0}
                  for pid, r in results.items()}
    slowest = sorted(results.values(), key=lambda r: -(r.get("timing") or {}).get("wall_s", 0))[:5]
    priciest = sorted(alloc["direct_by_case_usd"].items(), key=lambda kv: -kv[1])[:5]

    # -- usage / gpu -----------------------------------------------------------------
    def usum(key):
        vals = [(r.get("usage") or {}).get(key) for r in results.values()]
        ints = [v for v in vals if isinstance(v, int)]
        return sum(ints) if ints and len(ints) == len(vals) else (UNAVAILABLE if not ints else {"partial_sum": sum(ints), "cases_reporting": len(ints)})

    usage = {k: usum(k) for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_prompt_tokens")}
    usage.update({"model_calls": sum((r.get("usage") or {}).get("model_calls", 0) for r in results.values()),
                  "tool_calls": sum((r.get("agent") or {}).get("tool_calls", 0) for r in results.values()),
                  "tool_errors": sum((r.get("agent") or {}).get("tool_errors", 0) for r in results.values()),
                  "invalid_tool_calls": sum((r.get("agent") or {}).get("invalid_tool_calls", 0) for r in results.values()),
                  "file_edits": sum((r.get("agent") or {}).get("file_edits", 0) for r in results.values()),
                  "builds_or_test_runs": sum((r.get("agent") or {}).get("builds_or_test_runs", 0) for r in results.values()),
                  "agent_turns": sum((r.get("agent") or {}).get("turns", 0) for r in results.values()),
                  "length_truncations": sum((r.get("usage") or {}).get("length_truncations", 0) for r in results.values()),
                  "infra_retries": sum(r.get("infra_retries", 0) for r in results.values())})
    if usage["reasoning_tokens"] == UNAVAILABLE:
        rc = sum((r.get("usage") or {}).get("reasoning_chars", 0) for r in results.values())
        usage["reasoning_tokens_note"] = (f"server did not report reasoning tokens; {rc:,} reasoning characters were streamed"
                                          if rc else "no reasoning output observed")
    gpu = gpu_tel.summarize(run_dir / "telemetry" / "gpu.csv", exclude=ex_ints)
    tstat = load_json(run_dir / "telemetry" / "telemetry_status.json") if (run_dir / "telemetry" / "telemetry_status.json").exists() else []
    hits = [(r.get("telemetry") or {}).get("vllm", {}) for r in results.values()]
    h_hits = sum(x.get("prefix_cache_hits") for x in hits if isinstance(x.get("prefix_cache_hits"), (int, float)))
    h_q = sum(x.get("prefix_cache_queries") for x in hits if isinstance(x.get("prefix_cache_queries"), (int, float)))
    caching = {"prefix_cache_hits": h_hits if h_q else UNAVAILABLE, "prefix_cache_queries": h_q if h_q else UNAVAILABLE,
               "prefix_cache_hit_rate": round(h_hits / h_q, 4) if h_q else UNAVAILABLE}

    # -- budget ---------------------------------------------------------------------
    target = budget_target if budget_target is not None else float(pricing["budget"]["pilot_target_usd"])
    remaining = target - sess["gross_usd"]

    report = {
        "generated_at": now_iso(), "mock": mock, "banner": MOCK_BANNER if mock else None, "run_id": meta["run_id"],
        "model": meta["model"], "manifest": {"name": manifest.get("name"), "sha256": manifest.get("manifest_sha256"),
                                             "freeze_status": manifest.get("freeze_status")},
        "complete": complete, "stop_reason": summary.get("stop_reason") or ("budget_cutoff" if budget_stop else None),
        "quality": {"overall": total, "by_category": by_cat, "cases": rows,
                    "pass_rate_assigned": total["pass"] / total["assigned"] if total["assigned"] else None},
        "cost": {"session": sess, "model": mcost, "allocation": alloc, "pricing_file": str(pricing_path),
                 "billing_file": str(billing_path) if billing else None},
        "extra": extra_metrics(run_dir, results, attempts, tl, model_id, view, ex_ints),
        "time": time_breakdown, "load_phases": phases, "storage": storage, "vllm_load_log": vllm_load, "startup_stages": startup_stages, "latency": latency, "per_category_wall": per_cat_wall, "case_walls": case_walls,
        "slowest_cases": [{"pilot_id": r["pilot_id"], "wall_s": (r.get("timing") or {}).get("wall_s"), "status": r["status"],
                           "explanation": explain_case(r, (attempts.get(r["pilot_id"]) or [None])[-1])} for r in slowest],
        "most_expensive_cases": [{"pilot_id": p, "direct_usd": round(v, 4), "status": results[p]["status"],
                                  "explanation": explain_case(results[p], None)} for p, v in priciest],
        "examples": _examples(results, attempts), "usage": usage, "gpu": gpu, "telemetry_status": tstat, "caching": caching,
        "budget": {"pilot_target_usd": target, "gross_spent_usd": sess["gross_usd"], "remaining_target_usd": remaining,
                   "credits_balance_usd": pricing["credits"]["promo_balance_usd"]},
        "excluded": {"hours": ex_h, "cost_usd": ex_cost, "items": ex_items},
        "pending_manual": [x["pilot_id"] for x in rows if x["status"] == "pending_manual"],
        "provisional_manual": _provisional(results),
    }
    from ..forecast.estimator import project_main_benchmark

    report["projection_432"] = project_main_benchmark(report, pricing)
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(out_dir / "report.json", report)
    atomic_write_text(out_dir / "report.md", render(report))
    return report


def render(r: dict) -> str:
    q, c, t = r["quality"], r["cost"], r["time"]
    L = []
    if r["mock"]:
        L += [f"> **{r['banner']}**", ""]
    m = r["model"]
    L += [f"# {m.get('display_name', m['id'])} — pilot report", "",
          f"Run `{r['run_id']}` · model revision `{m.get('revision')}` · manifest `{r['manifest']['name']}` "
          f"({r['manifest']['freeze_status']}) · generated {r['generated_at']}", ""]
    if not r["complete"]:
        L += [f"**INCOMPLETE RUN** — stop reason: `{r['stop_reason']}`. Unrun cases count as not passed below.", ""]
    ov = q["overall"]
    L += ["## Headline", "",
          f"- **Passed {ov['pass']} of {ov['assigned']} assigned cases** on the first valid attempt"
          + (f" ({ov['pending_manual']} still pending manual grading — counted as not passed until graded)." if ov["pending_manual"] else "."),
          f"- Allocated time for this model: **{_f(c['model']['assigned_hours'], 2)} h**, GPU-hours {_f(c['model']['assigned_gpu_hours'], 2)}.",
          (f"- Billed gross {_usd(c['model']['billed_gross_usd'])}, of which **{_usd(c['model']['excluded_usd'])} ({c['model']['excluded_hours']:.2f} h) was lost to tooling faults "
           f"and is excluded** from the benchmark figures below (see 'Time lost to tooling faults').") if c["model"].get("excluded_hours") else "- No time lost to tooling faults in this run.",
          f"- Benchmark cost (billed minus excluded) **{_usd(c['model']['gross_usd'])}**, credits applied {_usd(c['model']['credits_applied_usd'])}, "
          f"net cash **{_usd(c['model']['net_usd'])}**.",
          f"- Cost per successful task: gross **{_usd(c['allocation']['cost_per_success_usd'])}**, net {_usd(c['allocation']['net_cost_per_success_usd'])}"
          + (" (no passes, so it is undefined)" if not c["allocation"]["passes"] else "") + ".", ""]
    if c["session"]["placeholder_rates"]:
        L += [f"> Rates still marked placeholder: {', '.join(c['session']['placeholder_rates'])}. Dollar figures are estimates until "
              "the live quote / bill is entered.", ""]
    L += ["## Results by category", "", "| Category | Assigned | Passed | Model fail | Timeout | Context limit | Unsupported | Infra | Pending | Not run |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for cat, v in q["by_category"].items():
        L.append(f"| {CATEGORIES[cat]} | {v['assigned']} | **{v['pass']}** | {v['fail_model']} | {v['timeout']} | {v['context_limit']} | "
                 f"{v['unsupported']} | {v['infra_failure']} | {v['pending_manual']} | {v['not_run'] + v['budget_cutoff']} |")
    L.append(f"| **Total** | {ov['assigned']} | **{ov['pass']}** | {ov['fail_model']} | {ov['timeout']} | {ov['context_limit']} | "
             f"{ov['unsupported']} | {ov['infra_failure']} | {ov['pending_manual']} | {ov['not_run'] + ov['budget_cutoff']} |")
    L += ["", "Unsupported cases count as unsuccessful. Infrastructure failures keep their full cost.", "",
          "## Cost by category", "", "| Category | Direct (case time) | Shared overhead | Total | Passes | Cost per success |", "|---|---|---|---|---|---|"]
    for cat, v in c["allocation"]["by_category"].items():
        L.append(f"| {CATEGORIES[cat]} | {_usd(v['direct_usd'])} | {_usd(v['overhead_usd'])} | {_usd(v['total_usd'])} | {v['passes']} | {_usd(v['cost_per_success_usd'])} |")
    L += ["", f"Overhead rule: {c['allocation']['overhead_rule']}. Model share of the session: {c['model']['rule']}.",
          f"Session lines (USD): " + ", ".join(f"{k} {v:,.2f}" for k, v in c["session"]["lines_usd"].items())
          + f"; basis: {c['session']['basis']}; disk hours basis: {c['session']['disk_basis']}.", "",
          "## Time excluded from this run's metrics (billed, but not counted)", ""]
    ex = r.get("excluded") or {}
    if ex.get("items"):
        L += ["| When (UTC) | Phase | Hours | Basis | What happened |", "|---|---|---|---|---|"]
        L += [f"| {x['ts'][11:19]} | {x['phase']} | {x['hours']:.2f} | {x['kind']} | {x['reason']} |" for x in ex["items"]]
        L += ["", f"Total {ex['hours']:.2f} h, about {_usd(ex['cost_usd'])} (GPU plus disk). These hours are in the bill but not in this run's startup, runtime, idle or cost-per-success figures. Tooling faults are mistakes in our own scripts; 'post_run' is time spent waiting for the VM to be stopped after the results were already copied.", ""]
    else:
        L += ["None.", ""]
    L += ["## Where the time went", "", "| Component | Hours |", "|---|---|"]
    for k, label in [("model_responses_h", "Model responses (sum of request latency)"), ("tools_h", "Agent tools"),
                     ("builds_tests_h", "Builds / test runs inside agent loops"), ("grading_h", "Grading (tests, harnesses)"),
                     ("runner_overhead_in_cases_h", "Runner overhead inside cases"), ("failed_or_retried_attempts_h", "Failed / retried attempts"),
                     ("startup_h", "Startup: VM allocated → endpoint ready"), ("smoke_tests_h", "Smoke tests"), ("idle_h", "Marked idle"),
                     ("unattributed_h", "**Unattributed** (allocated time not covered above)"), ("assigned_allocated_h", "**Allocated to this model**")]:
        L.append(f"| {label} | {_f(t.get(k), 3)} |")
    lat = r["latency"]
    L += ["", "## Speed", "",
          f"- Time to first token: " + (f"median {_f(lat['ttft_s']['median'], 2)} s, p95 {_f(lat['ttft_s']['p95'], 2)} s (n={lat['ttft_s']['n']} calls)"
                                        if isinstance(lat["ttft_s"], dict) else "unavailable"),
          f"- Request latency: median {_f(lat['request_latency_s']['median'], 2)} s, p95 {_f(lat['request_latency_s']['p95'], 2)} s (n={lat['request_latency_s']['n']})",
          f"- Generation throughput: " + (f"median {_f(lat['generation_tps']['median'], 1)} tokens/s (n={lat['generation_tps']['n']})"
                                          if isinstance(lat["generation_tps"], dict) else "unavailable (server did not report usage)"),
          "- p95 values come from small samples (10 cases per category); see the slowest cases below.", "",
          "| Category | Median case wall (s) | p95 (s) | n |", "|---|---|---|---|"]
    for cat, v in r["per_category_wall"].items():
        L.append(f"| {CATEGORIES[cat]} | {_f(v['median_s'], 1)} | {_f(v['p95_s'], 1)} | {v['n']} |")
    L += ["", "### Slowest cases", ""]
    for s in r["slowest_cases"]:
        L.append(f"- **{s['pilot_id']}** {_f(s['wall_s'], 1)} s ({s['status']}): {s['explanation']}")
    L += ["", "### Most expensive cases (direct GPU time)", ""]
    for s in r["most_expensive_cases"]:
        L.append(f"- **{s['pilot_id']}** {_usd(s['direct_usd'])} ({s['status']}): {s['explanation']}")
    L += ["", "## Examples from the logs", ""]
    names = {"reasoning_or_answer_errors": "Wrong answers / reasoning errors", "invalid_tool_use": "Invalid tool use",
             "timeouts_limits_loops": "Timeouts, context limits and loops", "test_failures": "Test failures",
             "successful_recovery": "Successful recovery"}
    for k, label in names.items():
        items = r["examples"].get(k) or []
        L.append(f"**{label}:** " + ("none observed." if not items else ""))
        for it in items:
            L.append(f"- {it}")
        L.append("")
    u = r["usage"]
    L += ["## Usage", "", f"- Model calls {u['model_calls']}, agent turns {u['agent_turns']}, tool calls {u['tool_calls']} "
          f"(errors {u['tool_errors']}, invalid {u['invalid_tool_calls']}), file edits {u['file_edits']}, builds/test runs {u['builds_or_test_runs']}.",
          f"- Tokens: input {u['prompt_tokens']}, output {u['completion_tokens']}, reasoning {u['reasoning_tokens']}"
          + (f" ({u['reasoning_tokens_note']})" if u.get("reasoning_tokens_note") else "") + f", cached prompt {u['cached_prompt_tokens']}.",
          f"- Responses cut at the output limit: {u['length_truncations']}. Infrastructure retries: {u['infra_retries']}.", "",
          "## Model loading and storage", "",
          "| Phase | Hours | GPU cost |", "|---|---|---|"]
    for ph in r["load_phases"]:
        L.append(f"| {ph['phase']} | {_f(ph['hours'], 3)} | {_usd(ph['gpu_cost_usd']) if ph['gpu_cost_usd'] is not None else 'unavailable'} |")
    st = r["storage"]
    if st.get("snapshots"):
        L += ["", "| Stage | Disk used (GB) | Free (GB) | Weights (GB) | Docker images (GB) |", "|---|---|---|---|---|"]
        for x in st["snapshots"]:
            L.append(f"| {x['label']} | {x['disk_used_gb']} | {x['disk_free_gb']} | {x['dirs_gb'].get('weights')} | "
                     f"{(x['docker'].get('Images') or {}).get('size', 'n/a') if isinstance(x['docker'], dict) else 'unavailable'} |")
        L.append(f"\nPeak disk use {st['peak_used_gb']} GB of {st['disk_total_gb']} GB.")
    else:
        L.append(f"\nStorage usage: unavailable ({st.get('reason')}).")
    if r.get("startup_stages"):
        L += ["", "vLLM startup stages (from the server log's timestamps):", "", "| Stage | Seconds |", "|---|---|"]
        L += [f"| {x['stage']} | {x['seconds']} |" for x in r["startup_stages"]]
    if isinstance(r["vllm_load_log"], list):
        L += ["", "vLLM load log (excerpt):", "", "```"] + r["vllm_load_log"] + ["```"]
    ex = r.get("extra") or {}
    if ex:
        lat = ex["latency_distribution"]
        L += ["", "## Additional metrics (from raw per-call records and telemetry)", "", "| Metric | n | mean | p50 | p95 | p99 | max |", "|---|---|---|---|---|---|---|"]
        for k, lab in (("request_latency_s", "Request latency (s)"), ("ttft_s", "TTFT (s)"), ("generation_tps", "Generation tokens/s")):
            x = lat[k]
            if isinstance(x, dict):
                L.append(f"| {lab} | {x['n']} | {_f(x['mean'], 3)} | {_f(x['p50'], 3)} | {_f(x['p95'], 3)} | {x['p99'] if isinstance(x['p99'], str) else _f(x['p99'], 3)} | {_f(x['max'], 3)} |")
        L += ["", "| Category | Cases | Avg input tokens/case | Avg output tokens/case | Reasoning tokens | Tokens per successful task |", "|---|---|---|---|---|---|"]
        for cat, d in ex["tokens_by_category"].items():
            L.append(f"| {CATEGORIES.get(cat, cat)} | {d['cases']} | {d['avg_input_per_case']:,.0f} | {d['avg_output_per_case']:,.0f} | {d['reasoning_tokens']:,} | "
                     f"{_f(d['tokens_per_successful_task'], 0) if d['tokens_per_successful_task'] is not None else 'undefined (0 passes)'} |")
        L += ["", "Highest context use per case (largest prompt vs the case's context limit): " + ", ".join(
            f"{c['pilot_id']} {c['max_prompt_tokens']:,}/{c['context_limit']:,} ({c['utilisation']:.0%})" for c in ex["context_utilisation_top"]), ""]
        gx, vx = ex["gpu_extra"], ex["vllm_server"]
        if isinstance(gx, dict):
            L.append(f"- GPU temperature: mean {_f(gx['temperature_c']['mean'], 1)} C, max {_f(gx['temperature_c']['max'], 0)} C; power: mean {_f(gx['power_w']['mean'], 0)} W, max {_f(gx['power_w']['max'], 0)} W.")
        if isinstance(vx, dict):
            kv = vx["kv_cache_usage"]
            L.append(f"- KV-cache usage: mean {_f(kv['mean'] * 100, 1)}%, peak {_f(kv['max'] * 100, 1)}%; max running requests {vx['requests_running_max']:.0f}, max waiting {vx['requests_waiting_max']:.0f}; server queue time mean {_f(vx['server_queue_time_mean_s'], 4)} s.")
        L.append(f"- Cold start (first launch to endpoint ready): {_f(ex['first_launch_to_ready_s'], 0)} s; warm restart: {_f(ex['warm_restart_s'], 0)} s.")
        L.append(f"- Host CPU/RAM utilisation: {ex['system_cpu_ram']['status']} ({ex['system_cpu_ram']['reason']}).")
    L += ["", "## GPU and caching", "",
          f"- GPU: " + (f"mean utilisation {r['gpu']['util_mean_pct']}%, peak {r['gpu']['util_peak_pct']}%, peak memory {r['gpu']['mem_peak_mib']:,.0f} MiB "
                        f"({r['gpu']['samples']} samples)" if r["gpu"].get("status") == "measured" else f"unavailable — {r['gpu'].get('reason')}"),
          f"- Prefix cache: hit rate {r['caching']['prefix_cache_hit_rate']} (hits {r['caching']['prefix_cache_hits']}, queries {r['caching']['prefix_cache_queries']}).",
          f"- Telemetry status: {r['telemetry_status']}", ""]
    p = r["projection_432"]
    L += ["## Projection: this model on the 432-case main benchmark", "", p["method"], "",
          "| Category | Cases | Scaled hours (low / base / high) |", "|---|---|---|"]
    for cat, v in p["by_category"].items():
        L.append(f"| {CATEGORIES.get(cat, cat)} | {v['cases']} | {_f(v['hours']['low'], 1)} / {_f(v['hours']['base'], 1)} / {_f(v['hours']['high'], 1)} |")
    L += ["", f"Total including startup/idle overhead once: **{_f(p['total_hours']['low'], 1)} / {_f(p['total_hours']['base'], 1)} / "
          f"{_f(p['total_hours']['high'], 1)} h**, cost **{_usd(p['total_cost_usd']['low'])} / {_usd(p['total_cost_usd']['base'])} / "
          f"{_usd(p['total_cost_usd']['high'])}** at {_usd(p['rate_usd_per_gpu_hour'])}/GPU-hour, concurrency {p['concurrency']}.", ""]
    for n in p["limitations"]:
        L.append(f"- {n}")
    b = r["budget"]
    L += ["", "## Budget", "", f"- Pilot target {_usd(b['pilot_target_usd'])}; gross spent so far {_usd(b['gross_spent_usd'])}; "
          f"**remaining {_usd(b['remaining_target_usd'])}** (credits balance before the pilot {_usd(b['credits_balance_usd'])}).",
          "- Devstral forecast: run `cbench forecast-devstral` (saved with a timestamp before any Devstral launch).", ""]
    if r["pending_manual"]:
        pm = r.get("provisional_manual") or []
        npass = sum(1 for x in pm if x["provisional_pass"])
        L += ["## Pending manual grades (provisional automatic scores)", "",
              f"{len(pm)} cases need a human grade. Automatic keyword/location pre-scores, PROVISIONAL and not counted as passes above: "
              f"**{npass}/{len(pm)} would pass**. Overall pass count including these provisional results: "
              f"{r['quality']['overall']['pass'] + npass}/{r['quality']['overall']['assigned']} (provisional).", "",
              "| Case | Kind | Provisional score | Provisional pass |", "|---|---|---|---|"]
        L += [f"| {x['pilot_id']} | {x['kind']} | {x['score']} | {'yes' if x['provisional_pass'] else 'no'} |" for x in pm]
        L += ["", "Confirm with `cbench grade-manual --run-dir <run> --list` (blinded packets, no GPU needed), then regenerate this report.", ""]
    return "\n".join(L) + "\n"
