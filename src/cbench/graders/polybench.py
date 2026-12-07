"""SWE-PolyBench grader: apply the agent's patch to the pinned repo and run the issue's
fail-to-pass and pass-to-pass tests with the official harness.

Harness: amazon-science/SWE-PolyBench @ 87ffc60c (src/poly_bench_evaluation/run_evaluation.py),
pre-built instance images ghcr.io/timesler/swe-polybench.eval.x86_64.<id>:v1.1 where available.
The prediction is `git diff` of the agent workspace. Resolved iff every F2P and P2P test passes.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
import time

from . import FAIL, INFRA, PASS, GradeContext, GradeResult
from ._harness import git_diff, run_harness, x86_docker_ok

NAME = "polybench_v1"


def _resolved(result_dir, instance_id: str) -> tuple[bool | None, dict]:
    for p in list(result_dir.rglob(f"*{instance_id}*.json")) + list(result_dir.rglob("result.json")):
        try:
            data = json.loads(p.read_text())
        except Exception:
            continue
        node = data.get(instance_id, data) if isinstance(data, dict) else {}
        for key in ("resolved", "is_resolved", "passed"):
            if isinstance(node, dict) and isinstance(node.get(key), bool):
                return node[key], {"result_file": str(p), "result": node}
        if isinstance(data, dict) and isinstance(data.get("resolved"), list):
            return instance_id in data["resolved"], {"result_file": str(p)}
    return None, {}


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    h = ctx.hidden
    ok, why = x86_docker_ok(ctx.settings)
    if not ok:
        return GradeResult(INFRA, NAME, reason=why, detail={"needs": "x86_64"})
    if ctx.workspace is None:
        return GradeResult(INFRA, NAME, reason="no workspace to diff")
    patch = git_diff(ctx.workspace)
    d = Path(ctx.grading_dir).resolve()  # absolute: the harness runs with its own working directory
    d.mkdir(parents=True, exist_ok=True)
    (d / "model.patch").write_text(patch, encoding="utf-8")
    if not patch.strip():
        return GradeResult(FAIL, NAME, score=0.0, reason="empty patch (no edits)", duration_s=time.monotonic() - t0)
    with open(d / "preds.jsonl", "w") as f:
        f.write(json.dumps({"instance_id": h["instance_id"], "model_patch": patch}) + "\n")
    # One-row dataset in the published CSV schema so the harness evaluates only this instance.
    row = h["dataset_row"]
    with open(d / "dataset.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        w.writeheader()
        w.writerow(row)
    harness = ctx.settings.get("polybench_harness_dir")
    py = ctx.settings.get("polybench_python", "python3")
    if not harness:
        return GradeResult(INFRA, NAME, reason="polybench_harness_dir not configured (ops/scripts/prepare_harnesses.sh)")
    cmd = [py, f"{harness}/src/poly_bench_evaluation/run_evaluation.py", "--dataset-path", str(d / "dataset.csv"),
           "--predictions-path", str(d / "preds.jsonl"), "--result-path", str(d / "eval_logs"),
           "--num-threads", "1", "--repo-path", ctx.settings.get("polybench_repo_cache", str(d / "repos"))]
    rc, log, dur, timed_out = run_harness(cmd, d, ctx.settings.get("harness_timeout_s", 3600))
    (d / "harness.log").write_text(log)
    resolved, info = _resolved(d, h["instance_id"])
    if resolved is None:
        return GradeResult(INFRA, NAME, reason="harness produced no result" + (" (timeout)" if timed_out else ""),
                           detail={"rc": rc, "log_tail": log[-3000:]}, duration_s=time.monotonic() - t0)
    return GradeResult(PASS if resolved else FAIL, NAME, score=float(resolved),
                       reason="resolved (F2P and P2P pass)" if resolved else "not resolved",
                       detail={**info, "patch_lines": patch.count("\n"), "harness_s": round(dur, 1)},
                       duration_s=time.monotonic() - t0)
