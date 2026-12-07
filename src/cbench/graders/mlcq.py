"""MLCQ code-smell grader.

Hidden labels: all MLCQ reviewer severities for the row's (sample_id, smell). The case label
is the lower median severity on the ordinal scale none < minor < major < critical.
Scoring rule (documented, fixed before scoring):
  pass  iff the model's predicted presence for the labelled smell (severity != none) equals
        the label's presence. 'n/a' is read as none. A missing/unparseable rating is a fail
        (malformed response).
  detail.exact_severity_match records the stricter 4-level agreement.
"""
from __future__ import annotations

import json
import re
import time

from . import FAIL, PASS, GradeContext, GradeResult, strip_reasoning

NAME = "mlcq_v1"
ORDER = ["none", "minor", "major", "critical"]


def aggregate(severities: list[str]) -> str:
    vals = sorted(ORDER.index(s) for s in severities)
    return ORDER[vals[(len(vals) - 1) // 2]]


def parse_prediction(text: str) -> dict | None:
    m = re.search(r"\{.*?\}", text, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return {str(k).strip().lower(): str(v).strip().lower() for k, v in obj.items()} if isinstance(obj, dict) else None


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    h = ctx.hidden
    smell = h["smell"]
    label = aggregate(h["severities"])
    pred = parse_prediction(strip_reasoning(ctx.attempt.get("final_text", "")))
    if pred is None or smell not in pred:
        return GradeResult(FAIL, NAME, score=0.0, tests_passed=0, tests_total=1, reason="malformed or missing rating",
                           detail={"label": label, "prediction": pred, "malformed": True}, duration_s=time.monotonic() - t0)
    p = pred[smell]
    p = "none" if p in ("n/a", "na", "not applicable") else p
    if p not in ORDER:
        return GradeResult(FAIL, NAME, score=0.0, tests_passed=0, tests_total=1, reason=f"invalid severity {p!r}",
                           detail={"label": label, "prediction": pred, "malformed": True}, duration_s=time.monotonic() - t0)
    ok = (p != "none") == (label != "none")
    return GradeResult(PASS if ok else FAIL, NAME, score=float(ok), tests_passed=int(ok), tests_total=1,
                       reason=f"predicted {p}, label {label}",
                       detail={"label": label, "reviewer_severities": h["severities"], "predicted": p,
                               "exact_severity_match": p == label, "all_predictions": pred},
                       duration_s=time.monotonic() - t0)
