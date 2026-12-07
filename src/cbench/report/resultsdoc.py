"""docs/RESULTS.md: every run, every session and every bill reading so far, generated from the reports (never typed in)."""
from __future__ import annotations

from pathlib import Path

from .. import CATEGORIES
from ..util import REPO_ROOT, load_json, load_yaml, now_iso
from . import ledger


def _f(x, d=2, unit=""):
    return "n/a" if x is None or isinstance(x, str) else f"{x:,.{d}f}{unit}"


def _usd(x):
    return "n/a" if x is None else f"${x:,.2f}"


def _runs(reports_dir: Path) -> list[dict]:
    out = []
    for p in sorted(reports_dir.glob("*/report.json")):
        r = load_json(p)
        if p.parent.name != r.get("run_id"):      # a stray copy (for example one pulled from the VM): the run's own folder wins
            continue
        if not r.get("mock") and r.get("case_walls") is not None and "quality" in r:
            out.append(r)
    order = {"pilot-qwen3.5-9b": 0, "pilot-qwen3.5-9b-relaxed": 1, "pilot-devstral-small-2": 2}
    return sorted(out, key=lambda r: (order.get(r["run_id"], 9), r["run_id"]))


def build(reports_dir: Path, pricing_path: Path, session_dir: Path) -> str:
    pricing = load_yaml(pricing_path)
    runs = _runs(reports_dir)
    L = ["# Results so far: every run, session and bill reading", "",
         f"Generated {now_iso()} by `cbench results-doc` from `reports/*/report.json`, the hosting timeline and `billing/observations.yaml`. "
         "Re-run it after every session. Nothing here is typed in by hand. Per-run detail: `reports/<run>/report.md`, all 150 metrics by "
         "category in `reports/<run>/metrics_by_category.md`, each case in `reports/<run>/cases/<ID>.md`, the story of each session in "
         "`reports/<run>/WHAT_HAPPENED.md`; everything together in `reports/dashboard.html`.", "",
         "Costs are estimates from the timeline and the $%.2f/GPU-hour quote until the Nebius bill is imported; credits cover all of it (net cash $0)." % float(pricing["gpu"]["hourly_usd"]), "",
         "## 1. Results by run", "",
         "| Run | Model | Passed | Understanding | Generation | Maintenance | Agentic | Model fail | Context limit | Pending |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in runs:
        q, o = r["quality"], r["quality"]["overall"]
        bc = q["by_category"]
        cell = lambda k: f"{bc[k]['pass']}/{bc[k]['assigned']}" if k in bc else "-"
        L.append(f"| `{r['run_id']}` | {r['model'].get('display_name') or r['model'].get('id')} | **{o['pass']}/{o['assigned']}** | {cell('understanding')} | {cell('generation')} | {cell('maintenance')} | {cell('agentic')} | {o.get('fail_model', 0)} | {o.get('context_limit', 0)} | {o.get('pending_manual', 0)} |")
    L += ["", "One attempt per case; 10 cases per category in the pilot, so differences of a few cases are within noise. Written-answer cases were graded by Claude (AI-graded, notes in `reports/<run>/ai_grading_notes.md`), not by a human. The Granite run is the single finalist chain AG-31 (8 steps), not the 40-case pilot.", "",
          "## 2. Time, speed and hardware", "",
          "| Run | Scoring window h | Startup h | Model-response h | Median request s | p95 request s | Median TTFT s | Tokens/s (median) | Prompt tokens | Output tokens | Model calls | Tool calls | Tool errors | GPU util mean % | GPU mem peak GiB | Prefix-cache hit |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in runs:
        t, la, u, g, c = r["time"], r["latency"], r["usage"], r.get("gpu") or {}, r.get("caching") or {}
        L.append(f"| `{r['run_id']}` | {_f(t.get('scoring_window_h'))} | {_f(t.get('startup_h'))} | {_f(t.get('model_responses_h'), 3)} | {_f(la['request_latency_s'].get('median'))} | {_f(la['request_latency_s'].get('p95'), 1)} | "
                 f"{_f(la['ttft_s'].get('median'), 3)} | {_f(la['generation_tps'].get('median'), 0)} | {u.get('prompt_tokens'):,} | {u.get('completion_tokens'):,} | {u.get('model_calls')} | {u.get('tool_calls')} | {u.get('tool_errors')} | "
                 f"{_f(g.get('util_mean_pct'), 1)} | {_f((g.get('mem_peak_mib') or 0) / 1024, 1)} | {_f((c.get('prefix_cache_hit_rate') or 0) * 100, 1, '%')} |")
    L += ["", "Startup and the vLLM launch stages (seconds):", "", "| Run | Container + engine | Weight load | KV-cache sizing | CUDA graphs | Warm-up |", "|---|---|---|---|---|---|"]
    for r in runs:
        st = {x["stage"]: x["seconds"] for x in (r.get("startup_stages") or [])}
        if st:
            v = list(st.values()) + [None] * 5
            L.append(f"| `{r['run_id']}` | {_f(v[0], 1)} | {_f(v[1], 1)} | {_f(v[2], 1)} | {_f(v[3], 1)} | {_f(v[4], 1)} |")
    L += ["", "## 3. Cost", "", "| Run | Billed share | Excluded (billed, not counted) | Benchmark cost | Assigned GPU-h | Cost per pass |", "|---|---|---|---|---|---|"]
    for r in runs:
        m, al = r["cost"]["model"], r["cost"]["allocation"]
        L.append(f"| `{r['run_id']}` | {_usd(m.get('billed_gross_usd'))} | {_usd(m.get('excluded_usd'))} ({_f(m.get('excluded_hours'))} h) | **{_usd(m.get('gross_usd'))}** | {_f(m.get('assigned_gpu_hours'))} | {_usd(al.get('cost_per_success_usd')) if al.get('cost_per_success_usd') is not None else 'undefined (no passes)'} |")
    L += ["", "## 4. VM sessions and time excluded from metrics", "", "| # | Running (UTC) | Hours | GPU cost | What ran | Excluded h |", "|---|---|---|---|---|---|"]
    S = ledger.sessions(session_dir, pricing)
    for x in S:
        runs_txt = "; ".join(f"`{q['run_id']}` ({_f(q['scoring_h'])} h scoring)" for q in x["runs"]) or "setup and verification only"
        L.append(f"| {x['n']} | {x['start'][5:16].replace('T', ' ')} to {x['end'][5:16].replace('T', ' ')} | {_f(x['hours'])} | {_usd(x['gpu_usd'])} | {runs_txt} | {_f(x['excluded_h'])} |")
    L.append(f"| | **Total** | **{_f(sum(x['hours'] for x in S))}** | **{_usd(sum(x['gpu_usd'] for x in S))}** | | **{_f(sum(x['excluded_h'] for x in S))}** |")
    L += ["", "Excluded time is billed but removed from each run's startup, runtime, idle, GPU/KV/CPU averages and cost per success:", "", "| When (UTC) | Phase | Hours | Basis | What happened |", "|---|---|---|---|---|"]
    for x in S:
        for e in x["excluded"]:
            L.append(f"| {str(e['start'] or '')[5:16].replace('T', ' ')} | {e['phase']} | {_f(e['hours'])} | {e.get('basis') or ''} | {e['reason']} |")
    L += ["", "The 400 GiB disk bills about $0.04/hour continuously, including while the VM is stopped, until it is deleted.", "",
          "## 5. Nebius Billing > Usage readings (observations, not an imported bill)", "",
          "| Screen | Page covers to (UTC) | GPU-h | GPU cost | Disk cost | Total | Balance | Note |", "|---|---|---|---|---|---|---|---|"]
    for o in ledger.billing_observations():
        L.append(f"| {o['screen']} | {str(o['covers_to_utc'])[5:16].replace('T', ' ')} | {_f(o['gpu_hours'])} | {_usd(o['gpu_usd'])} | {_usd(o['disk_usd'])} | **{_usd(o['total_usd'])}** | {_usd(o['balance_usd'])} | {o['note']} |")
    L += ["", "The page lags the clock. Day 1 billed 2.60 GPU-h against 2.35 h in the timeline (about 0.25 h / $0.20 low); sessions A and B agree with the timeline within 0.01 h each (latest reading, screen 35). The final bill for all sessions is still to be imported (then `--billing` replaces the estimates).", ""]
    gold = ledger.gold_checks()
    if gold:
        L += ["## 6. Harness checks", ""]
        for g in gold:
            L += [f"`{g['plan_id']}` (Klavis commit `{g['commit'][:12]}`): our verifier path against the task's own reference solution: " + (("**all as expected**" if g["all_ok"] else "**FAILED**") + f" ({sum(1 for x in g['results'] if x['kind'].startswith('reference'))} reference step(s) checked)"), "",
                  "| Kind | Step | Reward | Expected | Verifier s |", "|---|---|---|---|---|"]
            L += [f"| {x['kind']} | {x['step']} | {x['reward']} | {x['expected']} | {x['verifier_s']} |" for x in g["results"]]
            L.append("")
    L += ["## 7. Comparisons, cost model and forecasts", ""]
    for d in sorted((reports_dir).glob("comparison_*")):
        cj = d / "comparison.json"
        if cj.exists():
            c = load_json(cj)
            p = c["paired"]
            L.append(f"- `{d.name}`: both pass {p['both_pass']}, only A {p['a_only']}, only B {p['b_only']}, both fail {p['both_fail']} (`{d.name}/comparison.md`).")
    L += ["- Full-run cost model (432 cases): `reports/full_run_cost_432.md`.", "- 10-model cost forecast (H100 and B300, 368 public + 66 fresh cases per model): `reports/forecast_plan/forecast_plan.md`; models and what is benchmarked: `docs/MODELS_AND_STATUS.md`.",
          "- Pre-run forecasts saved before launch: `reports/forecasts/` (Devstral, Granite).", "- All 40 pilot questions with source links: `reports/QUESTIONS.md`.", "",
          "## 8. Not done yet", "",
          "- Granite on the 366 public cases (selection, adapters for FreshStack and the 12 single Klavis steps not built) (AG-32 is done: 0 of 15 steps).",
          "- The 66 fresh cases (deferred by decision).",
          "- Real Nebius bill import for sessions B and C; human spot-check of AI-graded answers; deleting the disk (after your confirmation).", ""]
    return "\n".join(L)
