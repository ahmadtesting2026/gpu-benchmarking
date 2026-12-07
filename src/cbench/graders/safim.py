"""SAFIM grader (block, control-flow and API completion).

Reference procedure: gonglinyuan/safim evaluate.py @ 95432865:
  * if the problem has unit tests: completion == ground_truth -> PASSED, else execute
    eval_prompt with {{completion}} substituted against the unit tests (ExecEval);
  * otherwise (API split): syntax_match(completion, ground_truth, lang) — whitespace-
    insensitive string match, or Python AST call-argument match.
Execution path: if settings.safim_execeval_url is set, the OFFICIAL exec_utils.run_test from the pinned
checkout runs against a live ExecEval service (ops/scripts/execeval.sh); otherwise the fallback below.
Adaptations of the fallback (documented in docs/adaptations.md):
  * ExecEval's HTTP daemon is replaced by a direct compile+run in a no-network container
    (gcc image for C++, `-std=c++17 -O2`, 2 s per test default); output compared after
    normalising line endings and trailing whitespace per line, as ExecEval does for exact checks.
  * Post-processing: first fenced code block is used (SAFIM's `extract_code` post-processor).
"""
from __future__ import annotations

import ast
import json
import re
import time

from . import FAIL, INFRA, PASS, UNSUPPORTED, GradeContext, GradeResult, extract_code, strip_reasoning

NAME = "safim_v1"


def _function_call_params(node):
    return [ast.dump(a) for a in node.args], {kw.arg: ast.dump(kw.value) for kw in node.keywords}


def syntax_match(code1: str, code2: str, lang: str) -> bool:
    """Verbatim port of safim/evaluate.py:syntax_match."""
    code1 = re.sub(r"\s+", "", code1).strip()
    code2 = re.sub(r"\s+", "", code2).strip()
    if lang == "python":
        try:
            t1, t2 = ast.parse(code1, mode="eval"), ast.parse(code2, mode="eval")
            if isinstance(t1.body, ast.Call) and isinstance(t2.body, ast.Call):
                return _function_call_params(t1.body) == _function_call_params(t2.body)
        except Exception:
            pass
    return code1 == code2


def _norm(s: str) -> str:
    return "\n".join(line.rstrip() for line in s.replace("\r\n", "\n").strip().split("\n"))


def completion_from(text: str) -> str:
    code = extract_code(strip_reasoning(text), prefer=("cpp", "c++", "java", "python", "csharp", "c#", ""))
    return code.strip("\n")


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    h = ctx.hidden
    completion = completion_from(ctx.attempt.get("final_text", ""))
    tests = h.get("unit_tests") or []
    if isinstance(tests, str):
        tests = json.loads(tests)
    if not tests:
        ok = syntax_match(completion, h["ground_truth"], h["lang"])
        return GradeResult(PASS if ok else FAIL, NAME, score=float(ok), tests_passed=int(ok), tests_total=1,
                           reason="EXACT_MATCH" if ok else "WRONG_ANSWER (syntax match)",
                           detail={"completion": completion[:2000], "method": "syntax_match"},
                           duration_s=time.monotonic() - t0)
    if completion == h["ground_truth"]:
        return GradeResult(PASS, NAME, score=1.0, tests_passed=len(tests), tests_total=len(tests),
                           reason="PASSED (identical to ground truth)", duration_s=time.monotonic() - t0)
    url = ctx.settings.get("safim_execeval_url")
    if url:
        return _grade_execeval(ctx, h, completion, tests, url, t0)
    if h["lang"] != "cpp":
        return GradeResult(UNSUPPORTED, NAME, reason=f"execution for lang={h['lang']} not implemented in pilot")
    d = ctx.grading_dir
    d.mkdir(parents=True, exist_ok=True)
    (d / "main.cpp").write_text(h["eval_prompt"].replace("{{completion}}", completion), encoding="utf-8")
    for i, t in enumerate(tests):
        (d / f"in{i}.txt").write_text(t["input"], encoding="utf-8")
    per_test = int(h.get("time_limit_s", 2))
    script = "g++ -std=c++17 -O2 -o main main.cpp 2> compile.log || { echo COMPILATION_ERROR; exit 3; }; "
    script += " ".join(f"timeout {per_test} ./main < in{i}.txt > out{i}.txt 2>/dev/null; echo \"rc{i}=$?\";"
                       for i in range(len(tests)))
    r = ctx.sandbox.run(script, d, timeout_s=60 + per_test * len(tests), image=ctx.settings.get("cpp_image", "gcc:13"))
    if r.returncode == 125 and r.sandbox == "docker":
        return GradeResult(INFRA, NAME, reason="sandbox container failed to start", detail={"stderr": r.stderr[-2000:]})
    if "COMPILATION_ERROR" in r.stdout:
        log = (d / "compile.log").read_text(errors="replace") if (d / "compile.log").exists() else ""
        return GradeResult(FAIL, NAME, score=0.0, tests_passed=0, tests_total=len(tests), reason="COMPILATION_ERROR",
                           detail={"compile_log": log[-3000:], "completion": completion[:2000]},
                           duration_s=time.monotonic() - t0)
    passed, outcomes = 0, []
    for i, t in enumerate(tests):
        rc = re.search(rf"rc{i}=(\d+)", r.stdout)
        rc = int(rc.group(1)) if rc else -1
        got = (d / f"out{i}.txt").read_text(errors="replace") if (d / f"out{i}.txt").exists() else ""
        expected = t["output"] if isinstance(t["output"], list) else [t["output"]]
        if rc == 124:
            outcomes.append("TIME_LIMIT_EXCEEDED")
        elif rc != 0:
            outcomes.append("RUNTIME_ERROR")
        elif any(_norm(got) == _norm(e) for e in expected):
            outcomes.append("PASSED")
            passed += 1
        else:
            outcomes.append("WRONG_ANSWER")
    ok = passed == len(tests)
    return GradeResult(PASS if ok else FAIL, NAME, score=passed / len(tests), tests_passed=passed, tests_total=len(tests),
                       reason="PASSED" if ok else next(o for o in outcomes if o != "PASSED"),
                       detail={"outcomes": outcomes, "completion": completion[:2000]},
                       duration_s=time.monotonic() - t0)


SAFIM_COMMIT = "95432865d458d86458cfaff05fc8e6893dd20ff1"


def _official_exec_utils(settings: dict):
    """Imports exec_utils.py from the pinned official checkout (needs only `requests`)."""
    import importlib.util
    from pathlib import Path

    from ..util import REPO_ROOT

    path = Path(settings.get("safim_harness_dir") or REPO_ROOT / "data" / "harness" / "safim") / "exec_utils.py"
    spec = importlib.util.spec_from_file_location("safim_official_exec_utils", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _grade_execeval(ctx: GradeContext, h: dict, completion: str, tests: list, url: str, t0: float) -> GradeResult:
    """Official procedure: exec_utils.run_test against a running ExecEval service (see ops/scripts/execeval.sh)."""
    try:
        eu = _official_exec_utils(ctx.settings)
        eu.execeval = eu.APICommunication(server_url=url)
        problem = {"task_id": ctx.case["pilot_id"], "eval_prompt": h["eval_prompt"], "lang": h["lang"], "unit_tests": tests}
        result, passed = eu.run_test(problem, {"task_id": ctx.case["pilot_id"], "completion": completion})
    except Exception as ex:  # service down, checkout missing, ...
        return GradeResult(INFRA, NAME, reason=f"ExecEval grading unavailable: {type(ex).__name__}: {ex}")
    outcomes = [o.get("exec_outcome") for o in result] if isinstance(result, list) else [str(result)]
    return GradeResult(PASS if passed else FAIL, NAME, score=(sum(o == "PASSED" for o in outcomes) / len(tests)) if tests else 0.0,
                       tests_passed=sum(o == "PASSED" for o in outcomes), tests_total=len(tests),
                       reason="PASSED (ExecEval)" if passed else (next((o for o in outcomes if o != "PASSED"), "FAILED") + " (ExecEval)"),
                       detail={"outcomes": outcomes, "method": "official exec_utils.run_test", "harness_commit": SAFIM_COMMIT,
                               "completion": completion[:2000]}, duration_s=time.monotonic() - t0)
