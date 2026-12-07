"""cbench command line. Every command works offline except where it says it downloads.

Run `cbench <command> --help` for options.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .config import load_model_config, load_run_config
from .util import REPO_ROOT, load_json, load_yaml, now_iso

PRICING = REPO_ROOT / "configs" / "pricing.nebius.yaml"


def _cfg(a) -> dict:
    ov = {}
    if getattr(a, "endpoint", None):
        ov["endpoint"] = {"base_url": a.endpoint}
    if getattr(a, "output_dir", None):
        ov["output_dir"] = a.output_dir
    if getattr(a, "concurrency", None):
        ov["concurrency"] = a.concurrency
    if getattr(a, "spend_limit", None) is not None:
        ov["budget"] = {"run_spend_limit_usd": a.spend_limit}
    cfg = load_run_config(getattr(a, "config", None), getattr(a, "extra_config", None), ov)
    for k in ("context_tokens", "max_output_tokens", "time_limit_s"):
        v = getattr(a, k, None)
        if v is not None:
            cfg.setdefault("limits", {})[k] = v
    return cfg


def _session(a, cfg) -> Path:
    return Path(getattr(a, "session_dir", None) or Path(cfg["output_dir"]) / "session")


def _print(obj):
    print(json.dumps(obj, indent=2, default=str))


# -- manifest -----------------------------------------------------------------------------
def cmd_resolve(a):
    from .manifest.resolve import resolve, write_issues

    resolve(prepare=not a.no_prepare, only=a.only)
    write_issues()


def cmd_freeze(a):
    from .manifest.resolve import freeze

    m = freeze(_cfg(a), final=a.final)
    for x in m["open_items"]:
        print(f"  open: {x}")


def cmd_verify_manifest(a):
    from .manifest.resolve import verify

    r = verify(Path(a.manifest) if a.manifest else None)
    ok = (r["manifest_hash_ok"] and r["distinct_ids"] == 40 and r["ten_per_category"]
          and not r["missing_inputs"] and not r["input_hash_mismatch"])
    _print(r)
    print(f"[verify-manifest] {'OK' if ok else 'FAILED'} ({r['freeze_status']})")
    sys.exit(0 if ok else 1)


def cmd_issues(a):
    from .manifest.resolve import write_issues

    write_issues()


def cmd_check_context(a):
    from .manifest.context import check

    check(a.models, _cfg(a))


def cmd_prepare_images(a):
    from .images import prepare

    _print(prepare(_cfg(a), include_x86=True if a.x86 else None))


def cmd_verify_graders(a):
    from .verify_graders import run

    res = run(_cfg(a), only=a.only)
    bad = [p for p, r in res["cases"].items() if r["status"] in ("failed", "error")]
    print(f"[verify] failed/error: {bad or 'none'}")
    sys.exit(1 if bad and a.strict else 0)


def cmd_review_rubrics(a):
    """Writes reports/rubric_review.md: for each U case, the task, the reference answer and the rubric side by side."""
    import json as _json

    from .util import atomic_write_text

    cfg = _cfg(a)
    man = load_json(cfg["manifest"])
    L = ["# Rubric review", "", "For each case: the task the model gets, the dataset reference answer (hidden from the model), and the rubric a "
         "human grader will apply. Approve with `cbench approve-rubrics --by <your name>` once you agree.", "",
         "Scoring: score = weighted share of items met, minus 0.1 per unsupported/incorrect claim (max 3). Pass at the threshold.", ""]
    for c in man["cases"]:
        if c["grader"] != "rubric_v1":
            continue
        pid = c["pilot_id"]
        vis = load_json(Path(cfg["cases_dir"]) / pid / "visible.json")["prompt"]
        hid = load_json(Path(cfg["hidden_dir"]) / pid / "hidden.json")
        rb = load_yaml(REPO_ROOT / "rubrics" / f"{pid}.yaml")
        task = vis.get("question") or vis.get("task") or vis.get("diff") or _json.dumps(vis)
        L += [f"## {pid} - {c['subtask']} ({rb.get('status')}, pass at {rb['pass_threshold']})", "",
              f"**Task** (first 1,200 chars):", "", "```", str(task)[:1200], "```", "",
              "**Reference answer:**", "", "```", str(hid.get("reference", ""))[:2500], "```", "", "**Rubric items:**", ""]
        L += [f"- [{it['id']}] weight {it.get('weight', 1)} ({it['kind']}): {it['text']}" for it in rb["items"]]
        L.append("")
    out = REPO_ROOT / "reports" / "rubric_review.md"
    atomic_write_text(out, "\n".join(L))
    print(f"[rubrics] {out}")


def cmd_approve_rubrics(a):
    import re as _re

    if not a.by.strip():
        sys.exit("--by <your name> is required: approval must be a person's decision")
    n = 0
    for p in sorted((REPO_ROOT / "rubrics").glob("U*.yaml")):
        t = p.read_text()
        t2 = _re.sub(r"^status:\s*\w+", "status: approved", t, count=1, flags=_re.M)
        if t2 != t:
            p.write_text(t2)
            n += 1
    dp = REPO_ROOT / "manifest" / "decisions.yaml"
    d = dp.read_text()
    d = _re.sub(r"^rubrics_approved_by:.*$", f"rubrics_approved_by: \"{a.by}\"   # approved {now_iso()}", d, flags=_re.M)
    dp.write_text(d)
    print(f"[rubrics] marked {n} rubrics approved by {a.by}. Now: cbench freeze --final")


# -- mock -----------------------------------------------------------------------------------
def cmd_mock_server(a):
    from .mock_server import main

    main(a.rest)


MOCK_DIR = REPO_ROOT / "results" / "_mock_fixtures"


def mock_cfg(fixtures: dict, base_url: str, output_dir: Path) -> dict:
    cfg = load_run_config(REPO_ROOT / "configs" / "run.default.yaml", REPO_ROOT / "configs" / "run.mock.yaml")
    cfg.update({"manifest": fixtures["manifest"], "cases_dir": fixtures["cases_dir"], "hidden_dir": fixtures["hidden_dir"],
                "rubrics_dir": fixtures["rubrics_dir"], "output_dir": str(output_dir)})
    cfg["endpoint"] = {**cfg["endpoint"], "base_url": base_url}
    return cfg


def mock_model() -> dict:
    return load_model_config(REPO_ROOT / "configs" / "models" / "mock.yaml")


def run_mock_pilot(output_dir: Path, run_id: str, stop_after: int | None = None, report_dir: Path | None = None,
                   log_requests: Path | None = None, sandbox: str | None = None, case_timeout_s: int = 20) -> dict:
    """Builds fixtures, starts the in-process MOCK endpoint, runs smoke tests + the 40-case mock
    pilot with a synthetic hosting timeline, and (optionally) writes the MOCK sample reports."""
    from . import mock
    from .mock_server import load_scripts, start_in_thread
    from .runner import Runner
    from .smoke import run_smoke
    from .client import ChatClient
    from .telemetry import hosting

    fx = mock.build(output_dir / "_fixtures", timeout_case_s=case_timeout_s)
    httpd, url = start_in_thread(load_scripts([fx["scripts"]]), str(log_requests) if log_requests else None)
    try:
        cfg = mock_cfg(fx, url, output_dir)
        if sandbox:
            cfg["sandbox"]["kind"] = sandbox
        model = mock_model()
        session = output_dir / "session"
        tl = hosting.load(session)
        if not hosting.first(tl, "vm_allocated"):
            hosting.mark(session, "vm_allocated", note="MOCK timeline")
            hosting.mark(session, "model_launch", model=model["id"])
            hosting.mark(session, "endpoint_ready", model=model["id"])
            smoke = run_smoke(ChatClient(url, model["served_model_name"]), model, session)
            if not smoke["ok"]:
                raise RuntimeError(f"mock smoke failed: {smoke}")
        filt = None
        if stop_after is not None:
            filt = [c["pilot_id"] for c in load_json(fx["manifest"])["cases"]][:stop_after]
        r = Runner(cfg, model, run_id, session_dir=session, pricing=load_yaml(PRICING), case_filter=filt, mock=True)
        summary = r.run()
        if report_dir and stop_after is None:
            hosting.mark(session, "model_stopped", model=model["id"])
            hosting.mark(session, "vm_released", note="MOCK timeline")
            hosting.mark(session, "disk_deleted", note="MOCK timeline")
            from .report import model_report

            model_report.build(output_dir / run_id, PRICING, report_dir, session_dir=session)
        return summary
    finally:
        httpd.shutdown()


def cmd_mock_run(a):
    out = Path(a.output_dir or REPO_ROOT / "results" / f"mock-{time.strftime('%Y%m%d-%H%M%S')}")
    rep = Path(a.report_dir) if a.report_dir else REPO_ROOT / "reports" / "sample_MOCK"
    s = run_mock_pilot(out, a.run_id, report_dir=rep, sandbox=a.sandbox)
    _print(s)
    if a.with_samples:
        _mock_samples(out, rep)
    print(f"[mock] MOCK reports in {rep} — NOT benchmark results")


def _mock_samples(out: Path, rep: Path):
    """Sample forecast/compare/summary/readiness outputs from the mock run (all MOCK-bannered)."""
    from .forecast.estimator import forecast_models10, render_models10
    from .report import compare, summary
    from .util import atomic_write_json, atomic_write_text

    q = load_json(rep / "report.json")
    f = forecast_models10(q, load_yaml(PRICING))
    f["mock"] = True
    atomic_write_json(rep / "forecast10.json", f)
    atomic_write_text(rep / "forecast10.md", f"> **MOCK — workload from the mock run, not measured.**\n\n" + render_models10(f))
    compare.build(rep / "report.json", rep / "report.json", rep / "compare_self")
    summary.build(rep / "summary.md", qwen_report=rep / "report.json", comparison=rep / "compare_self" / "comparison.json",
                  forecast10=rep / "forecast10.json")


# -- real endpoint --------------------------------------------------------------------------
def cmd_smoke(a):
    from .client import ChatClient
    from .config import api_key
    from .smoke import run_smoke

    cfg = _cfg(a)
    model = load_model_config(a.model)
    res = run_smoke(ChatClient(cfg["endpoint"]["base_url"], model.get("served_model_name", model["id"]), api_key(cfg)),
                    model, _session(a, cfg))
    print(f"plain request: {'OK' if res['plain']['ok'] else 'FAILED'}; tool round trip: {'OK' if res['tool_round_trip']['ok'] else 'FAILED'}")
    print(f"saved {res['saved_to']} (unscored)")
    sys.exit(0 if res["ok"] else 1)


def cmd_run(a):
    from .runner import Runner, load_manifest

    cfg = _cfg(a)
    man = load_manifest(cfg["manifest"])
    if man.get("mock"):
        sys.exit("refusing: this is the MOCK manifest; use `cbench mock-run`")
    if man.get("freeze_status") != "final" and not a.allow_provisional:
        sys.exit(f"refusing: manifest is {man.get('freeze_status')} with {len(man.get('open_items', []))} open items "
                 "(resolve them and `cbench freeze --final`, or pass --allow-provisional for a non-final run)")
    model = load_model_config(a.model)
    run_id = a.run_id or f"{model['id']}-{time.strftime('%Y%m%d-%H%M%S')}"
    print(f"[run] {run_id} -> {Path(cfg['output_dir']) / run_id}", flush=True)
    r = Runner(cfg, model, run_id, session_dir=_session(a, cfg), pricing=load_yaml(a.pricing or PRICING),
               case_filter=a.only, mock=False)
    _print(r.run())


def cmd_status(a):
    from collections import Counter

    from .store import RunStore

    st = RunStore(a.run_dir)
    res = st.all_results()
    meta = st.load_meta() or {}
    man = load_json(meta["manifest_path"]) if meta.get("manifest_path") else {"cases": []}
    ids = [c["pilot_id"] for c in man["cases"]]
    started = {p.name for p in (st.dir / "attempts").iterdir()} if (st.dir / "attempts").exists() else set()
    print(f"run {meta.get('run_id')} model {meta.get('model', {}).get('id')} mock={meta.get('mock')}")
    print(f"recorded {len(res)}/{len(ids)}: {dict(Counter(r['status'] for r in res.values()))}")
    print(f"remaining: {[i for i in ids if i not in res]}")
    inflight = [i for i in started if i not in res]
    if inflight:
        print(f"started but not recorded (will be retried as infrastructure retries on resume): {inflight}")
    for e in st.events()[-5:]:
        print(f"  {e['ts']} {e['event']} {e.get('pilot_id', '')} {e.get('status', '')}")


def cmd_regrade(a):
    from .runner import regrade

    _print(regrade(_cfg(a), Path(a.run_dir), a.pilot_id))


def cmd_grade_manual(a):
    from .review import record_grade
    from .store import RunStore

    st = RunStore(a.run_dir)
    if a.list:
        mp = st.dir / "review" / "map.json"
        mapping = load_json(mp) if mp.exists() else {}
        for blind in sorted(mapping):
            rec = st.load_result(mapping[blind]["pilot_id"])
            if rec and rec["status"] == "pending_manual":
                print(f"{blind}  {mapping[blind]['kind']}  {st.dir / 'review' / 'packets' / (blind + '.md')}")
        return
    items = json.loads(a.items) if a.items else None
    rec = record_grade(st, a.packet, items=items, unsupported_claims=a.unsupported_claims,
                       matched=a.matched.split(",") if a.matched else None, reviewer=a.reviewer)
    print(f"{a.packet}: {rec['status']} (score {rec['grade']['score']})")


def cmd_hosting(a):
    from .telemetry import hosting

    cfg = _cfg(a)
    sd = _session(a, cfg)
    if a.action == "mark":
        fields = {k: v for k, v in (("model", a.model), ("note", a.note), ("reason", getattr(a, "reason", None)), ("phase", getattr(a, "phase", None))) if v}
        if getattr(a, "hours", None) is not None:
            fields["hours"] = a.hours
        _print(hosting.mark(sd, a.event, at=a.at, **fields))
    else:
        for e in hosting.load(sd):
            print(json.dumps(e))


def cmd_storage_snapshot(a):
    from .telemetry import storage

    r = storage.snapshot(_session(a, _cfg(a)), a.label)
    print(f"[storage] {a.label}: {r['disk_used_gb']} GB used of {r['disk_total_gb']} GB; dirs {r['dirs_gb']}")


def cmd_cost(a):
    from .cost import load_billing, session_costs
    from .telemetry import hosting

    cfg = _cfg(a)
    pricing = load_yaml(a.pricing or PRICING)
    c = session_costs(pricing, hosting.load(_session(a, cfg)), load_billing(a.billing))
    _print(c)
    if c["placeholder_rates"]:
        print(f"WARNING: placeholder rates in use: {c['placeholder_rates']} — these are estimates, not your bill.")
    tgt = float(pricing["budget"]["pilot_target_usd"])
    print(f"gross {c['gross_usd']:.2f} USD of {tgt:.2f} target; VM still running: {c['vm_still_running']}")


def cmd_report(a):
    from .report import model_report

    run_dir = Path(a.run_dir)
    out = Path(a.out or REPO_ROOT / "reports" / run_dir.name)
    r = model_report.build(run_dir, Path(a.pricing or PRICING), out, session_dir=Path(a.session_dir) if a.session_dir else None,
                           billing_path=Path(a.billing) if a.billing else None)
    print(f"[report] {out / 'report.md'} (complete={r['complete']})")


def cmd_forecast10(a):
    from .forecast import plan10
    from .util import atomic_write_json, atomic_write_text

    sess = Path(a.session_dir) if a.session_dir else REPO_ROOT / "results" / "session"
    m = plan10.build(REPO_ROOT / "reports", Path(a.pricing or PRICING), sess)
    out = Path(a.out or REPO_ROOT / "reports" / "forecast_plan")
    out.mkdir(parents=True, exist_ok=True)
    atomic_write_json(out / "forecast_plan.json", m)
    atomic_write_text(out / "forecast_plan.md", plan10.render(m))
    print(f"[forecast10] {out / 'forecast_plan.md'}")


def cmd_models_status(a):
    from .report import modelstatus
    from .util import atomic_write_text

    out = Path(a.out or REPO_ROOT / "docs" / "MODELS_AND_STATUS.md")
    atomic_write_text(out, modelstatus.build())
    print(f"[models-status] {out}")


def cmd_forecast_devstral(a):
    from .forecast.devstral import forecast

    cfg = _cfg(a)
    b = forecast(Path(a.qwen_report), Path(a.pricing or PRICING), _session(a, cfg), a.devstral_model_id)
    print(f"[forecast] saved {b['paths']['md']} at {b['created_at']}: decision {b['budget']['decision']}")


def cmd_compare(a):
    from .report import compare

    cfg = _cfg(a)
    o = compare.build(Path(a.report_a), Path(a.report_b), Path(a.out or REPO_ROOT / "reports" / "comparison"),
                      forecasts_dir=REPO_ROOT / "reports" / "forecasts", session_dir=_session(a, cfg))
    print(f"[compare] {o['paired']}")


def cmd_forecast(a):
    from .forecast.estimator import forecast_models10, render_models10
    from .util import atomic_write_json, atomic_write_text

    q = load_json(a.qwen_report) if a.qwen_report else None
    if q and q.get("mock"):
        sys.exit("refusing: the given report is MOCK; omit --qwen-report to use the planning prior")
    f = forecast_models10(q, load_yaml(a.pricing or PRICING))
    out = Path(a.out or REPO_ROOT / "reports" / "forecast10")
    out.mkdir(parents=True, exist_ok=True)
    atomic_write_json(out / "forecast10.json", f)
    atomic_write_text(out / "forecast10.md", render_models10(f))
    print(f"[forecast] {out / 'forecast10.md'} (workload: {f['workload_source']})")


def cmd_readiness(a):
    from .report import readiness

    o = readiness.build(_cfg(a), Path(a.out or REPO_ROOT / "reports"))
    print(f"[readiness] {o['summary']} -> reports/READINESS.md")


def cmd_dashboard(a):
    from .report import dashboard

    roots = [Path(x) for x in (a.roots or [REPO_ROOT / "results"])]
    out = Path(a.out or REPO_ROOT / "reports" / "dashboard.html")
    dashboard.build(out, roots, Path(a.pricing or PRICING), REPO_ROOT / "reports", include_mock=a.include_mock)
    if getattr(a, "live", False):   # auto-refresh every 30 s while a run is in progress
        html = out.read_text(encoding="utf-8").replace("<title>cbench dashboard</title>", '<meta http-equiv="refresh" content="30"><title>cbench dashboard (LIVE)</title>', 1)
        out.write_text(html, encoding="utf-8")
    print(f"[dashboard] {out} ({out.stat().st_size / 1e6:.1f} MB) — open it in a browser; re-run after every new run")


def cmd_cost_model(a):
    from .forecast import fullrun
    from .util import atomic_write_json, atomic_write_text

    m = fullrun.build(REPO_ROOT / "reports", Path(a.pricing or PRICING), a.cases)
    out = Path(a.out or REPO_ROOT / "reports" / f"full_run_cost_{m['cases_total']}.md")
    atomic_write_text(out, fullrun.render(m))
    atomic_write_json(out.with_suffix(".json"), m)
    print(f"[cost-model] {out}")


def cmd_forecast_granite(a):
    from .forecast import granite

    r = granite.build(Path(a.pricing or PRICING), Path(a.session_dir) if a.session_dir else REPO_ROOT / "results" / "session")
    print(f"[forecast-granite] {r['md']}")


def cmd_results_doc(a):
    from .report import resultsdoc
    from .util import atomic_write_text

    text = resultsdoc.build(REPO_ROOT / "reports", Path(a.pricing or PRICING), REPO_ROOT / "results" / "session")
    out = Path(a.out or REPO_ROOT / "docs" / "RESULTS.md")
    atomic_write_text(out, text)
    print(f"[results-doc] {out}")


def cmd_chain_build(a):
    from .chain import gold

    steps = [int(x) for x in a.steps.split(",") if x] if a.steps else None
    r = gold.build_images(a.plan_id, steps=steps)
    print(f"[chain-build] all_ok={r['all_ok']}")
    sys.exit(0 if r["all_ok"] else 1)


def cmd_chain_gold(a):
    from .chain import gold

    steps = [int(x) for x in a.steps.split(",") if x]
    r = gold.run(a.plan_id, steps, Path(a.out or REPO_ROOT / "reports" / f"chain_gold_{a.plan_id}"), negative=not a.no_negative, cumulative=a.cumulative)
    print(f"[chain-gold] all_ok={r['all_ok']}")
    sys.exit(0 if r["all_ok"] else 1)


def cmd_chain_prepare(a):
    from .chain import prepare

    r = prepare.prepare(a.plan_id)
    print(f"[chain-prepare] {a.plan_id}: {r['task']} @ {r['commit'][:12]}, {r['steps']} steps, agent cap {r['agent_cap_h']:.1f} h, "
          f"verifier cap {r['verifier_cap_h']:.2f} h -> {r['manifest']}")


def cmd_summary(a):
    from .report import summary

    p = lambda x: Path(x) if x else None
    out = Path(a.out or REPO_ROOT / "reports" / "summary.md")
    summary.build(out, p(a.qwen_report), p(a.devstral_report), p(a.comparison),
                  p(a.forecast10) or REPO_ROOT / "reports" / "forecast10" / "forecast10.json",
                  REPO_ROOT / "reports" / "readiness.json")
    print(f"[summary] {out}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="cbench", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        p = sub.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        p.add_argument("--config", help="run config YAML (default configs/run.default.yaml)")
        p.add_argument("--extra-config", action="append", help="YAML merged on top (repeatable)")
        return p

    p = add("resolve", cmd_resolve, "resolve the 40 selections from pinned datasets (downloads public data)")
    p.add_argument("--no-prepare", action="store_true")
    p.add_argument("--only", nargs="*")
    p = add("freeze", cmd_freeze, "write the hash-locked manifest (provisional unless all items are resolved)")
    p.add_argument("--final", action="store_true")
    p = add("verify-manifest", cmd_verify_manifest, "check 40 distinct IDs, 10/category and hashes")
    p.add_argument("--manifest")
    add("issues", cmd_issues, "rewrite manifest/issues.md")
    p = add("check-context", cmd_check_context, "token counts per model tokenizer vs per-case limits")
    p.add_argument("--models", nargs="+", default=["qwen3.5-9b", "devstral-small-2"])
    p = add("prepare-images", cmd_prepare_images, "pull/build grader images (x86 instance images only on x86)")
    p.add_argument("--x86", action="store_true")
    p = add("verify-graders", cmd_verify_graders, "gold passes / bad fails for each case's grader")
    p.add_argument("--only", nargs="*")
    p.add_argument("--strict", action="store_true", help="exit 1 if any case failed or errored")
    add("review-rubrics", cmd_review_rubrics, "write reports/rubric_review.md (task + reference + rubric per U case)")
    p = add("approve-rubrics", cmd_approve_rubrics, "mark all rubrics approved (a human decision: pass --by <name>)")
    p.add_argument("--by", required=True)
    p = add("mock-server", cmd_mock_server, "run the MOCK endpoint (not a model)")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p = add("mock-run", cmd_mock_run, "offline 40-case mock pilot + MOCK sample reports")
    p.add_argument("--output-dir")
    p.add_argument("--report-dir")
    p.add_argument("--run-id", default="mock-pilot")
    p.add_argument("--sandbox", choices=["auto", "docker", "local"])
    p.add_argument("--with-samples", action="store_true", help="also write sample forecast/compare/summary")

    def endpoint_opts(p):
        p.add_argument("--endpoint", help="override endpoint base URL")
        p.add_argument("--output-dir")
        p.add_argument("--session-dir")

    p = add("smoke", cmd_smoke, "two unscored smoke tests (plain + tool round trip)")
    p.add_argument("--model", required=True)
    endpoint_opts(p)
    p = add("run", cmd_run, "scored pilot run (resumable: pass the same --run-id)")
    p.add_argument("--model", required=True)
    p.add_argument("--run-id")
    p.add_argument("--only", nargs="*")
    p.add_argument("--allow-provisional", action="store_true")
    p.add_argument("--pricing")
    p.add_argument("--concurrency", type=int)
    p.add_argument("--spend-limit", type=float, help="stop starting new cases once estimated gross spend reaches this")
    p.add_argument("--context-tokens", type=int, dest="context_tokens")
    p.add_argument("--max-output-tokens", type=int, dest="max_output_tokens")
    p.add_argument("--time-limit-s", type=float, dest="time_limit_s")
    endpoint_opts(p)
    p = add("status", cmd_status, "progress of a run directory")
    p.add_argument("run_dir")
    p = add("regrade", cmd_regrade, "re-grade a case whose grading failed for infrastructure reasons")
    p.add_argument("run_dir")
    p.add_argument("pilot_id")
    p = add("grade-manual", cmd_grade_manual, "record a blinded human grade")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--list", action="store_true")
    p.add_argument("--packet")
    p.add_argument("--items", help="JSON {item_id: true/false}")
    p.add_argument("--unsupported-claims", type=int, default=0)
    p.add_argument("--matched", help="comma-separated human comment ids (PR review)")
    p.add_argument("--reviewer", default="reviewer")
    p = add("hosting", cmd_hosting, "mark/show hosting timeline events")
    p.add_argument("action", choices=["mark", "show"])
    p.add_argument("event", nargs="?")
    p.add_argument("--model")
    p.add_argument("--note")
    p.add_argument("--at", help="ISO timestamp (default now)")
    p.add_argument("--reason", help="for excluded_* events: what went wrong (our tooling, not the model)")
    p.add_argument("--phase", choices=["verification", "launch", "scoring"], help="for excluded_* events: which phase lost the time")
    p.add_argument("--hours", type=float, help="for excluded_estimate: the estimated hours lost")
    endpoint_opts(p)
    p = add("storage-snapshot", cmd_storage_snapshot, "record disk usage at a labelled stage (VM)")
    p.add_argument("label")
    endpoint_opts(p)
    p = add("cost", cmd_cost, "session cost ledger (estimate unless --billing)")
    p.add_argument("--pricing")
    p.add_argument("--billing")
    endpoint_opts(p)
    p = add("report", cmd_report, "standalone per-model report")
    p.add_argument("run_dir")
    p.add_argument("--out")
    p.add_argument("--pricing")
    p.add_argument("--billing")
    p.add_argument("--session-dir")
    p = add("forecast-devstral", cmd_forecast_devstral, "timestamped Devstral forecast (before launch)")
    p.add_argument("--qwen-report", required=True)
    p.add_argument("--devstral-model-id", default="devstral-small-2")
    p.add_argument("--pricing")
    endpoint_opts(p)
    p = add("compare", cmd_compare, "paired comparison of two report.json files")
    p.add_argument("report_a")
    p.add_argument("report_b")
    p.add_argument("--out")
    endpoint_opts(p)
    p = add("forecast", cmd_forecast, "10-model x 432-case forecast")
    p.add_argument("--qwen-report", help="measured report.json (omit for the pre-pilot prior)")
    p.add_argument("--pricing")
    p.add_argument("--out")
    p = add("forecast10", cmd_forecast10, "10-model forecast, H100 and B300 only, 368 public + 66 fresh cases per model (current)")
    p.add_argument("--pricing")
    p.add_argument("--session-dir")
    p.add_argument("--out")
    p = add("models-status", cmd_models_status, "docs/MODELS_AND_STATUS.md: models, what is benchmarked, what is not, dataset registry")
    p.add_argument("--out")
    p = add("forecast-granite", cmd_forecast_granite, "timestamped Granite forecast (before any Granite launch)")
    p.add_argument("--pricing")
    p.add_argument("--session-dir")
    p = add("results-doc", cmd_results_doc, "docs/RESULTS.md: every run, session and bill reading so far")
    p.add_argument("--pricing")
    p.add_argument("--out")
    p = add("chain-build", cmd_chain_build, "build the agent and verifier images before a timed run (setup, not model time)")
    p.add_argument("plan_id")
    p.add_argument("--steps", default="", help="optional 1-based steps whose verifier image to build (default all)")
    p = add("chain-gold", cmd_chain_gold, "verify our verifier plumbing with the task's reference solution (VM, CPU only)")
    p.add_argument("plan_id")
    p.add_argument("--steps", default="1,4,8", help="comma-separated 1-based steps to check with the reference solution")
    p.add_argument("--no-negative", action="store_true")
    p.add_argument("--cumulative", action="store_true", help="apply solutions 1..max(steps) in order in one container (incremental-patch tasks such as AG-32)")
    p.add_argument("--out")
    p = add("chain-prepare", cmd_chain_prepare, "verify the pinned Klavis checkout and write the one-case chain manifest (AG-31 / AG-32)")
    p.add_argument("plan_id")
    p = add("summary", cmd_summary, "one-page summary from the generated reports")
    for k in ("qwen-report", "devstral-report", "comparison", "forecast10", "out"):
        p.add_argument(f"--{k}")
    p = add("readiness", cmd_readiness, "READINESS.md + readiness.json")
    p.add_argument("--out")
    p = add("dashboard", cmd_dashboard, "HTML dashboard of all runs, models, datasets and metrics")
    p.add_argument("--roots", nargs="*", help="folders to scan for runs (default results/)")
    p.add_argument("--out")
    p.add_argument("--pricing")
    p.add_argument("--include-mock", action="store_true")
    p.add_argument("--live", action="store_true", help="add a 30-second auto-refresh (used by ops/watch_live.sh)")
    p = add("cost-model", cmd_cost_model, "full-run cost model from the measured runs (default 432 cases)")
    p.add_argument("--cases", type=int, help="total cases (default 432; extra cases go to the largest category)")
    p.add_argument("--pricing")
    p.add_argument("--out")
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
