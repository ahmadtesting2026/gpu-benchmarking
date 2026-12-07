"""resolve -> prepare -> freeze -> verify for the pilot manifest.

`decisions.yaml` holds the human decisions needed before the final freeze (replacements,
approved adaptations, sort order, rubric approval). Nothing in the selection is changed
silently: every decision is recorded there and copied into the frozen manifest.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .. import CATEGORIES
from ..util import REPO_ROOT, atomic_write_json, atomic_write_text, load_json, load_yaml, now_iso, sha256_file, sha256_obj
from .build import HIDDEN, build_case, prepare_item, write_case_files
from .sources import SOURCES

MANIFEST_DIR = REPO_ROOT / "manifest"


def load_decisions() -> dict:
    p = MANIFEST_DIR / "decisions.yaml"
    return (load_yaml(p) or {}) if p.exists() else {}


def apply_replacements(selection: list[dict], decisions: dict) -> list[dict]:
    reps = (decisions.get("replacements") or {})
    out = []
    for sel in selection:
        r = reps.get(sel["pilot_id"])
        if r and r.get("approved"):
            sel = {**sel, **{k: v for k, v in r.items() if k in ("position", "native_id", "config", "split", "source")},
                   "replaced_from": {k: sel.get(k) for k in ("source", "config", "split", "position", "native_id")},
                   "replacement_reason": r.get("reason")}
        out.append(sel)
    return out


def resolve(prepare: bool = True, only: list[str] | None = None, log=print) -> dict:
    selection = load_yaml(MANIFEST_DIR / "pilot_selection.yaml")["cases"]
    decisions = load_decisions()
    selection = apply_replacements(selection, decisions)
    prior = load_json(MANIFEST_DIR / "resolution_log.json") if (MANIFEST_DIR / "resolution_log.json").exists() else {"cases": {}}
    results = dict(prior.get("cases", {}))
    for sel in selection:
        pid = sel["pilot_id"]
        if only and pid not in only:
            continue
        log(f"[resolve] {pid} {sel['source']} {sel.get('config') or ''} {sel.get('position', sel.get('native_id'))}")
        try:
            built = build_case(sel)
        except Exception as ex:  # network or upstream failure: flag, don't crash the whole resolve
            results[pid] = {"entry": {"pilot_id": pid, "category": sel["category"], "subtask": sel["subtask"],
                                      "support_status": "blocked", "source": {"name": sel["source"]}},
                            "flags": [{"code": "resolve_error", "severity": "blocker", "message": f"{type(ex).__name__}: {ex}"}],
                            "prepare": []}
            log(f"   ! {type(ex).__name__}: {ex}")
            continue
        prep_results = []
        if prepare and built["entry"]["support_status"] != "blocked":
            for item in built["prepare"]:
                r = prepare_item(item, log)
                if item["kind"] == "repotrans" and r.get("ok"):
                    tests = r.pop("hidden_tests")
                    for rel, data in tests.items():
                        out = HIDDEN / pid / "files" / "original_tests" / rel
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_bytes(data)
                    built["hidden"]["hidden_test_files"] = len(tests)
                    tgt = Path(r["dest"]) / "target"
                    built["visible"]["prompt"]["public_test_files"] = sorted(
                        str(p.relative_to(tgt)) for p in tgt.rglob("*.java"))
                if not r.get("ok"):
                    built["flags"].append({"code": "prepare_failed", "severity": "blocker",
                                           "message": f"{item['kind']}: {r.get('error')}"})
                prep_results.append({"kind": item["kind"], **{k: v for k, v in r.items() if k != "hidden_tests"}})
        if built["entry"]["support_status"] != "blocked":
            built["entry"]["input_hash"] = write_case_files(pid, built)
            built["entry"]["hidden_hash"] = sha256_obj(built["hidden"])
        if sel.get("replaced_from"):
            built["entry"]["replaced_from"] = sel["replaced_from"]
            built["entry"]["replacement_reason"] = sel.get("replacement_reason")
        results[pid] = {"entry": built["entry"], "flags": built["flags"], "prepare": prep_results}
    log_doc = {"resolved_at": now_iso(), "sources": SOURCES, "cases": results}
    atomic_write_json(MANIFEST_DIR / "resolution_log.json", log_doc)
    return log_doc


def _limits_for(entry: dict, run_cfg: dict, decisions: dict) -> dict:
    lim = dict(run_cfg["limits"])
    lim.update((run_cfg.get("limits_by_mode") or {}).get(entry["mode"], {}))
    ad = (decisions.get("adaptations") or {}).get(entry["pilot_id"]) or {}
    if ad.get("approved") and ad.get("limits"):
        lim.update(ad["limits"])
    return lim


def freeze(run_cfg: dict, final: bool = False, log=print) -> dict:
    res = load_json(MANIFEST_DIR / "resolution_log.json")
    decisions = load_decisions()
    order = [c["pilot_id"] for c in load_yaml(MANIFEST_DIR / "pilot_selection.yaml")["cases"]]
    cases, problems = [], []
    for pid in order:
        r = res["cases"].get(pid)
        if not r:
            problems.append(f"{pid}: not resolved")
            continue
        e = dict(r["entry"])
        e["flags"] = r["flags"]
        if e.get("mode"):
            e["limits"] = _limits_for(e, run_cfg, decisions)
        ad = (decisions.get("adaptations") or {}).get(pid)
        if ad:
            e["adaptation"] = ad
        rub = REPO_ROOT / "rubrics" / f"{pid}.yaml"
        if e.get("grader") == "rubric_v1":
            if rub.exists():
                e["rubric_sha256"] = sha256_file(rub)
                e["rubric_status"] = (load_yaml(rub) or {}).get("status", "draft")
            else:
                e["rubric_status"] = "missing"
        blockers = [f for f in r["flags"] if f["severity"] == "blocker"]
        undecided = [f for f in r["flags"] if f["severity"] == "decision" and not (decisions.get("decided") or {}).get(f"{pid}:{f['code']}")]
        if blockers:
            problems.append(f"{pid}: blocker(s) {[b['code'] for b in blockers]}")
        if undecided:
            problems.append(f"{pid}: decision needed {[d['code'] for d in undecided]}")
        if e.get("grader") == "rubric_v1" and e.get("rubric_status") != "approved":
            problems.append(f"{pid}: rubric not approved ({e.get('rubric_status')})")
        for f in r["flags"]:
            if f["code"] == "context_over_limit" and not (ad and ad.get("approved")):
                problems.append(f"{pid}: context adaptation not approved")
        cases.append(e)
    counts = Counter(c["category"] for c in cases)
    ids = [c["pilot_id"] for c in cases]
    natives = [(c["source"].get("name"), c["source"].get("config"), c["source"].get("native_id")) for c in cases
               if c["source"].get("native_id")]
    if len(set(ids)) != len(ids) or len(ids) != 40:
        problems.append(f"expected 40 distinct pilot ids, got {len(set(ids))}")
    if len(set(natives)) != len(natives):
        problems.append("duplicate source records")
    for cat in CATEGORIES:
        if counts.get(cat, 0) != 10:
            problems.append(f"category {cat}: {counts.get(cat, 0)} cases (expected 10)")
    if final and problems:
        raise SystemExit("final freeze refused:\n  " + "\n  ".join(problems))
    body = {"name": "coding-benchmark-pilot-40", "schema": 1, "frozen_at": now_iso(),
            "freeze_status": "final" if not problems else "provisional",
            "open_items": problems, "decisions": decisions, "category_counts": dict(counts),
            "evaluator_pins": {k: v.get("evaluator") for k, v in SOURCES.items() if v.get("evaluator")},
            "selection_sha256": sha256_file(MANIFEST_DIR / "pilot_selection.yaml"),
            "membership_note": "Pilot IDs U01-A10 identify pilot cases; source.native_id + record_sha256 allow membership checks against the main benchmark.",
            "cases": cases}
    body["manifest_sha256"] = sha256_obj(body)
    atomic_write_json(MANIFEST_DIR / "pilot_manifest.frozen.json", body)
    log(f"[freeze] wrote manifest ({body['freeze_status']}, {len(problems)} open items)")
    return body


def verify(manifest_path: Path | None = None) -> dict:
    m = load_json(manifest_path or MANIFEST_DIR / "pilot_manifest.frozen.json")
    body = {k: v for k, v in m.items() if k != "manifest_sha256"}
    ok_hash = sha256_obj(body) == m["manifest_sha256"]
    ids = [c["pilot_id"] for c in m["cases"]]
    counts = Counter(c["category"] for c in m["cases"])
    missing_inputs, hash_mismatch = [], []
    from ..util import load_json as lj

    for c in m["cases"]:
        if c.get("support_status") == "blocked":
            continue
        vp = REPO_ROOT / "data" / "cases" / c["pilot_id"] / "visible.json"
        if not vp.exists():
            missing_inputs.append(c["pilot_id"])
        elif sha256_obj(lj(vp)) != c.get("input_hash"):
            hash_mismatch.append(c["pilot_id"])
    return {"manifest_hash_ok": ok_hash, "distinct_ids": len(set(ids)), "total": len(ids),
            "per_category": dict(counts), "ten_per_category": all(counts.get(k) == 10 for k in CATEGORIES),
            "blocked": [c["pilot_id"] for c in m["cases"] if c.get("support_status") == "blocked"],
            "missing_inputs": missing_inputs, "input_hash_mismatch": hash_mismatch,
            "freeze_status": m.get("freeze_status"), "open_items": m.get("open_items")}


def write_issues(log=print) -> str:
    res = load_json(MANIFEST_DIR / "resolution_log.json")
    lines = ["# Pilot manifest issues and proposed replacements", "",
             f"Generated {now_iso()} from `manifest/resolution_log.json`. Proposals are **not applied** until",
             "recorded as approved in `manifest/decisions.yaml` and the manifest is re-frozen.", ""]
    sev_order = {"blocker": 0, "decision": 1, "warning": 2, "info": 3}
    for pid, r in res["cases"].items():
        fl = sorted(r["flags"], key=lambda f: sev_order.get(f["severity"], 9))
        if not any(f["severity"] in ("blocker", "decision", "warning") for f in fl):
            continue
        e = r["entry"]
        lines.append(f"## {pid} — {e.get('subtask')} ({e['source'].get('name')}, native id `{e['source'].get('native_id')}`)")
        for f in fl:
            if f["severity"] == "info":
                continue
            lines.append(f"- **{f['severity'].upper()} `{f['code']}`**: {f['message']}")
            if f.get("proposed_action"):
                lines.append(f"  - Proposed action: {f['proposed_action']}")
        lines.append("")
    extra = MANIFEST_DIR / "issues_proposals.md"
    if extra.exists():
        lines += ["---", "", extra.read_text()]
    text = "\n".join(lines) + "\n"
    atomic_write_text(MANIFEST_DIR / "issues.md", text)
    return text
