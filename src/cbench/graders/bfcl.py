"""BFCL multi-turn grader using the official checker from bfcl-eval==2026.3.23.

Decoding and checking follow eval_runner.multi_turn_runner: per turn, each step's model
response is decoded with convert_to_function_call (undecodable steps skipped), then
multi_turn_checker compares executed state and responses against the ground truth.
A force-terminated inference (step limit / time / context) is invalid, as in BFCL.
"""
from __future__ import annotations

import time

from . import FAIL, PASS, GradeContext, GradeResult

NAME = "bfcl_v1"


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    from bfcl_eval.eval_checker.multi_turn_eval.multi_turn_checker import multi_turn_checker
    from bfcl_eval.eval_checker.multi_turn_eval.multi_turn_utils import is_empty_execute_response
    from bfcl_eval.model_handler.utils import convert_to_function_call

    gt = ctx.hidden["ground_truth"]
    extra = ctx.attempt.get("extra", {})
    results = extra.get("bfcl_model_result") or []
    entry = ctx.visible["bfcl_entry"]
    if extra.get("bfcl_force_quit") or len(results) != len(gt):
        return GradeResult(FAIL, NAME, score=0.0, reason="multi_turn:force_terminated",
                           detail={"turns_completed": len(results), "turns_expected": len(gt),
                                   "termination": ctx.attempt.get("termination")}, duration_s=time.monotonic() - t0)
    decoded_all = []
    for turn in results:
        decoded_turn = []
        for step in turn:
            try:
                if isinstance(step, str):
                    raise ValueError("text response")
                dec = convert_to_function_call(step)
                if is_empty_execute_response(dec):
                    continue
                decoded_turn.append(dec)
            except Exception:
                continue
        decoded_all.append(decoded_turn)
    namespace = f"cbench_grade_{ctx.case['pilot_id']}_{int(time.time() * 1000)}"
    res = multi_turn_checker(decoded_all, gt, entry, entry["id"].rsplit("_", 1)[0], namespace)
    ok = bool(res.get("valid"))
    return GradeResult(PASS if ok else FAIL, NAME, score=float(ok),
                       reason="valid" if ok else res.get("error_type", "invalid"),
                       detail={"error_message": str(res.get("error_message", ""))[:1500],
                               "decoded_calls": decoded_all}, duration_s=time.monotonic() - t0)
