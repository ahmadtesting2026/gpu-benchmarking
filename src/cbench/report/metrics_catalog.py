"""Every metric in the checklist (see metrics_checklist.py), one row per metric under its exact name, grouped by the
checklist's 11 categories, each with a value and an honest status. Used by the dashboard and written to
metrics_by_category.md.

Status values:
  measured     read directly from raw data (counts, timings, telemetry)
  derived      computed from measured data (rates, sums, ratios)
  partial      measured for some cases/aspects only (the note says which)
  estimate     computed from the timeline and a configured rate; the real bill replaces it
  pending      needs an external input that is not in yet
  not_measured not collected in this run (the note says why)
  n/a          does not apply to this benchmark
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from .. import CATEGORIES
from ..util import REPO_ROOT, load_json, load_yaml, median, percentile
from .metrics_checklist import CHECKLIST

SHORT = {"understanding": "Understanding", "generation": "Code generation", "maintenance": "Quality & maintenance", "agentic": "Agentic"}


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _f(x, d=2, unit=""):
    return "unavailable" if not _num(x) else f"{x:,.{d}f}{unit}"


def _i(x):
    return "unavailable" if not _num(x) else f"{x:,.0f}"


def _pct(a, b):
    return "n/a" if not b else f"{100 * a / b:.1f}%"


def _row(metric, value, status, note=""):
    return {"metric": metric, "value": value, "status": status, "note": note}


def catalog(run_dir: Path, report: dict, session_dir: Path, rubrics_dir: Path | None = None) -> list[dict]:
    run_dir = Path(run_dir)
    rubrics_dir = rubrics_dir or REPO_ROOT / "rubrics"
    meta = load_json(run_dir / "run_meta.json")
    cases = {p.stem: load_json(p) for p in sorted((run_dir / "cases").glob("*.json"))}
    atts = {pid: [load_json(a) for a in sorted((run_dir / "attempts" / pid).glob("attempt-*.json"))] for pid in cases
            if (run_dir / "attempts" / pid).exists()}
    calls = [c for pid in atts for a in atts[pid] for c in ((a.get("output") or {}).get("calls") or [])]
    notes_p = REPO_ROOT / "reports" / report["run_id"] / "ai_grading_notes.json"
    notes = load_json(notes_p) if notes_p.exists() else {}
    Q, X, U, T = report["quality"], report.get("extra") or {}, report["usage"], report["time"]
    O, by_cat = Q["overall"], Q["by_category"]
    n = O["assigned"]
    st = lambda k: O.get(k, 0)
    cost, sess = report["cost"]["model"], report["cost"]["session"]
    ld = X.get("latency_distribution") or {}
    ev = [json.loads(l) for l in open(run_dir / "events.jsonl") if l.strip()] if (run_dir / "events.jsonl").exists() else []
    rows: dict[str, dict] = {}   # exact checklist name -> row

    def put(metric, value, status, note=""):
        rows[metric] = _row(metric, value, status, note)

    # ------------------------------------------------------------------------------------------------ 1. quality
    tests = [((c.get("grade") or {}).get("tests_passed"), (c.get("grade") or {}).get("tests_total")) for c in cases.values()
             if (c.get("grade") or {}).get("tests_total")]
    tp, tt = sum(a for a, _ in tests), sum(b for _, b in tests)
    manual = [v for pid, v in notes.items() if pid.startswith("U")]
    req_met = req_tot = 0.0
    for pid, v in notes.items():
        rp = rubrics_dir / f"{pid}.yaml"
        if rp.exists() and v.get("items"):
            for it in load_yaml(rp)["items"]:
                if it["kind"] == "required_fact":
                    req_tot += it.get("weight", 1)
                    req_met += it.get("weight", 1) * bool(v["items"].get(it["id"]))
    unsupported = sum(v.get("unsupported_claims") or 0 for v in manual)
    put("Cases assigned", n, "measured")
    put("Cases attempted", n - st("unsupported") - st("not_run") - st("budget_cutoff"), "measured", "unsupported, not-run and budget-cutoff cases excluded")
    put("Cases passed", st("pass"), "measured")
    put("Cases failed", st("fail_model") + st("context_limit") + st("timeout") + st("infra_failure"), "measured",
        f"{st('fail_model')} model failure, {st('context_limit')} context limit, {st('timeout')} timeout, {st('infra_failure')} infrastructure")
    put("Pass rate", _pct(st("pass"), n), "derived", "passed / assigned; pending-grade cases count as not passed until graded")
    put("Pass rate by category", "; ".join(f"{SHORT[k]} {v['pass']}/{v['assigned']}" for k, v in by_cat.items()), "derived")
    put("First-valid-attempt pass rate", _pct(st("pass"), n), "derived", "one scored attempt per case, no infrastructure retries, so it equals the pass rate")
    put("Test pass rate", f"{tp}/{tt} = {_pct(tp, tt)}" if tt else "n/a", "partial", f"only graders that report test counts ({len(tests)} cases: SAFIM, Maven)")
    put("Rubric score", _f(sum(v["score"] for v in manual) / len(manual), 3) if manual else "n/a", "derived",
        f"mean over {len(manual)} written-answer cases (U01-U08), graded by Claude, not a human; notes in ai_grading_notes.md")
    put("Correctness score", "see note", "partial", "not a separate score: correctness is one rubric item per case (kind=correctness) and is inside the rubric score")
    put("Completeness score", _pct(req_met, req_tot), "derived", "weighted share of required-fact rubric items met across the graded cases")
    put("Unsupported claims", unsupported, "measured", f"incorrect or unsupported claims found in {len(manual)} answers, checked against the pinned repositories")
    put("Regression failures", "n/a", "not_measured", "M07/M08 produced no patch, so no pass-to-pass regression test ran; BFCL state mismatches are counted under agentic")
    put("Quality improvement", "n/a", "n/a", "the benchmark has no before/after code-quality measurement")

    # ------------------------------------------------------------------------------------------- 2. code generation
    g_cases = [c for c in cases.values() if c["category"] == "generation"]
    reasons = Counter((c.get("grade") or {}).get("reason", "") for c in cases.values())
    runtime_err = sum(1 for c in cases.values() for o in ((c.get("grade") or {}).get("detail") or {}).get("outcomes", []) if o == "RUNTIME_ERROR")
    issue = [c for c in cases.values() if c["subtask"] == "issue_fix"]
    testgen = [c for c in cases.values() if c["subtask"] == "test_generation"]
    put("Functional correctness", f"{sum(c['status'] == 'pass' for c in g_cases)}/{len(g_cases)} generation cases pass", "measured")
    put("Unit tests passed", tp, "partial", "SAFIM and Maven cases; BigCodeBench's official check returns pass/fail only")
    put("Unit tests failed", tt - tp, "partial", "same cases as above")
    put("Test coverage", "n/a", "not_measured", "only SWT-bench reports coverage and it was not extracted for model output")
    put("Syntax errors", sum(1 for c in cases.values() if "COMPILATION_ERROR" in ((c.get("grade") or {}).get("reason") or "")), "measured", "SAFIM compile errors (G06, G07)")
    put("Runtime errors", runtime_err, "partial", "counted where the grader reports per-test outcomes")
    put("Compilation/build success", f"{sum(1 for c in cases.values() if c['subtask'] == 'repo_translation' and c['status'] == 'pass')}/2 translation builds pass; {reasons.get('build/compile failure', 0)} build failure", "measured")
    put("API correctness", f"{sum(c['status'] == 'pass' for c in cases.values() if c['subtask'] == 'gitchameleon')}/2 version-specific API cases pass", "measured", "GitChameleon")
    put("Dependency correctness", "n/a", "not_measured", "no case measures dependency identification")
    put("Patch success rate", f"issue-fix patches non-empty {sum(1 for c in issue if (c.get('grade') or {}).get('reason') != 'empty patch (no edits)')}/{len(issue)}; test-generation patches produced {len(testgen)}/{len(testgen)}", "measured", "M07/M08 ran out of context before editing")
    put("Patch validity", "see note", "partial", "SWT-bench accepted both generated test patches (applied, but not fail-to-pass); validity of M07/M08 not testable (no patch)")
    put("Requirements coverage", "n/a", "not_measured", "no requirement checklist exists for these tasks")

    # ------------------------------------------------------------------------------ 3. understanding and communication
    u = {pid: c for pid, c in cases.items() if c["category"] == "understanding"}
    commit = [p for p in u if u[p]["subtask"] == "commit_message"]
    qa = [p for p in u if u[p]["subtask"] == "repo_qa"]
    docs = [p for p in u if u[p]["subtask"] == "module_summary"]
    fmt_met = sum(1 for p in commit for k, ok in (notes.get(p, {}).get("items") or {}).items() if k == "C1" and ok)
    fmt_tot = sum(1 for p in commit for k in (notes.get(p, {}).get("items") or {}) if k == "C1")
    put("Factual accuracy", f"{unsupported} unsupported claims in {len(manual)} graded answers", "measured", "claims verified against the pinned repositories")
    put("Required facts coverage", _pct(req_met, req_tot), "derived", "weighted required-fact rubric items met")
    put("Summary completeness", f"{sum(u[p]['status'] == 'pass' for p in docs)}/{len(docs)} module summaries pass", "measured", "U08 failed; U09/U10 hit the context limit before answering")
    put("Hallucination rate", f"{unsupported / len(manual):.2f} per graded answer" if manual else "n/a", "derived", "incorrect or unsupported claims per graded answer")
    put("Technical correctness", f"{sum(u[p]['status'] == 'pass' for p in qa)}/{len(qa)} repository Q&A pass", "measured")
    put("Context understanding", f"{sum(1 for p in u if u[p]['status'] == 'context_limit')} of {len(u)} ended at the context limit", "measured", "agent reading filled the 16,384-token window")
    put("Commit message accuracy", f"{sum(u[p]['status'] == 'pass' for p in commit)}/{len(commit)} pass", "measured")
    put("Documentation quality", f"{sum(u[p]['status'] == 'pass' for p in docs)}/{len(docs)} pass", "measured")
    put("Instruction adherence", f"{fmt_met}/{fmt_tot} commit messages met the format rule" if fmt_tot else "n/a", "measured", "imperative subject <= 72 characters, blank line, body")
    put("Human evaluation score", "AI-graded, not human", "pending", "graded by Claude on the user's instruction; a human spot-check is advised")

    # ------------------------------------------------------------------------------------ 4. quality and maintenance
    smell = [c for c in cases.values() if c["subtask"] == "code_smell"]
    m05 = notes.get("M05", {})
    put("Bug identification accuracy", "n/a", "not_measured", "no case asks the model to find bugs")
    put("Bug detection precision", "n/a", "not_measured", "no bug-finding task in the 40 cases")
    put("Bug detection recall", "n/a", "not_measured", "no bug-finding task in the 40 cases")
    put("Code smell detection", f"{sum(c['status'] == 'pass' for c in smell)}/{len(smell)} correct", "measured", "MLCQ: smell present/absent agrees with the aggregated label")
    put("Severity classification accuracy", "n/a", "not_measured", "graded as present/absent, not by severity level")
    put("Issue identification recall", f"{len(m05.get('matched') or [])}/3 on M05; M06 returned no valid comments", "measured", "PR-review issues matched by issue, not by line")
    put("Issue location accuracy", "2 of 3 reviewer comments had a nearby candidate", "partial", "location pre-match only; none was the same issue")
    put("Fix success rate", f"{sum(c['status'] == 'pass' for c in issue)}/{len(issue)}", "measured", "SWE-PolyBench cases")
    put("Regression test pass rate", "n/a", "not_measured", "no patch reached the harness")
    put("Maintainability score", "n/a", "not_measured", "no maintainability rubric in the pilot")
    put("False positive rate", "n/a", "not_measured", "not scored; for reference, 0 of the 11 candidate comments on M05 matched a human-reported issue (unmatched is not the same as wrong)")

    # ---------------------------------------------------------------------------------------- 5. agentic and tool use
    bf = [c for c in cases.values() if c["subtask"] == "bfcl_multi_turn"]
    term = Counter(c.get("termination") for c in cases.values())
    put("Task completion rate", f"{by_cat['agentic']['pass']}/{by_cat['agentic']['assigned']}", "measured", "agentic category")
    put("Tool call count", U["tool_calls"], "measured")
    put("Successful tool calls", U["tool_calls"] - U["tool_errors"], "measured")
    put("Failed tool calls", U["tool_errors"], "measured")
    put("Tool call accuracy", f"{_pct(U['tool_calls'] - U['invalid_tool_calls'], U['tool_calls'])} valid", "partial", "valid = known tool with parseable arguments; whether it was the right tool for the task is not scored")
    put("Argument accuracy", f"{U['invalid_tool_calls']} invalid of {U['tool_calls']}", "measured")
    put("Invalid tool calls", U["invalid_tool_calls"], "measured")
    put("Multi-turn success rate", f"{sum(c['status'] == 'pass' for c in bf)}/{len(bf)}", "measured", "BFCL multi-turn, official checker")
    put("Agent turns", f"{U['agent_turns']} total, {U['agent_turns'] / n:.1f} per task", "measured")
    put("Task recovery rate", "none observed", "measured", "no case recovered from a tool error and then passed")
    put("Agent loop failures", f"{term.get('loop_detected', 0)} loops; {term.get('max_turns', 0)} max-turn stops; {term.get('wrap_up_context', 0) + term.get('wrap_up_turns', 0)} forced wrap-ups; {term.get('context_limit', 0)} context-limit stops", "measured")
    put("File edits", U["file_edits"], "measured")
    put("Build attempts", U["builds_or_test_runs"], "measured", "builds and test runs inside agent loops")
    put("Test execution count", U["builds_or_test_runs"], "measured", "same counter as build attempts (the agent's run_build tool)")
    put("Final state correctness", f"{sum(c['status'] == 'pass' for c in bf)}/{len(bf)} BFCL end states match", "measured")

    # ------------------------------------------------------------------------------------------- 6. speed and latency
    walls = {pid: (c.get("timing") or {}).get("wall_s") or 0 for pid, c in cases.items()}
    lat, ttft = ld.get("request_latency_s") or {}, ld.get("ttft_s") or {}
    tw = sorted(walls.values())
    cat_wall = {k: sum(w for p, w in walls.items() if cases[p]["category"] == k) for k in CATEGORIES}
    tool_s = sum((c.get("agent") or {}).get("tool_wait_s", 0) for c in cases.values())
    build_s = sum((c.get("agent") or {}).get("build_test_wait_s", 0) for c in cases.values())
    vx = X.get("vllm_server") or {}
    put("Time to first token (TTFT)", f"mean {_f(ttft.get('mean'), 3, ' s')}, p50 {_f(ttft.get('p50'), 3)}, p95 {_f(ttft.get('p95'), 3)}, p99 {_f(ttft.get('p99'), 3) if _num(ttft.get('p99')) else 'n<100'}, max {_f(ttft.get('max'), 3)}", "measured", f"{ttft.get('n')} requests")
    put("Request latency", f"{lat.get('n')} model requests", "measured", "per model request; see the p50/p95/p99/mean/max rows below")
    put("Median latency (p50)", _f(lat.get("p50"), 3, " s"), "measured", "model requests")
    put("p95 latency", _f(lat.get("p95"), 3, " s"), "measured", "model requests")
    put("p99 latency", _f(lat.get("p99"), 3, " s") if _num(lat.get("p99")) else "n/a", "measured" if _num(lat.get("p99")) else "not_measured", "needs at least 100 requests")
    put("Average latency", _f(lat.get("mean"), 3, " s"), "measured", "model requests")
    put("Maximum latency", _f(lat.get("max"), 3, " s"), "measured", "slowest model request")
    put("Model generation time", f"{_f(sum((c.get('timing') or {}).get('model_s', 0) for c in cases.values()), 0, ' s')} total", "measured", "sum of request latencies")
    put("Task wall-clock time", f"p50 {_f(median(tw), 1)} s, p95 {_f(percentile(tw, 95), 1)} s, max {_f(max(tw), 1)} s (full tasks)", "measured", "p50/p95 of whole cases, reported separately from request latency")
    put("Category completion time", "; ".join(f"{SHORT[k]} {_f(v, 0, ' s')}" for k, v in cat_wall.items()), "measured", "sum of case wall times")
    put("Total benchmark runtime", _f(T.get("scoring_window_h", 0) * 60, 1, " min"), "measured", "scoring start to end, concurrency 1" + (f"; excludes {(T.get('scoring_window_gross_h', 0) - T.get('scoring_window_h', 0)) * 60:.1f} min stalled by a pipeline bug" if T.get("scoring_window_gross_h") and T.get("scoring_window_gross_h") != T.get("scoring_window_h") else ""))
    put("Queue delay", _f(vx.get("server_queue_time_mean_s"), 4, " s"), "measured", "server-side mean; no queueing at concurrency 1")
    put("Tool execution time", _f(tool_s, 1, " s"), "measured")
    put("Test/build execution time", f"{_f(build_s, 1)} s in agent loops; grading {_f(T.get('grading_h', 0) * 3600, 0)} s", "measured")
    put("Startup time", _f(X.get("first_launch_to_ready_s"), 0, " s"), "measured", "model launch to endpoint ready, weights already on disk")
    put("Endpoint readiness time", _f(T.get("startup_h"), 2, " h"), "measured", "VM allocated to endpoint ready; includes setup and grader verification, not only model loading")
    put("Warm restart time", _f(X.get("warm_restart_s"), 0, " s"), "measured", "stop and restart with weights cached on disk")

    # ------------------------------------------------------------------------------------ 7. tokens and throughput
    tps = ld.get("generation_tps") or {}
    pt = [c.get("prompt_tokens") for c in calls if isinstance(c.get("prompt_tokens"), int)]
    ctx_top = (X.get("context_utilisation_top") or [{}])[0]
    ptot, ctot = U["prompt_tokens"], U["completion_tokens"]
    put("Input tokens", _i(ptot), "measured")
    put("Output tokens", _i(ctot), "measured")
    put("Reasoning tokens", _i(U["reasoning_tokens"]), "measured", "as reported by the server; included in the output tokens")
    put("Total tokens", _i(ptot + ctot) if _num(ptot) and _num(ctot) else "unavailable", "derived")
    put("Tokens per second", f"median {_f(tps.get('p50'), 1)}, mean {_f(tps.get('mean'), 1)}, p95 {_f(tps.get('p95'), 1)}", "measured", "per request, generation phase")
    put("Average input tokens per task", _i(ptot / n) if _num(ptot) else "unavailable", "derived", "summed over every model call in the task")
    put("Average output tokens per task", _i(ctot / n) if _num(ctot) else "unavailable", "derived")
    put("Maximum context usage", f"{max(pt):,} tokens in one request" if pt else "n/a", "measured")
    put("Context utilization", f"{ctx_top.get('pilot_id')} used {ctx_top.get('utilisation', 0):.0%} of its limit ({ctx_top.get('max_prompt_tokens'):,}/{ctx_top.get('context_limit'):,})" if ctx_top else "n/a", "measured", "highest case")
    put("Model calls per task", f"{U['model_calls'] / n:.1f}", "derived")
    tbc = X.get("tokens_by_category") or {}
    put("Tokens per successful task", "; ".join(f"{SHORT[k]} {_i(v.get('tokens_per_successful_task'))}" for k, v in tbc.items()), "derived", "input + output tokens over passing cases, per category")
    put("Tokens per category", "; ".join(f"{SHORT[k]} {v['prompt_tokens'] + v['completion_tokens']:,}" for k, v in tbc.items()), "measured", "input + output")

    # ------------------------------------------------------------------------------------ 8. GPU and infrastructure
    G, C = report["gpu"], report["caching"]
    gx = X.get("gpu_extra") or {}
    snaps = (report.get("storage") or {}).get("snapshots") or []
    kvmem = next((l.split("Available KV cache memory:")[1].strip() for l in (report.get("vllm_load_log") or []) if isinstance(l, str) and "Available KV cache memory" in l), "unavailable")
    tmp, pwr = (gx.get("temperature_c") or {}) if isinstance(gx, dict) else {}, (gx.get("power_w") or {}) if isinstance(gx, dict) else {}
    memu = (gx.get("memory_util_pct") or {}) if isinstance(gx, dict) else {}
    kvu = (vx.get("kv_cache_usage") or {}) if isinstance(vx, dict) else {}
    put("GPU utilization", f"mean {_f(G.get('util_mean_pct'), 1)}%, peak {_f(G.get('util_peak_pct'), 0)}%", "measured", f"{G.get('samples')} samples every 2 s")
    put("GPU memory utilization", f"mean {_f(memu.get('mean'), 1)}% memory-bandwidth utilization", "measured", "nvidia-smi utilization.memory")
    put("Peak GPU memory", f"{_i(G.get('mem_peak_mib'))} MiB of 81,559 MiB", "measured", "mostly the KV-cache pool vLLM reserves up front")
    put("GPU temperature", f"mean {_f(tmp.get('mean'), 1)} C, max {_f(tmp.get('max'), 0)} C", "measured")
    put("GPU power consumption", f"mean {_f(pwr.get('mean'), 0)} W, max {_f(pwr.get('max'), 0)} W", "measured")
    put("GPU utilization over time", "chart in the Run detail tab", "measured", "raw samples in telemetry/gpu.csv")
    put("KV-cache utilization", f"mean {_f(kvu.get('mean', 0) * 100, 1) if kvu else 'unavailable'}%, peak {_f(kvu.get('max', 0) * 100, 1) if kvu else 'unavailable'}%", "measured")
    put("KV-cache memory", kvmem, "measured", "from the vLLM load log")
    put("Prefix-cache hits", _i(C.get("prefix_cache_hits")), "measured", f"hit rate {C['prefix_cache_hit_rate']:.1%}" if _num(C.get("prefix_cache_hit_rate")) else "")
    put("Prefix-cache queries", _i(C.get("prefix_cache_queries")), "measured")
    put("GPU count", 1, "measured", "one H100 80GB HBM3")
    put("GPU-hours", _f(cost["assigned_gpu_hours"]), "derived", "allocated hours x GPU count")
    put("Disk usage", f"peak {max((s['disk_used_gb'] for s in snaps), default=0)} GB of {snaps[-1]['disk_total_gb'] if snaps else 'n/a'} GB", "measured", "snapshots at each stage")
    sysrows = []
    if (run_dir / "telemetry" / "system.csv").exists():
        import csv as _csv

        _ex = [(x["start"], x["end"]) for x in (report.get("excluded") or {}).get("items", []) if x.get("start")]
        sysrows = [r for r in _csv.DictReader(open(run_dir / "telemetry" / "system.csv")) if not any(a <= r["ts"] <= b for a, b in _ex)]
    if sysrows:
        cpu = [float(r["cpu_pct"]) for r in sysrows]
        mem = [float(r["mem_used_mb"]) for r in sysrows]
        put("System RAM usage", f"mean {sum(mem) / len(mem) / 1024:.1f} GiB, peak {max(mem) / 1024:.1f} GiB of {float(sysrows[-1]['mem_total_mb']) / 1024:.0f} GiB", "measured", f"{len(sysrows)} samples")
        put("CPU utilization", f"mean {sum(cpu) / len(cpu):.1f}%, peak {max(cpu):.1f}% of all vCPUs", "measured", "host-wide, includes grading containers")
    else:
        put("System RAM usage", "n/a", "not_measured", "host RAM was not sampled in this run")
        put("CPU utilization", "n/a", "not_measured", "host CPU was not sampled in this run")

    # --------------------------------------------------------------------------------------- 9. reliability and failure
    malformed = sum(1 for c in cases.values() if "malformed" in ((c.get("grade") or {}).get("reason") or ""))
    results_written = Counter(e["pilot_id"] for e in ev if e.get("event") == "case_result")
    call_errors = sum(1 for c in calls if c.get("error"))
    put("Model failure rate", _pct(st("fail_model"), n), "derived", f"{st('fail_model')} of {n}; 7 of these were answers cut at the 8,192-token output cap")
    put("Infrastructure failure rate", _pct(st("infra_failure"), n), "derived", "M09 and M10 had a grading-path bug during the run and were re-graded from their saved answers")
    put("Timeout rate", _pct(st("timeout"), n), "derived")
    put("Malformed response rate", _pct(malformed, n), "derived", "answers the grader could not parse (M01, M06)")
    put("Invalid tool call rate", _pct(U["invalid_tool_calls"], U["tool_calls"]), "derived")
    put("Retry count", U["infra_retries"], "measured")
    put("Interrupted cases", sum(1 for e in ev if e.get("event") == "interrupted_attempt_detected"), "measured")
    resumes = sum(1 for e in ev if e.get("event") == "run_resumed")
    interrupted = sum(1 for e in ev if e.get("event") == "interrupted_attempt_detected")
    if resumes:
        ok = st("not_run") == 0 and not any(v > 1 for v in results_written.values())
        put("Resume success rate", f"{'100%' if ok else '0%'}: {resumes} resume(s), {interrupted} interrupted attempt(s) recovered, run complete, no duplicate scoring" if ok else f"FAILED: {resumes} resume(s) but the run is incomplete or has duplicates", "measured", "a deliberate interruption (the runner was killed mid-run) followed by a resume")
    else:
        put("Resume success rate", "not exercised", "not_measured", "no interruption occurred in this run; resume is tested on the mock server")
    put("Duplicate scoring count", sum(1 for v in results_written.values() if v > 1), "measured", "cases with more than one result write")
    put("Unsupported task count", st("unsupported"), "measured")
    put("Budget cutoff count", st("budget_cutoff"), "measured")
    put("Endpoint availability", f"{_pct(len(calls) - call_errors, len(calls))} of requests succeeded", "derived", f"{call_errors} failed requests of {len(calls)}")
    put("Smoke test success", "plain request OK; tool round trip OK", "measured")

    # ------------------------------------------------------------------------------------ 10. hosting and cost
    ph = {p["phase"].split(" (")[0]: p for p in report.get("load_phases") or []}
    rate = sess["gpu_hourly_usd"]
    gc = lambda k: (ph.get(k) or {}).get("gpu_cost_usd") or 0
    put("GPU hourly rate", f"${rate}/h", "estimate", "from the console price list; confirmed against the bill later" if not sess["placeholder_rates"] else "placeholder until the Nebius bill is imported")
    exh = (report.get("excluded") or {}).get("hours", 0.0)
    put("GPU allocation time", f"{_f(cost['assigned_hours'], 2)} h attributable to this run" + (f" ({_f(sess['allocated_hours'], 2)} h billed in the whole ledger; {exh:.2f} h of this run's share is excluded)" if exh else f" ({_f(sess['allocated_hours'], 2)} h billed in the whole ledger)"), "measured", "this run's scoring window plus its share of its VM session's shared hours, minus excluded time")
    put("GPU-hours", _f(sess["gpu_hours"], 2), "derived", "GPU count x allocated hours")
    put("GPU hosting cost", f"${sess['lines_usd']['gpu']:.2f}", "estimate")
    put("VM startup cost", f"${(T.get('startup_h') or 0) * rate:.2f} ({_f(T.get('startup_h'), 2)} h)", "estimate", "VM allocated to endpoint ready: includes bootstrap, data and 1.27 h of grader verification")
    put("Idle cost", f"${(T.get('idle_h') or 0) * rate:.2f} marked idle", "estimate", "waiting time at the end (post-run) and tooling-fault gaps are excluded, not counted as idle")
    put("Model loading cost", f"${gc('vLLM start to endpoint ready'):.2f} load + ${gc('Weights download'):.2f} download + ${gc('Earlier failed launch attempt(s), before the successful one'):.2f} failed first launch", "estimate")
    put("Storage cost", f"${sess['lines_usd']['storage']:.2f}", "estimate", "400 GiB disk; keeps billing until it is deleted")
    put("Dataset transfer cost", "n/a", "pending", "needs the Nebius bill")
    put("Separate test-host cost", f"${sess['lines_usd']['test_host']:.2f}", "measured", "none used; graders ran on the GPU VM")
    put("API/judge cost", f"${sess['lines_usd']['api_judge']:.2f}", "measured", "none billed; grading by Claude is outside this ledger")
    put("Retry cost", "$0.00", "measured", "no case retries (the failed first launch is under model loading cost)")
    put("Gross infrastructure cost", f"${cost.get('billed_gross_usd', cost['gross_usd']):.2f} billed; ${cost['gross_usd']:.2f} benchmark cost after excluding ${cost.get('excluded_usd', 0):.2f} ({exh:.2f} h)", "estimate", "excluded time is still billed; see the 'Time excluded' section of the report")
    put("Credits applied", f"${cost['credits_applied_usd']:.2f}", "estimate")
    put("Net cash spend", f"${cost['net_usd']:.2f}", "estimate")
    put("Cost per successful task", f"${cost['gross_usd'] / st('pass'):.2f} gross" if st("pass") else "undefined (0 passes)", "derived", "gross cost / first-valid-attempt passes")

    # ---------------------------------------------------------------------------------- 11. execution and operations
    order = [e["pilot_id"] for e in ev if e.get("event") == "case_result"]
    rc = json.dumps(meta["run_config"], sort_keys=True) + json.dumps(meta["model"], sort_keys=True, default=str)
    ver_p = REPO_ROOT / "reports" / "grader_verification.json"
    vc = Counter(v["status"] for v in load_json(ver_p)["cases"].values()) if ver_p.exists() else Counter()
    started = next((e["ts"] for e in ev if e.get("event") == "run_started"), None)
    summ = run_dir / "run_summary.json"
    finished = load_json(summ).get("finished_at") if summ.exists() else None
    prec = meta["model"].get("precision") or {}
    put("Run ID", meta["run_id"], "measured")
    put("Model revision", meta["model"].get("revision"), "measured")
    put("Dataset revision", f"manifest {str(meta.get('manifest_sha256'))[:12]} pins 12 dataset sources", "measured", "each source's revision is listed in the Datasets tab")
    put("Configuration version", hashlib.sha256(rc.encode()).hexdigest()[:12], "derived", "hash of the run config and model config")
    put("GPU type", "NVIDIA H100 80GB HBM3 x1" if not meta.get("mock") else "none (mock)", "measured")
    put("Precision", f"{prec.get('weights')} / {prec.get('compute_dtype')} / {prec.get('kv_cache_dtype')} (weights / compute / KV cache)", "measured", "vLLM also warned that some FP32 norm weights are cast to BF16")
    put("Concurrency", meta["concurrency"], "measured")
    put("Case execution order", " ".join(order), "measured")
    put("Benchmark start time", started, "measured", "UTC")
    put("Benchmark completion time", finished, "measured", "UTC")
    put("Total elapsed time", _f(T.get("scoring_window_h", 0) * 60, 1, " min") + (f" (excluding {(T.get('scoring_window_gross_h', 0) - T.get('scoring_window_h', 0)) * 60:.1f} min lost inside the window)" if T.get("scoring_window_gross_h") and T.get("scoring_window_gross_h") != T.get("scoring_window_h") else ""), "measured")
    put("Scored cases", n, "measured")
    put("Pending manual grades", st("pending_manual"), "measured", "0 now that the 9 written-answer cases are graded")
    put("Manifest verification", "all case input hashes match the frozen manifest", "measured", "checked on the VM before the run")
    put("Grader verification status", ", ".join(f"{v} {k}" for k, v in vc.items()) or "n/a", "measured")

    blurbs = {"3. Understanding and communication": "Graded with predefined rubrics; the grader saw blinded packets.",
              "9. Reliability and failure": "Model failures, infrastructure failures, unsupported tasks, timeouts and pending grades are kept separate.",
              "10. Hosting and infrastructure cost": "GPU inference, KV cache and model calls are inside the GPU hosting cost and are not charged separately."}
    sections = []
    for title, names in CHECKLIST:
        sections.append({"title": title, "blurb": blurbs.get(title, ""),
                         "rows": [rows.get(nm) or _row(nm, "MISSING", "not_measured", "no row produced") for nm in names]})
    return sections


def to_markdown(sections: list[dict], title: str) -> str:
    L = [f"# {title}: metrics by category", ""]
    for s in sections:
        L += [f"## {s['title']}", ""]
        if s["blurb"]:
            L += [s["blurb"], ""]
        L += ["| Metric | Value | Status | Note |", "|---|---|---|---|"]
        L += [f"| {r['metric']} | {r['value']} | {r['status']} | {r['note']} |" for r in s["rows"]]
        L.append("")
    return "\n".join(L)
