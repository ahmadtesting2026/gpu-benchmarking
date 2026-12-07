"""Good answers pass, bad answers fail, for each grader that can run offline."""
from __future__ import annotations

import json

from cbench.agent.loop import AttemptOutput
from cbench.graders import GradeContext, get_grader
from cbench.graders.mlcq import aggregate
from cbench.mock import ADD_TESTS, BAD_CODE, GOOD_CODE, LOOP_CODE
from cbench.sandbox import LocalSandbox


def ctx(tmp_path, grader_case, hidden, text="", extra=None, workspace=None, settings=None):
    att = AttemptOutput(final_text=text)
    att.extra.update(extra or {})
    return GradeContext(case=grader_case, visible={}, hidden=hidden, hidden_path=tmp_path, attempt=att.to_dict(),
                        workspace=workspace, grading_dir=tmp_path / "g", sandbox=LocalSandbox(), settings=settings or {})


CASE = {"pilot_id": "T01", "category": "generation", "subtask": "fixture_python", "grader": "fixture_python_v1"}


def test_python_good_passes_bad_fails_loop_times_out(tmp_path):
    g = get_grader("fixture_python_v1")
    hidden = {"tests": ADD_TESTS, "timeout_s": 3}
    assert g(ctx(tmp_path / "a", CASE, hidden, GOOD_CODE)).status == "pass"
    assert g(ctx(tmp_path / "b", CASE, hidden, BAD_CODE)).status == "fail_model"
    r = g(ctx(tmp_path / "c", CASE, hidden, LOOP_CODE))
    assert r.status == "fail_model" and "timeout" in r.reason


def test_mlcq_rule():
    assert aggregate(["none"]) == "none"
    g = get_grader("mlcq_v1")
    case = {"pilot_id": "M01", "grader": "mlcq_v1"}
    hidden = {"smell": "data class", "severities": ["minor", "major"]}
    from pathlib import Path

    mk = lambda t: GradeContext(case=case, visible={}, hidden=hidden, hidden_path=Path("."), attempt=AttemptOutput(final_text=t).to_dict(),
                                workspace=None, grading_dir=None, sandbox=None, settings={})
    assert g(mk(json.dumps({"data class": "minor"}))).status == "pass"
    assert g(mk(json.dumps({"data class": "none"}))).status == "fail_model"
    assert g(mk("no json here")).status == "fail_model"


def test_bfcl_official_checker_gold_and_empty(tmp_path):
    from cbench.manifest.sources import load_records
    from cbench.verify_graders import _gt_steps

    rows, prov = load_records("bfcl", "multi_turn_base")
    rec = rows[3]
    gt = prov["answers"][rec["id"]]["ground_truth"]
    from bfcl_eval.utils import populate_test_cases_with_predefined_functions

    entry = populate_test_cases_with_predefined_functions([json.loads(json.dumps(rec))])[0]
    case = {"pilot_id": "A01", "grader": "bfcl_v1", "subtask": "bfcl_multi_turn"}
    g = get_grader("bfcl_v1")
    mk = lambda res: GradeContext(case=case, visible={"bfcl_entry": entry}, hidden={"ground_truth": gt}, hidden_path=tmp_path,
                                  attempt=AttemptOutput(extra={"bfcl_model_result": res, "bfcl_force_quit": False}).to_dict(),
                                  workspace=None, grading_dir=tmp_path, sandbox=None, settings={})
    assert g(mk(_gt_steps(gt, entry))).status == "pass"
    assert g(mk([["done"] for _ in gt])).status == "fail_model"


def test_rubric_is_never_auto_passed(tmp_path):
    rub = tmp_path / "T01.yaml"
    rub.write_text("pilot_id: T01\nstatus: approved\npass_threshold: 0.6\nitems:\n"
                   "  - {id: F1, kind: required_fact, weight: 1, text: x, auto_keywords: [['retry']]}\n")
    g = get_grader("rubric_v1")
    r = g(ctx(tmp_path, {"pilot_id": "T01", "grader": "rubric_v1", "subtask": "repo_qa"}, {"reference": "retry"},
              "retry retry", settings={"rubrics_dir": str(tmp_path)}))
    assert r.status == "pending_manual"
    from cbench.graders.rubric import load_rubric, score_manual

    rb = load_rubric(rub)
    assert score_manual(rb, {"items": {"F1": True}, "unsupported_claims": 0}) == (1.0, True)
    assert score_manual(rb, {"items": {"F1": True}, "unsupported_claims": 5})[0] == 0.7
    assert score_manual(rb, {"items": {"F1": False}})[1] is False


def test_mock_run_statuses_match_design(mock_run):
    from cbench.store import RunStore

    res = RunStore(mock_run["run_dir"]).all_results()
    assert len(res) == 40
    expect = {"G01": "pass", "G06": "pass", "G07": "fail_model", "G10": "fail_model", "M05": "pass", "M08": "fail_model",
              "M09": "unsupported", "A01": "pass", "A06": "fail_model", "A10": "infra_failure", "U01": "pending_manual"}
    for pid, st in expect.items():
        assert res[pid]["status"] == st, (pid, res[pid]["status"], res[pid].get("grade"))
    assert res["M10"]["termination"] == "loop_detected"
    assert res["A09"]["termination"] == "wrap_up_turns"
    assert res["A10"]["infra_retries"] == 3 and len(res["A10"]["attempts"]) == 3


def test_safim_syntax_match_equals_official():
    """Behavioural equivalence with safim/evaluate.py at the pinned commit (skipped if the checkout is absent)."""
    import ast
    import re

    import pytest

    from cbench.graders.safim import syntax_match
    from cbench.util import REPO_ROOT

    src_path = REPO_ROOT / "data" / "harness" / "safim" / "evaluate.py"
    if not src_path.exists():
        pytest.skip("official SAFIM checkout not present")
    tree = ast.parse(src_path.read_text())
    wanted = {"get_function_call_params", "function_calls_match", "syntax_match"}
    ns = {"ast": ast, "re": re}
    exec(compile(ast.Module([n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted], []), "official", "exec"), ns)
    cases = [("foo(a, b=2)", "foo(a,b=2)", "python"), ("foo(a, b=2)", "foo(a, b=3)", "python"), ("x = 1;", "x=1;", "cpp"),
             ("int  a;", "int a ;", "java"), ("f(1)(2)", "f(1) (2)", "python"), ("a.b(c, d=1)", "a.b(c, d = 1)", "python"),
             ("not valid python (", "not valid python (", "python"), ("", "", "cpp"), ("f(x, y)", "f(y, x)", "python")]
    for a, b, lang in cases:
        assert syntax_match(a, b, lang) == ns["syntax_match"](a, b, lang), (a, b, lang)


def test_swtbench_parser_reads_only_the_current_run(tmp_path):
    """A stale failed result from an earlier run of the same instance must not be mistaken for this run's result."""
    import json
    import time

    from cbench.graders.swtbench import _parse

    (tmp_path / "gold-test-patch.old.json").write_text(json.dumps({"resolved_ids": [], "unresolved_ids": ["x__x-1"]}))
    time.sleep(0.01)
    (tmp_path / "gold.verify_M09_123.json").write_text(json.dumps({"resolved_ids": ["x__x-1"], "unresolved_ids": []}))
    assert _parse(tmp_path, "x__x-1", "verify_M09_123")[0] is True
    assert _parse(tmp_path, "x__x-1", "unknown_run")[0] is None


def test_harness_graders_pass_absolute_paths(tmp_path, monkeypatch):
    """The SWT/PolyBench harnesses run from their own directory, so paths handed to them must be absolute."""
    import os
    from pathlib import Path

    from cbench.graders import polybench, swtbench

    captured = {}

    def fake_run(cmd, cwd, timeout):
        captured["cmd"] = cmd
        return 0, "", 0.0, False

    for mod, name in ((swtbench, "swtbench"),):
        monkeypatch.setattr(mod, "run_harness", fake_run)
        monkeypatch.setattr(mod, "x86_docker_ok", lambda s: (True, ""))
        monkeypatch.chdir(tmp_path)
        hidden = {"instance_id": "x__x-1", "dataset_name": "d"}
        c = GradeContext(case={"pilot_id": "M09"}, visible={}, hidden=hidden, hidden_path=tmp_path,
                         attempt=AttemptOutput(final_text="diff --git a b").to_dict(), workspace=None,
                         grading_dir=Path("rel/grading/M09"), sandbox=None,
                         settings={"swtbench_harness_dir": str(tmp_path / "h")})
        (tmp_path / "h" / "evaluation_results").mkdir(parents=True)
        mod.grade(c)
        idx = captured["cmd"].index("--predictions_path") + 1
        assert os.path.isabs(captured["cmd"][idx]), captured["cmd"][idx]


def test_dashboard_keeps_one_copy_per_run_id(tmp_path):
    """A partial mid-run pull must not shadow the finished export of the same run."""
    import json

    from cbench.report.dashboard import find_runs

    for where, n, done in (("export", 5, True), ("live", 2, False)):
        d = tmp_path / where / "run-x"
        (d / "cases").mkdir(parents=True)
        (d / "run_meta.json").write_text(json.dumps({"run_id": "run-x", "mock": False}))
        for i in range(n):
            (d / "cases" / f"C{i}.json").write_text("{}")
        if done:
            (d / "run_summary.json").write_text("{}")
    found = find_runs([tmp_path])
    assert len(found) == 1 and found[0].parent.name == "export"
