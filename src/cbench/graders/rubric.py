"""Fixed case-specific rubric grader for repository Q&A, commit messages and module docs.

Rubric files (rubrics/<pilot_id>.yaml) are written and approved BEFORE scoring; their hash is
recorded in the frozen manifest. Scoring rule (identical for every rubric):

  score = sum(weight_i * met_i) / sum(weight_i)  -  0.1 * min(unsupported_claims, 3)
  pass  = score >= pass_threshold   (threshold stored in the rubric file)

`met_i` and `unsupported_claims` are decided by a human reviewer from a blinded packet.
An automatic keyword pre-score is stored as *provisional* only; the case stays
pending_manual until a grade is recorded with `cbench grade-manual`.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..util import load_yaml, sha256_file
from . import PENDING, GradeContext, GradeResult, strip_reasoning

NAME = "rubric_v1"


def load_rubric(path: Path) -> dict:
    r = load_yaml(path)
    assert "pass_threshold" in r and r.get("items"), f"rubric {path} needs pass_threshold and items"
    return r


def auto_prescore(rubric: dict, answer: str) -> dict:
    text = answer.lower()
    met = {}
    for it in rubric["items"]:
        groups = it.get("auto_keywords") or []
        if not groups:
            met[it["id"]] = None  # needs a human
            continue
        met[it["id"]] = all(any(re.search(re.escape(k.lower()), text) for k in g) for g in groups)
    known = [it for it in rubric["items"] if met[it["id"]] is not None]
    tw = sum(it.get("weight", 1) for it in known)
    score = sum(it.get("weight", 1) for it in known if met[it["id"]]) / tw if tw else None
    return {"met": met, "score": score}


def score_manual(rubric: dict, grade: dict) -> tuple[float, bool]:
    items = rubric["items"]
    tw = sum(it.get("weight", 1) for it in items)
    got = sum(it.get("weight", 1) for it in items if grade["items"].get(it["id"]))
    score = got / tw - 0.1 * min(int(grade.get("unsupported_claims", 0)), 3)
    score = max(0.0, round(score, 4))
    return score, score >= float(rubric["pass_threshold"])


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    rubric_path = Path(ctx.settings.get("rubrics_dir", "rubrics")) / f"{ctx.case['pilot_id']}.yaml"
    answer = strip_reasoning(ctx.attempt.get("final_text", ""))
    if not rubric_path.exists():
        return GradeResult(PENDING, NAME, reason=f"rubric {rubric_path} missing", detail={"answer_chars": len(answer)})
    rubric = load_rubric(rubric_path)
    pre = auto_prescore(rubric, answer)
    return GradeResult(PENDING, NAME, score=None, reason="awaiting blinded human rubric review",
                       detail={"provisional_auto_score": pre["score"], "provisional_met": pre["met"],
                               "rubric_sha256": sha256_file(rubric_path), "rubric_status": rubric.get("status"),
                               "pass_threshold": rubric["pass_threshold"], "answer_chars": len(answer),
                               "review_kind": "rubric"},
                       duration_s=time.monotonic() - t0)
