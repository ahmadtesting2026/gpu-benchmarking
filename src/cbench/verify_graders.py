"""Reference-grader verification: for each pilot case, a known-good answer (the dataset's
reference/gold) must PASS and a known-bad answer must FAIL, using the same grader code path
as scoring. Results are merged into reports/grader_verification.json with the host they ran on.

Status per case:
  verified            gold passed and negative failed
  negative_only       no reference solution exists (RepoTransBench); negative failed as expected
  auto_part_verified  automatic part verified; final decision is a human review (rubric, PR review)
  needs_x86           harness requires x86_64 Docker; run on the Nebius VM before scoring
  failed              gold failed or negative passed: the grader or environment is broken for this case
  error               the check itself could not run (image build failed, network, ...)
"""
from __future__ import annotations

import json
import platform
import re
import shutil
import tempfile
import time
import traceback
from pathlib import Path

from .agent.loop import AttemptOutput
from .graders import GradeContext, get_grader
from .graders._harness import x86_docker_ok
from .sandbox import make_sandbox
from .util import REPO_ROOT, atomic_write_json, load_json, now_iso

OUT = REPO_ROOT / "reports" / "grader_verification.json"


def _ctx(case, visible, hidden, hidden_path, text="", extra=None, workspace=None, settings=None, sandbox=None, gdir=None):
    att = AttemptOutput(final_text=text)
    if extra:
        att.extra.update(extra)
    return GradeContext(case=case, visible=visible, hidden=hidden, hidden_path=hidden_path, attempt=att.to_dict(),
                        workspace=workspace, grading_dir=gdir, sandbox=sandbox, settings=settings or {})


def _gt_steps(gt, entry=None):
    from .mock import _all_funcs, _gt_to_calls

    out = []
    for turn in gt:
        steps = []
        if turn:
            steps.append([{c["name"]: json.dumps(c["arguments"])} for c in _gt_to_calls(turn, _all_funcs(entry or {}))])
        steps.append("done")
        out.append(steps)
    return out


def verify_case(case: dict, cfg: dict, sandbox, work: Path) -> dict:
    pid, g = case["pilot_id"], case["grader"]
    visible = load_json(Path(cfg["cases_dir"]) / pid / "visible.json")
    hp = Path(cfg["hidden_dir"]) / pid
    hidden = load_json(hp / "hidden.json")
    settings = dict(cfg.get("grading") or {}) | {"rubrics_dir": cfg.get("rubrics_dir", "rubrics")}
    grader = get_grader(g)
    mk = lambda tag, **kw: _ctx(case, visible, hidden, hp, settings=settings, sandbox=sandbox, gdir=work / pid / tag, **kw)
    res: dict = {"pilot_id": pid, "grader": g, "host": platform.node(), "machine": platform.machine(), "at": now_iso()}
    t0 = time.monotonic()
    if g == "bigcodebench_v1":
        gold = "```python\n" + hidden["code_prompt"] + hidden["canonical_solution"] + "\n```"
        neg = "```python\n" + hidden["code_prompt"] + "    raise NotImplementedError\n```"
        if "entry_point" not in hidden:
            return res | {"status": "error", "note": "hidden.json lacks entry_point (re-run cbench resolve)"}
        a, b = grader(mk("gold", text=gold)), grader(mk("neg", text=neg))
    elif g == "safim_v1":
        gold_text = "```\n" + hidden["ground_truth"] + "\n```"
        a = grader(mk("gold", text=gold_text))
        if hidden.get("unit_tests") and a.reason.startswith("PASSED (identical"):
            # Also exercise the execution path: same code plus a trailing space, so the
            # identical-string shortcut is not taken and the code is compiled and run.
            a = grader(mk("gold_exec", text="```\n" + hidden["ground_truth"] + " \n```"))
        b = grader(mk("neg", text="```\n/* empty */\n```" if hidden.get("unit_tests") else "```\nwrong_call()\n```"))
    elif g == "gitchameleon_v1":
        from .graders.gitchameleon import image_name

        img = image_name(hidden)
        if not _image_present(img):
            return res | {"status": "error", "note": f"grading image {img} not built (run cbench prepare-images)"}
        a = grader(mk("gold", text="```python\n" + (hidden["solution"] or "") + "\n```"))
        b = grader(mk("neg", text="```python\n" + visible["prompt"]["starting_code"] + "    raise NotImplementedError\n```"))
    elif g == "mlcq_v1":
        from .graders.mlcq import aggregate

        lab = aggregate(hidden["severities"])
        opp = "major" if lab == "none" else "none"
        a = grader(mk("gold", text=json.dumps({hidden["smell"]: lab})))
        b = grader(mk("neg", text=json.dumps({hidden["smell"]: opp})))
    elif g == "bfcl_v1":
        a = grader(mk("gold", extra={"bfcl_model_result": _gt_steps(hidden["ground_truth"], visible.get("bfcl_entry")), "bfcl_force_quit": False}))
        b = grader(mk("neg", extra={"bfcl_model_result": [["done"] for _ in hidden["ground_truth"]], "bfcl_force_quit": False}))
    elif g == "rubric_v1":
        from .graders.rubric import auto_prescore, load_rubric

        rp = Path(settings["rubrics_dir"]) / f"{pid}.yaml"
        if not rp.exists():
            return res | {"status": "error", "note": "rubric missing"}
        rb = load_rubric(rp)
        hi, lo = auto_prescore(rb, hidden["reference"])["score"], auto_prescore(rb, "I don't know.")["score"]
        ok = (hi or 0) >= rb["pass_threshold"] and (lo or 0) < rb["pass_threshold"]
        return res | {"status": "auto_part_verified" if ok else "failed",
                      "note": f"reference pre-score {hi}, empty-answer pre-score {lo}; human review decides (rubric status {rb.get('status')})",
                      "duration_s": round(time.monotonic() - t0, 2)}
    elif g == "prbench_v1":
        gold_comments = [{"file": c.get("file"), "line": c.get("line"), "comment": c["body"]} for c in hidden["substantive_comments"]]
        a = grader(mk("gold", text=json.dumps(gold_comments)))
        b = grader(mk("neg", text="[]"))
        n = a.detail.get("provisional_location_matches")
        ok = n == len(hidden["substantive_comments"]) and b.status == "fail_model"
        return res | {"status": "auto_part_verified" if ok else "failed",
                      "note": f"location pre-match found {n}/{len(hidden['substantive_comments'])} for gold; empty review fails; semantic match is human",
                      "duration_s": round(time.monotonic() - t0, 2)}
    elif g in ("polybench_v1", "swtbench_v1"):
        ok_x86, why = x86_docker_ok(settings)
        if not ok_x86:
            return res | {"status": "needs_x86", "note": why}
        return res | _verify_harness(case, visible, hidden, hp, settings, sandbox, work, grader)
    elif g == "repotrans_v1":
        ws = work / pid / "ws"
        if ws.exists():
            shutil.rmtree(ws)
        src = REPO_ROOT / cfg["repos_dir"] / visible["workspace"]["path"]
        shutil.copytree(src, ws)
        b = grader(mk("neg", workspace=ws))
        return res | {"status": "negative_only" if b.status == "fail_model" else "failed",
                      "negative": b.to_dict() | {"detail": {}}, "note": "no reference translation exists; untouched skeleton must fail",
                      "duration_s": round(time.monotonic() - t0, 2)}
    else:
        return res | {"status": "error", "note": f"no verification recipe for {g}"}
    status = "verified" if (a.status == "pass" and b.status == "fail_model") else \
        ("error" if "infra_failure" in (a.status, b.status) else "failed")
    return res | {"status": status, "gold": {"status": a.status, "reason": a.reason}, "negative": {"status": b.status, "reason": b.reason},
                  "duration_s": round(time.monotonic() - t0, 2)}


def _verify_harness(case, visible, hidden, hp, settings, sandbox, work, grader) -> dict:
    """Gold patch must resolve; an empty/irrelevant patch must not (x86 hosts only)."""
    from .graders import polybench as pb, swtbench as sw

    if case["grader"] == "swtbench_v1":
        # Official validation from the swt-bench README: original SWE-bench dataset + --filter_swt + --predictions_path gold.
        # Verifies the harness, images and the instance's fail-to-pass labelling. It does not exercise the
        # "custom diff" parser used for model output (that is exercised by the first real answer).
        harness = settings.get("swtbench_harness_dir")
        if not harness:
            return {"status": "error", "note": "swtbench_harness_dir not configured"}
        from .graders._harness import run_harness
        from .graders.swtbench import EVAL_DATASET

        run_id = f"verify_{case['pilot_id']}_{int(time.time())}"
        rc, log, dur, to = run_harness([settings.get("swtbench_python", "python3"), "-m", "src.main", "--dataset_name",
                                        settings.get("swtbench_eval_dataset", EVAL_DATASET), "--filter_swt",
                                        "--predictions_path", "gold", "--instance_ids", hidden["instance_id"],
                                        "--max_workers", "1", "--run_id", run_id],
                                       Path(harness), settings.get("harness_timeout_s", 3600))
        resolved, _ = sw._parse(Path(harness) / "evaluation_results", hidden["instance_id"], run_id)
        neg = grader(_ctx(case, visible, hidden, hp, text="no tests here", settings=settings, sandbox=sandbox,
                          gdir=work / case["pilot_id"] / "neg"))
        ok = resolved is True and neg.status == "fail_model"
        return {"status": "verified" if ok else ("error" if resolved is None else "failed"),
                "gold": {"resolved": resolved, "harness_rc": rc, "submitted": "harness gold (official validation)"},
                "negative": {"status": neg.status}, "log_tail": log[-1500:]}
    # PolyBench: apply gold patch into a workspace copy, grade via the normal path; negative = no edits.
    from .util import REPO_ROOT

    src = REPO_ROOT / "data" / "repos" / visible["workspace"]["path"]
    out = {}
    for tag, patch in (("gold", hidden["patch"]), ("neg", "")):
        ws = work / case["pilot_id"] / f"ws_{tag}"
        if ws.exists():
            shutil.rmtree(ws)
        shutil.copytree(src, ws, symlinks=True)
        if patch:
            import subprocess

            (ws / ".gold.patch").write_text(patch)
            subprocess.run(["git", "apply", ".gold.patch"], cwd=ws, check=True)
            (ws / ".gold.patch").unlink()
        r = grader(_ctx(case, visible, hidden, hp, settings=settings, sandbox=sandbox, workspace=ws,
                        gdir=work / case["pilot_id"] / tag))
        out[tag] = {"status": r.status, "reason": r.reason}
        if r.status in ("infra_failure",):
            out[tag]["log_tail"] = str((r.detail or {}).get("log_tail") or (r.detail or {}))[-1800:]
    ok = out["gold"]["status"] == "pass" and out["neg"]["status"] == "fail_model"
    return {"status": "verified" if ok else "failed", "gold": out["gold"], "negative": out["neg"]}


def _image_present(img: str) -> bool:
    import subprocess

    return subprocess.run(["docker", "image", "inspect", img], capture_output=True).returncode == 0


def run(cfg: dict, only: list[str] | None = None, log=print) -> dict:
    from .runner import load_manifest

    manifest = load_manifest(cfg["manifest"])
    sb = cfg.get("sandbox") or {}
    sandbox = make_sandbox(sb.get("kind", "auto"), memory=sb.get("memory", "4g"), cpus=str(sb.get("cpus", "2")))
    prior = load_json(OUT) if OUT.exists() else {"cases": {}}
    work = Path(tempfile.mkdtemp(prefix="cbench-verify-"))
    for case in manifest["cases"]:
        pid = case["pilot_id"]
        if only and pid not in only:
            continue
        if case.get("support_status") == "blocked":
            prior["cases"][pid] = {"pilot_id": pid, "status": "blocked", "at": now_iso()}
            continue
        try:
            r = verify_case(case, cfg, sandbox, work)
        except Exception as ex:
            r = {"pilot_id": pid, "status": "error", "note": f"{type(ex).__name__}: {ex}", "trace": traceback.format_exc()[-1500:],
                 "at": now_iso(), "host": platform.node(), "machine": platform.machine()}
        # Keep a better prior result from another host (e.g. x86 VM) instead of overwriting it with needs_x86.
        old = prior["cases"].get(pid)
        if not (r["status"] == "needs_x86" and old and old.get("status") in ("verified", "failed")):
            prior["cases"][pid] = r
        log(f"[verify] {pid} {r['status']} {r.get('note', '') or ''}")
        prior["updated_at"] = now_iso()
        atomic_write_json(OUT, prior)
    prior["updated_at"] = now_iso()
    atomic_write_json(OUT, prior)
    shutil.rmtree(work, ignore_errors=True)
    return prior
