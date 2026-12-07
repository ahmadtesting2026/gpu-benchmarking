"""RepoTransBench grader: build the agent's Java translation and run public + hidden tests.

Reference procedure: RepoTransBench v1.0 target projects run `mvn clean test` (JUnit 5).
The hidden `original` test package is copied in only at grading time, into a copy of the
workspace in the grading directory. Success (RepoTransBench Success@1) requires the build to
succeed and every test to pass. Adaptation: Maven dependencies are resolved in a separate
container step (network on, dependency:go-offline only), then tests run offline
(`mvn -o test`, no network). There is no reference translation in the benchmark, so the
grader can only be verified negatively (an empty translation must fail).
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

from . import FAIL, INFRA, PASS, GradeContext, GradeResult

NAME = "repotrans_v1"


def surefire_counts(target: Path) -> tuple[int, int, int, int]:
    tests = fails = errors = skipped = 0
    for x in target.rglob("surefire-reports/TEST-*.xml"):
        head = x.read_text(errors="replace")[:2000]
        m = re.search(r'tests="(\d+)".*?', head)
        if m:
            tests += int(m.group(1))
        for name in ("failures", "errors", "skipped"):
            mm = re.search(rf'{name}="(\d+)"', head)
            if mm:
                v = int(mm.group(1))
                fails += v if name == "failures" else 0
                errors += v if name == "errors" else 0
                skipped += v if name == "skipped" else 0
    return tests, fails, errors, skipped


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    if ctx.workspace is None:
        return GradeResult(INFRA, NAME, reason="no workspace")
    d = ctx.grading_dir
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(ctx.workspace / "target", d / "target", ignore=shutil.ignore_patterns("target"))
    hidden_tests = ctx.hidden_path / "files" / "original_tests"
    for f in hidden_tests.rglob("*.java"):
        dest = d / "target" / f.relative_to(hidden_tests)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)
    if not (d / "target" / "pom.xml").exists():
        return GradeResult(FAIL, NAME, score=0.0, tests_passed=0, tests_total=ctx.hidden.get("hidden_test_files"),
                           reason="no pom.xml produced (build impossible)", duration_s=time.monotonic() - t0)
    image = ctx.settings.get("maven_image", "maven:3.9-eclipse-temurin-17")
    m2 = ctx.settings.get("maven_repo_dir")
    env_m2 = f"-Dmaven.repo.local={m2}" if m2 else ""
    # Step 1 (network on): resolve dependencies only.
    dep = ctx.sandbox.run(f"mvn -q -B {env_m2} -f target/pom.xml dependency:go-offline", d, timeout_s=900,
                          image=image, network=True)
    # Step 2 (network off): compile and run all tests.
    r = ctx.sandbox.run(f"mvn -B -o {env_m2} -f target/pom.xml test", d, timeout_s=ctx.hidden.get("test_timeout_s", 1200),
                        image=image)
    log = (r.stdout + r.stderr)[-6000:]
    if r.returncode == 125 and r.sandbox == "docker":
        return GradeResult(INFRA, NAME, reason="maven container failed to start", detail={"log": log})
    tests, fails, errors, skipped = surefire_counts(d / "target")
    passed = max(0, tests - fails - errors - skipped)
    ok = r.returncode == 0 and tests > 0 and fails == errors == 0
    reason = "all tests passed" if ok else ("build/compile failure" if tests == 0 else f"{fails + errors} tests failed")
    return GradeResult(PASS if ok else FAIL, NAME, score=(passed / tests) if tests else 0.0, tests_passed=passed,
                       tests_total=tests or None, reason=reason,
                       detail={"dependency_step_rc": dep.returncode, "log_tail": log, "skipped": skipped},
                       duration_s=time.monotonic() - t0)
