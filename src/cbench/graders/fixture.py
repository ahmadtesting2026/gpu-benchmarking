"""Graders for the synthetic fixtures used by tests and mock runs (not benchmark cases)."""
from __future__ import annotations

import shutil
import time

from . import FAIL, INFRA, PASS, GradeContext, GradeResult, extract_code, strip_reasoning


def _run_tests(ctx: GradeContext, files: dict[str, str], test_name: str, name: str) -> GradeResult:
    t0 = time.monotonic()
    d = ctx.grading_dir
    d.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(content, encoding="utf-8")
    (d / test_name).write_text(ctx.hidden["tests"], encoding="utf-8")
    r = ctx.sandbox.run(f"python {test_name}", d, timeout_s=ctx.hidden.get("timeout_s", 30),
                        image=ctx.settings.get("python_image", "python:3.12-slim"))
    detail = {"returncode": r.returncode, "stdout": r.stdout[-2000:], "stderr": r.stderr[-2000:],
              "sandbox": r.sandbox, "timed_out": r.timed_out}
    if r.returncode == 125 and r.sandbox == "docker":
        return GradeResult(INFRA, name, reason="sandbox container failed to start", detail=detail,
                           duration_s=time.monotonic() - t0)
    ok = r.returncode == 0 and not r.timed_out
    return GradeResult(PASS if ok else FAIL, name, score=1.0 if ok else 0.0, tests_passed=int(ok), tests_total=1,
                       reason="hidden tests passed" if ok else ("timeout" if r.timed_out else "hidden tests failed"),
                       detail=detail, duration_s=time.monotonic() - t0)


def grade_python(ctx: GradeContext) -> GradeResult:
    code = extract_code(strip_reasoning(ctx.attempt.get("final_text", "")))
    return _run_tests(ctx, {"solution.py": code}, "test_hidden.py", "fixture_python_v1")


def grade_agent(ctx: GradeContext) -> GradeResult:
    if ctx.workspace is None:
        return GradeResult(INFRA, "fixture_agent_v1", reason="no workspace")
    files = {}
    for p in ctx.workspace.rglob("*"):
        if p.is_file():
            files[str(p.relative_to(ctx.workspace))] = p.read_text(encoding="utf-8", errors="replace")
    if ctx.grading_dir.exists():
        shutil.rmtree(ctx.grading_dir)
    return _run_tests(ctx, files, "test_hidden.py", "fixture_agent_v1")
