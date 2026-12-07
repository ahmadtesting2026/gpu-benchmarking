"""BigCodeBench (Instruct split) grader using the OFFICIAL evaluator code.

Runs, inside a no-network container, the official functions from the pinned
bigcode-project/bigcodebench checkout (commit BCB_COMMIT):
  1. `bigcodebench.sanitize.sanitize(raw_response, entry_point)`  -> the solution to test
  2. calibration (official default): code_prompt + "\\n    pass\\n" + solution
  3. `bigcodebench.eval.untrusted_check(...)` with the official default limits
     (max_as 30 GiB, max_data 30 GiB, max_stack 10 MiB, min_time_limit 1 s)
The checkout is copied (read-only use) into the grading directory; the image
(cbench-bcb:official) only supplies the Python dependencies of those modules.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from ..util import REPO_ROOT
from . import FAIL, INFRA, PASS, GradeContext, GradeResult, strip_reasoning

NAME = "bigcodebench_v1"
BCB_COMMIT = "09dd993f46c3fbf3a799465bb96d524edcb0b199"
DEFAULT_HARNESS = REPO_ROOT / "data" / "harness" / "bigcodebench"
IMAGE = "cbench-bcb:official"

RUNNER = '''import json, sys
sys.path.insert(0, "/work/_h")
from bigcodebench.sanitize import sanitize
from bigcodebench.eval import untrusted_check
case = json.load(open("/work/case.json"))
raw = open("/work/model_output.txt", encoding="utf-8").read()
solution = sanitize(raw, case["entry_point"])
solution = case["code_prompt"] + "\\n    pass\\n" + solution
stat, details = untrusted_check(solution, case["test"], case["entry_point"], 30 * 1024, 30 * 1024, 10,
                                min_time_limit=1, gt_time_limit=20.0)
print("CBENCH_RESULT " + json.dumps({"status": stat, "details": {k: str(v)[-600:] for k, v in details.items()}}))
'''


def harness_dir(settings: dict) -> Path:
    return Path(settings.get("bigcodebench_harness_dir") or DEFAULT_HARNESS)


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    h = harness_dir(ctx.settings)
    pkg = h / "bigcodebench"
    if not pkg.exists():
        return GradeResult(INFRA, NAME, reason=f"official BigCodeBench checkout missing at {h} (run ops/scripts/prepare_harnesses.sh)")
    if ctx.sandbox is None or ctx.sandbox.kind != "docker":
        return GradeResult(INFRA, NAME, reason="BigCodeBench grading needs the Docker sandbox")
    d = ctx.grading_dir
    d.mkdir(parents=True, exist_ok=True)
    if (d / "_h").exists():
        shutil.rmtree(d / "_h")
    shutil.copytree(pkg, d / "_h" / "bigcodebench", ignore=shutil.ignore_patterns("__pycache__"))
    (d / "model_output.txt").write_text(strip_reasoning(ctx.attempt.get("final_text", "")), encoding="utf-8")
    (d / "case.json").write_text(json.dumps({"entry_point": ctx.hidden["entry_point"], "code_prompt": ctx.hidden["code_prompt"],
                                             "test": ctx.hidden["test"]}), encoding="utf-8")
    (d / "runner.py").write_text(RUNNER, encoding="utf-8")
    image = ctx.hidden.get("image") or ctx.settings.get("bigcodebench_image", IMAGE)
    r = ctx.sandbox.run("python /work/runner.py 2>&1", d, timeout_s=ctx.hidden.get("timeout_s", 400), image=image)
    out = r.stdout + r.stderr
    if r.returncode == 125:
        return GradeResult(INFRA, NAME, reason="sandbox container failed to start", detail={"log": out[-3000:]})
    line = next((l for l in out.splitlines() if l.startswith("CBENCH_RESULT ")), None)
    if line is None:
        if r.timed_out:
            return GradeResult(FAIL, NAME, score=0.0, reason="timeout", detail={"log_tail": out[-3000:]}, duration_s=time.monotonic() - t0)
        return GradeResult(INFRA, NAME, reason="official evaluator produced no result", detail={"log_tail": out[-3000:]},
                           duration_s=time.monotonic() - t0)
    res = json.loads(line[len("CBENCH_RESULT "):])
    ok = res["status"] == "pass"
    return GradeResult(PASS if ok else FAIL, NAME, score=1.0 if ok else 0.0,
                       reason="official untrusted_check: pass" if ok else f"official untrusted_check: {res['status']}",
                       detail={"official_status": res["status"], "failing_tests": res["details"], "image": image,
                               "harness_commit": BCB_COMMIT, "sandbox": r.sandbox}, duration_s=time.monotonic() - t0)
