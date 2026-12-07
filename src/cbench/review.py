"""Blinded human-review packets and manual grade recording.

Packets are written to <run>/review/packets/<blind_id>.md without the model name, run id or
timing. The blind_id -> (run, pilot id, attempt) mapping lives in <run>/review/map.json, which
the reviewer should not open. Grades are recorded in <run>/review/grades.json via
`cbench grade-manual`, which then updates the case status from pending_manual to pass/fail.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path

from .graders import strip_reasoning
from .util import atomic_write_json, atomic_write_text, load_json, load_yaml, now_iso


def _map_path(store) -> Path:
    return store.dir / "review" / "map.json"


def write_packet(store, case: dict, visible: dict, out, grade) -> str:
    mp = _map_path(store)
    mapping = load_json(mp) if mp.exists() else {}
    blind = f"R{secrets.token_hex(4)}"
    kind = grade.detail.get("review_kind")
    pid = case["pilot_id"]
    hidden = load_json(Path(store.load_meta()["run_config"]["hidden_dir"]) / pid / "hidden.json")
    answer = strip_reasoning(out.final_text or "")
    lines = [f"# Review packet {blind}", "", f"Task type: {case['subtask']}", ""]
    if kind == "rubric":
        rubric = load_yaml(Path(store.load_meta()["run_config"].get("rubrics_dir", "rubrics")) / f"{pid}.yaml")
        lines += ["## Task given to the model", "", "```", json.dumps(visible["prompt"], indent=1, ensure_ascii=False)[:6000], "```", "",
                  "## Reference (hidden from the model)", "", hidden.get("reference", "")[:8000], "",
                  "## Candidate answer", "", answer[:20000] or "(empty)", "",
                  f"## Rubric (pass threshold {rubric['pass_threshold']})", ""]
        for it in rubric["items"]:
            lines.append(f"- [{it['id']}] (weight {it.get('weight', 1)}, {it['kind']}) {it['text']}")
        lines += ["", "Record: for each item id true/false, plus the number of unsupported or incorrect claims.",
                  f"Example: cbench grade-manual --run-dir {store.dir} --packet {blind} "
                  f"--items '{json.dumps({it['id']: True for it in rubric['items']})}' --unsupported-claims 0"]
    elif kind == "prbench":
        lines += ["## Human reviewer comments (ground truth)", ""]
        for c in hidden["substantive_comments"]:
            lines.append(f"- **{c['comment_id']}** `{c.get('file')}`:{c.get('line')} — {c['body'][:800]}")
        lines += ["", "## Candidate review comments", ""]
        for j, c in enumerate(grade.detail.get("model_comments", [])):
            lines.append(f"- **m{j}** `{c['file']}`:{c['line']} — {c['comment'][:800]}")
        lines += ["", f"Location-based candidates (automatic, provisional): {json.dumps(grade.detail.get('location_candidates'))}",
                  "", "Record which human comment ids are identified (same issue) by at least one candidate comment.",
                  f"Example: cbench grade-manual --run-dir {store.dir} --packet {blind} --matched c_1"]
    atomic_write_text(store.dir / "review" / "packets" / f"{blind}.md", "\n".join(lines) + "\n")
    mapping[blind] = {"pilot_id": pid, "kind": kind, "created_at": now_iso()}
    atomic_write_json(mp, mapping)
    return blind


def record_grade(store, blind: str, items: dict | None = None, unsupported_claims: int = 0,
                 matched: list[str] | None = None, reviewer: str = "anonymous") -> dict:
    from .graders import prbench, rubric

    mapping = load_json(_map_path(store))
    if blind not in mapping:
        raise KeyError(f"unknown packet {blind}")
    pid, kind = mapping[blind]["pilot_id"], mapping[blind]["kind"]
    meta = store.load_meta()
    rec = store.load_result(pid)
    if rec is None or rec["status"] != "pending_manual":
        raise RuntimeError(f"{blind}: case is not pending manual review (status={rec and rec['status']})")
    if kind == "rubric":
        rb = rubric.load_rubric(Path(meta["run_config"].get("rubrics_dir", "rubrics")) / f"{pid}.yaml")
        missing = [it["id"] for it in rb["items"] if it["id"] not in (items or {})]
        if missing:
            raise ValueError(f"grade missing rubric items: {missing}")
        entry = {"items": items, "unsupported_claims": unsupported_claims}
        score, ok = rubric.score_manual(rb, entry)
    else:
        hidden = load_json(Path(meta["run_config"]["hidden_dir"]) / pid / "hidden.json")
        valid = {c["comment_id"] for c in hidden["substantive_comments"]}
        bad = set(matched or []) - valid
        if bad:
            raise ValueError(f"unknown human comment ids {bad}")
        entry = {"matched_human_comment_ids": sorted(set(matched or []))}
        score, ok = prbench.score_manual(hidden, entry)
    gp = store.dir / "review" / "grades.json"
    grades = load_json(gp) if gp.exists() else {}
    grades[blind] = {**entry, "score": score, "pass": ok, "reviewer": reviewer, "graded_at": now_iso()}
    atomic_write_json(gp, grades)
    rec["grade"] = {**(rec.get("grade") or {}), "score": score, "manual": grades[blind],
                    "reason": "manual review: pass" if ok else "manual review: below threshold"}
    rec["status"] = "pass" if ok else "fail_model"
    store.update_result(pid, rec, reason=f"manual grade {blind}")
    return rec
