"""SWT-bench grader: the generated tests must fail on the buggy revision and pass after the
gold fix ("fail-to-pass"), without breaking existing tests.

Harness: logic-star-ai/swt-bench @ be12d4c8, unit-test mode. Per the harness README the evaluation runs against
the ORIGINAL SWE-bench dataset with --filter_swt (default princeton-nlp/SWE-bench_Verified; setting
swtbench_eval_dataset). The prompt-formatted dataset (eth-sri/..._zsp) is used only to build prompts: its `patch`
column is the formatted gold TEST patch, which breaks the harness's post-fix state.
  python -m src.main --dataset_name princeton-nlp/SWE-bench_Verified --filter_swt \
     --predictions_path preds.jsonl --instance_ids <id> --patch_types custom --run_id <run>
The zero-shot-plus prompt asks for the harness's "custom-diff" format, so the full model
output is passed as model_patch with --patch_types custom (the harness extracts the diff).
"""
from __future__ import annotations

import json
from pathlib import Path
import time

from . import FAIL, INFRA, PASS, GradeContext, GradeResult, strip_reasoning
from ._harness import run_harness, x86_docker_ok

NAME = "swtbench_v1"
EVAL_DATASET = "princeton-nlp/SWE-bench_Verified"


def _parse(d, instance_id: str, run_id: str | None = None) -> tuple[bool | None, dict]:
    """Reads the harness result file(s) for THIS run only (files are named <model>.<run_id>.json). Scanning every
    file in the folder would pick up a stale result from an earlier run of the same instance."""
    for p in sorted(d.rglob("*.json"), key=lambda q: q.stat().st_mtime, reverse=True):
        if run_id is not None and f".{run_id}." not in p.name and not p.name.endswith(f".{run_id}.json"):
            continue
        try:
            data = json.loads(p.read_text())
        except Exception:
            continue
        if isinstance(data, dict):
            node = data.get(instance_id) if instance_id in data else data
            if isinstance(node, dict):
                for key in ("resolved", "success", "f2p_success"):
                    if isinstance(node.get(key), bool):
                        return node[key], {"result_file": str(p), "result": node}
            for key in ("resolved_ids", "successful_ids", "resolved"):
                if isinstance(data.get(key), list) and data.get(key) is not None:
                    return instance_id in data[key], {"result_file": str(p)}
    return None, {}


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    h = ctx.hidden
    ok, why = x86_docker_ok(ctx.settings)
    if not ok:
        return GradeResult(INFRA, NAME, reason=why, detail={"needs": "x86_64"})
    output = strip_reasoning(ctx.attempt.get("final_text", ""))
    if "diff" not in output:
        return GradeResult(FAIL, NAME, score=0.0, reason="no custom-diff block in output",
                           detail={"malformed": True}, duration_s=time.monotonic() - t0)
    d = Path(ctx.grading_dir).resolve()  # absolute: the harness runs with its own working directory
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "preds.jsonl", "w") as f:
        f.write(json.dumps({"instance_id": h["instance_id"], "model_name_or_path": "cbench",
                            "model_patch": output, "full_output": output}) + "\n")
    harness = ctx.settings.get("swtbench_harness_dir")
    py = ctx.settings.get("swtbench_python", "python3")
    if not harness:
        return GradeResult(INFRA, NAME, reason="swtbench_harness_dir not configured (ops/scripts/prepare_harnesses.sh)")
    run_id = f"cbench_{ctx.case['pilot_id']}_{int(time.time())}"
    eval_ds = ctx.settings.get("swtbench_eval_dataset", EVAL_DATASET)
    cmd = [py, "-m", "src.main", "--dataset_name", eval_ds, "--filter_swt", "--predictions_path", str(d / "preds.jsonl"),
           "--instance_ids", h["instance_id"], "--patch_types", "custom", "--max_workers", "1", "--run_id", run_id]
    rc, log, dur, timed_out = run_harness(cmd, Path(harness), ctx.settings.get("harness_timeout_s", 3600))
    (d / "harness.log").write_text(log)
    resolved, info = _parse(Path(harness) / "evaluation_results", h["instance_id"], run_id)
    if resolved is None:
        return GradeResult(INFRA, NAME, reason="harness produced no result" + (" (timeout)" if timed_out else ""),
                           detail={"rc": rc, "log_tail": log[-3000:], "run_id": run_id}, duration_s=time.monotonic() - t0)
    return GradeResult(PASS if resolved else FAIL, NAME, score=float(resolved),
                       reason="generated test is fail-to-pass" if resolved else "generated test is not fail-to-pass",
                       detail={**info, "run_id": run_id, "harness_s": round(dur, 1)}, duration_s=time.monotonic() - t0)
