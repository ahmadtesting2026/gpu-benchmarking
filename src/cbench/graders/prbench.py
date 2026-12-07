"""SWE-PRBench review grader.

Official SWE-PRBench scoring uses an LLM judge (GPT-5.2) to match model comments to human
comments. No paid judge is used in this pilot, so the documented adaptation is:
  1. automatic candidate matching by location: same file path and, when both lines are
     known, |line difference| <= 10 (file-only when the human comment has no line);
  2. a blinded human reviewer confirms which human comments are semantically identified
     by at least one model comment.
Pass rule (fixed before scoring): pass iff >= 1 substantive human comment is confirmed as
identified. Score = confirmed / substantive comments (detection rate over substantive comments).
Until the reviewer records a grade the case is pending_manual.
"""
from __future__ import annotations

import json
import re
import time

from . import FAIL, PENDING, GradeContext, GradeResult, strip_reasoning

NAME = "prbench_v1"
LINE_TOL = 10


def parse_comments(text: str) -> list[dict] | None:
    m = re.search(r"\[.*\]", text, flags=re.S)
    if not m:
        return None
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(arr, list):
        return None
    out = []
    for c in arr:
        if isinstance(c, dict) and c.get("comment"):
            line = c.get("line")
            out.append({"file": str(c.get("file") or "").lstrip("./"),
                        "line": line if isinstance(line, int) else None, "comment": str(c["comment"])})
    return out


def location_candidates(human: list[dict], model: list[dict]) -> dict[str, list[int]]:
    cands: dict[str, list[int]] = {}
    for h in human:
        hf = (h.get("file") or "").lstrip("./")
        for j, mc in enumerate(model):
            if not hf or mc["file"] != hf:
                continue
            if h.get("line") is None or mc["line"] is None or abs(h["line"] - mc["line"]) <= LINE_TOL:
                cands.setdefault(h["comment_id"], []).append(j)
    return cands


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    human = ctx.hidden["substantive_comments"]
    model = parse_comments(strip_reasoning(ctx.attempt.get("final_text", "")))
    if model is None:
        return GradeResult(FAIL, NAME, score=0.0, reason="malformed response (no JSON array of comments)",
                           detail={"malformed": True}, duration_s=time.monotonic() - t0)
    if not model:
        return GradeResult(FAIL, NAME, score=0.0, reason="model left no review comments",
                           detail={"model_comments": []}, duration_s=time.monotonic() - t0)
    cands = location_candidates(human, model)
    return GradeResult(PENDING, NAME, reason="awaiting blinded human match confirmation",
                       detail={"model_comments": model, "location_candidates": cands,
                               "provisional_location_matches": len(cands), "substantive_total": len(human),
                               "review_kind": "prbench"},
                       duration_s=time.monotonic() - t0)


def score_manual(ctx_hidden: dict, grade_entry: dict) -> tuple[float, bool]:
    total = len(ctx_hidden["substantive_comments"])
    confirmed = len(set(grade_entry.get("matched_human_comment_ids", [])))
    return (confirmed / total if total else 0.0), confirmed >= 1
