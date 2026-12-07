"""One-page summary assembled from the generated reports (never from raw guesses).

Sections are filled only from inputs that exist; missing inputs are named as missing.
"""
from __future__ import annotations

from pathlib import Path

from .. import CATEGORIES
from ..mock import MOCK_BANNER
from ..util import REPO_ROOT, atomic_write_text, load_json, now_iso


def _usd(x):
    return "undefined" if x is None else f"${x:,.2f}"


def build(out_path: Path, qwen_report: Path | None = None, devstral_report: Path | None = None,
          comparison: Path | None = None, forecast10: Path | None = None, readiness: Path | None = None) -> str:
    load = lambda p: load_json(p) if p and Path(p).exists() else None
    q, d, c, f, rd = load(qwen_report), load(devstral_report), load(comparison), load(forecast10), load(readiness)
    mock = any((x or {}).get("mock") for x in (q, d, c))
    L = ["# Coding-model benchmark pilot — summary", "", f"Generated {now_iso()}.", ""]
    if mock:
        L += [f"> **{MOCK_BANNER}**", "> This summary shows the report format only; none of its numbers are benchmark results.", ""]
    L += ["## Status", ""]
    if rd:
        s = rd["summary"]
        L.append(f"- Manifest: {rd['manifest']['freeze_status']} ({len(rd['manifest']['open_items'])} open items). "
                 f"Datasets resolved {s['dataset_resolved']}/40, reference graders fully verified {s['reference_grader_verified']}/40 (the rest are verified in part: human-graded cases and A09/A10, which have no reference solution), "
                 f"real GPU runs {s['real_gpu_run']}/40.")
    else:
        L.append("- Readiness report missing (run `cbench readiness`).")
    for tag, r in (("Qwen3.5-9B", q), ("Devstral Small 2", d)):
        L += ["", f"## {tag}", ""]
        if not r:
            L.append("- Not run yet.")
            continue
        o, al, m = r["quality"]["overall"], r["cost"]["allocation"], r["cost"]["model"]
        L += [f"- Run {'complete' if r['complete'] else 'INCOMPLETE (' + str(r['stop_reason']) + ')'}: "
              f"**{o['pass']}/{o['assigned']} passed**; {o['fail_model']} model failures, {o['timeout'] + o['context_limit']} timeouts/limits, "
              f"{o['unsupported']} unsupported, {o['infra_failure']} infrastructure failures, {o['pending_manual']} awaiting human grading.",
              "- By category: " + "; ".join(f"{CATEGORIES[k]} {v['pass']}/{v['assigned']}" for k, v in r["quality"]["by_category"].items()),
              f"- Cost: {_usd(m['gross_usd'])} gross, {_usd(m['net_usd'])} after credits, {m['assigned_gpu_hours']:.2f} GPU-hours; "
              f"cost per success {_usd(al['cost_per_success_usd'])}.",
              f"- Median request latency {r['latency']['request_latency_s'].get('median')} s."]
        p = r.get("projection_432")
        if p:
            L.append(f"- Projected 432-case run for this model: {p['total_hours']['base']:.1f} h (range {p['total_hours']['low']:.1f}–"
                     f"{p['total_hours']['high']:.1f}), {_usd(p['total_cost_usd']['base'])} at the configured rate.")
    if c:
        p = c["paired"]
        L += ["", "## Comparison", "", f"- Both pass {p['both_pass']}, only Qwen {p['a_only']}, only Devstral {p['b_only']}, both fail "
              f"{p['both_fail']}, not comparable {p['not_comparable']}. Cost difference (Devstral − Qwen) {_usd(c['cost_difference_usd'])}.",
              "- With one attempt and 10 cases per category, small differences are not meaningful."]
    L += ["", "## Pre-pilot 10-model × 432-case forecast (superseded by the 9-model forecast below)", ""]
    if f:
        L += [f"- Workload source: {f['workload_source']}."] + [f"- {lv}: {f['total_formula'][lv]}" for lv in ("low", "base", "high")]
        unres = [m["name"] for m in f["models"] if not m["checkpoint_resolved"]]
        if unres:
            L.append(f"- Checkpoints still unresolved: {', '.join(unres)}.")
    else:
        L.append("- Forecast missing (run `cbench forecast`).")
    f9p = REPO_ROOT / "reports" / "forecast_plan" / "forecast_plan.json"
    if f9p.exists():
        g = load(f9p)
        t, sc = g["totals"], g["scope"]
        tri = lambda d: " / ".join(f"${d[k]:,.0f}" for k in ("low", "base", "high"))
        L += ["", "## 10-model cost forecast (H100 and B300 only, Nebius cash)", "",
              f"- {sc['public_all']:,} public attempts ({sc['models']} models x {sc['public_attempts_per_model']}: {sc['main_public']} cases + {sc['chains']} chains); {sc['full_all']:,} with the {sc['fresh']} fresh cases.",
              f"- Public scope, H100 at spot ($0.79) and B300 at on-demand ($9.50), low / base / high: {tri(t['public']['mixed'])}; everything on-demand: {tri(t['public']['all_on_demand'])}; B300 at the $0.99 spot floor (lower bound): {tri(t['public']['b300_spot_floor'])}.",
              f"- Full scope (434 cases per model): {tri(t['full']['mixed'])}.",
              "- Measured: Qwen3.5-9B, Devstral Small 2 and Granite's two chains; every other row is an estimate (see reports/forecast_plan/forecast_plan.md)."]
    L += ["", "## Caveats", "", "- Pilot-scale evidence (40 cases, one attempt each); not a leaderboard.",
          "- Written-answer cases (U01-U08) and the PR-review case were graded against fixed rubrics/annotations by Claude (AI-graded, notes saved), not by a human; a spot-check is advised.",
          "- Costs use the configured rates until the Nebius bill is imported (`--billing`).", ""]
    text = "\n".join(L)
    atomic_write_text(out_path, text)
    return text
