"""Offline MOCK fixtures: 40 synthetic cases mirroring the pilot IDs and categories, plus
scripted mock-model responses. Used by `make mock-run` and the tests.

MOCK DATA ONLY. These cases are not benchmark cases. Mock output is never benchmark
performance and every report generated from it carries a MOCK banner.

Coverage:
  U01-U10  rubric grader (fixture rubrics) -> pending_manual + blinded review packets
  G01-G10  python code executed in the sandbox against hidden tests (good / wrong / infinite loop)
  M01-M04  real MLCQ grader on synthetic labels
  M05-M08  edit-agent with workspace tools (list/read/write) graded by hidden tests
  M09      unsupported (support_status) -> counts as unsuccessful
  M10      tool loop -> loop_detected -> graded fail
  A01-A08  REAL BFCL entries from bfcl-eval, scripted with ground-truth calls (A01-A05) or a
           corrupted first call (A06-A08), executed and graded by the official BFCL code
           (the official checker decides: a corrupted call that leaves the final state intact can pass)
  A09      wrap-up after the turn limit
  A10      endpoint HTTP 500 on every attempt -> infra retries -> infra_failure
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

from .util import atomic_write_json, sha256_obj

MOCK_BANNER = "MOCK DATA — produced by the mock endpoint on synthetic fixtures. NOT measured model performance."

GOOD_CODE = "```python\ndef add(a, b):\n    return a + b\n```"
BAD_CODE = "```python\ndef add(a, b):\n    return a - b\n```"
LOOP_CODE = "```python\nwhile True:\n    pass\n```"
ADD_TESTS = "from solution import add\nassert add(2, 3) == 5\nassert add(-1, 1) == 0\nprint('ok')\n"
AGENT_TESTS = ("import pathlib\nt = pathlib.Path('config.txt').read_text()\n"
               "assert 'retries=3' in t, t\nprint('ok')\n")


def _gt_to_calls(gt_turn: list[str], functions: list[dict] | None = None) -> list[dict]:
    """Ground-truth call strings -> {name, arguments}. Positional arguments are mapped to
    parameter names in the order the function doc declares them."""
    order = {f["name"]: list((f.get("parameters") or {}).get("properties", {})) for f in (functions or [])}
    calls = []
    for s in gt_turn:
        node = ast.parse(s, mode="eval").body
        name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        args = {}
        if node.args:
            names = order.get(name)
            if not names or len(names) < len(node.args):
                raise ValueError(f"cannot map positional arguments of {s!r}: function doc not available")
            args.update({n: ast.literal_eval(a) for n, a in zip(names, node.args)})
        args.update({kw.arg: ast.literal_eval(kw.value) for kw in node.keywords})
        calls.append({"name": name, "arguments": args})
    return calls


def _all_funcs(entry: dict) -> list[dict]:
    fs = list(entry.get("function") or [])
    for extra in (entry.get("missed_function") or {}).values():
        fs += extra
    return fs


def build(out_dir: Path, timeout_case_s: int = 20) -> dict:
    """Write mock cases/hidden/manifest/scripts under out_dir. Returns paths."""
    from bfcl_eval.utils import populate_test_cases_with_predefined_functions

    from .manifest.sources import load_records

    out_dir = Path(out_dir)
    cases_dir, hidden_dir, rub_dir = out_dir / "cases", out_dir / "hidden", out_dir / "rubrics"
    entries, scripts = [], {}

    def add(pid, cat, sub, mode, grader, visible, hidden, script, tools=(), limits=None, support="supported", files=None):
        atomic_write_json(cases_dir / pid / "visible.json", visible)
        atomic_write_json(hidden_dir / pid / "hidden.json", hidden)
        for rel, content in (files or {}).items():
            p = hidden_dir / pid / "files" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        e = {"pilot_id": pid, "category": cat, "subtask": sub, "mode": mode, "grader": grader,
             "prompt_builder": f"{sub}_mock", "allowed_tools": list(tools), "support_status": support,
             "input_hash": sha256_obj(visible), "source": {"name": "MOCK", "native_id": f"mock-{pid}"},
             "limits": limits or {}, "flags": [{"code": "mock", "severity": "info", "message": MOCK_BANNER}]}
        if support == "unsupported":
            e["unsupported_reason"] = "MOCK: demonstrates an unsupported task counted as unsuccessful"
        entries.append(e)
        scripts[pid] = script

    # U: rubric (pending manual)
    for i in range(1, 11):
        pid = f"U{i:02d}"
        rub_dir.mkdir(parents=True, exist_ok=True)
        (rub_dir / f"{pid}.yaml").write_text(
            f"pilot_id: {pid}\nstatus: approved\npass_threshold: 0.6\nitems:\n"
            "  - {id: F1, kind: required_fact, weight: 2, text: 'Mentions the retry limit of 3', auto_keywords: [['3']]}\n"
            "  - {id: F2, kind: required_fact, weight: 1, text: 'Mentions exponential backoff', auto_keywords: [['backoff']]}\n")
        good = i % 3 != 0
        add(pid, "understanding", "fixture_python", "single", "rubric_v1",
            {"prompt": {"task": "MOCK: explain the retry policy of the fixture service."}, "workspace": {"kind": "none"}},
            {"reference": "The service retries 3 times with exponential backoff."},
            [{"content": "It retries 3 times with exponential backoff." if good else "It never retries."}])
    # G: python execution
    for i in range(1, 11):
        pid = f"G{i:02d}"
        reply = GOOD_CODE if i <= 6 else (BAD_CODE if i <= 9 else LOOP_CODE)
        add(pid, "generation", "fixture_python", "single", "fixture_python_v1",
            {"prompt": {"task": "MOCK: write add(a, b) returning the sum."}, "workspace": {"kind": "none"}},
            {"tests": ADD_TESTS, "timeout_s": timeout_case_s}, [{"content": reply}])
    # M01-M04: real MLCQ grader on synthetic labels
    for i, (label, pred) in enumerate([("none", "none"), ("minor", "major"), ("major", "none"), ("none", "garbage")], 1):
        pid = f"M{i:02d}"
        add(pid, "maintenance", "code_smell", "single", "mlcq_v1",
            {"prompt": {"code": "class A { int x; int getX() { return x; } }", "code_type": "class", "code_name": "A",
                        "repository": "MOCK", "path": "A.java", "start_line": 1, "end_line": 1}, "workspace": {"kind": "none"}},
            {"smell": "data class", "severities": [label]},
            [{"content": json.dumps({"blob": "none", "data class": pred, "feature envy": "n/a", "long method": "n/a"})
              if pred != "garbage" else "I think it is fine."}])
    # M05-M08: edit agent
    for i in range(5, 9):
        pid = f"M{i:02d}"
        fixed = i != 8
        script = [
            {"tool_calls": [{"name": "list_dir", "arguments": {"path": "."}}]},
            {"tool_calls": [{"name": "read_file", "arguments": {"path": "config.txt"}}]},
            {"tool_calls": [{"name": "write_file", "arguments": {"path": "config.txt",
                                                                 "content": "retries=3\n" if fixed else "retries=0\n"}}]},
            {"content": "Set retries to 3." if fixed else "Done."},
        ]
        add(pid, "maintenance", "fixture_agent", "edit_agent", "fixture_agent_v1",
            {"prompt": {"task": "MOCK: set retries to 3 in config.txt."},
             "workspace": {"kind": "files", "writable": True, "files": {"config.txt": "retries=1\n", "README.md": "fixture\n"}}},
            {"tests": AGENT_TESTS}, script, tools=("list_dir", "read_file", "write_file"),
            limits={"max_turns": 6, "time_limit_s": 60})
    add("M09", "maintenance", "fixture_python", "single", "fixture_python_v1",
        {"prompt": {"task": "MOCK unsupported"}, "workspace": {"kind": "none"}}, {"tests": ADD_TESTS}, [{"content": "n/a"}],
        support="unsupported")
    add("M10", "maintenance", "fixture_agent", "edit_agent", "fixture_agent_v1",
        {"prompt": {"task": "MOCK: set retries to 3 in config.txt."},
         "workspace": {"kind": "files", "writable": True, "files": {"config.txt": "retries=1\n"}}},
        {"tests": AGENT_TESTS}, [{"tool_calls": [{"name": "read_file", "arguments": {"path": "config.txt"}}]}],
        tools=("list_dir", "read_file", "write_file"), limits={"max_turns": 8, "time_limit_s": 60})
    # A01-A08: real BFCL entries
    picks = [("multi_turn_base", 3), ("multi_turn_base", 27), ("multi_turn_base", 81), ("multi_turn_miss_param", 6),
             ("multi_turn_miss_param", 42), ("multi_turn_base", 0), ("multi_turn_base", 1), ("multi_turn_base", 2)]
    for i, (cfg, pos) in enumerate(picks, 1):
        pid = f"A{i:02d}"
        rows, prov = load_records("bfcl", cfg)
        rec = json.loads(json.dumps(rows[pos]))
        entry = populate_test_cases_with_predefined_functions([rec])[0]
        gt = prov["answers"][rec["id"]]["ground_truth"]
        script = []
        for t, turn in enumerate(gt):
            calls = _gt_to_calls(turn, _all_funcs(entry)) if turn else []
            if i >= 6 and t == 0 and calls:  # deliberately wrong first call
                calls = [{"name": calls[0]["name"], "arguments": {k: ("WRONG" if isinstance(v, str) else v)
                                                                  for k, v in calls[0]["arguments"].items()}}]
            if calls:
                script.append({"tool_calls": calls})
            script.append({"content": "Done with this step."})
        add(pid, "agentic", "bfcl_multi_turn", "bfcl", "bfcl_v1", {"prompt": {"id": rec["id"]}, "bfcl_entry": entry,
                                                                     "workspace": {"kind": "none"}},
            {"ground_truth": gt}, script, limits={"context_tokens": 40960})
    add("A09", "agentic", "fixture_agent", "edit_agent", "fixture_agent_v1",
        {"prompt": {"task": "MOCK: set retries to 3 in config.txt."},
         "workspace": {"kind": "files", "writable": True, "files": {"config.txt": "retries=1\n"}}},
        {"tests": AGENT_TESTS},
        [{"tool_calls": [{"name": "list_dir", "arguments": {"path": "."}}]},
         {"tool_calls": [{"name": "read_file", "arguments": {"path": "config.txt"}}]},
         {"tool_calls": [{"name": "write_file", "arguments": {"path": "config.txt", "content": "retries=3\n"}}]},
         {"content": "Wrapped up: retries set to 3."}],
        tools=("list_dir", "read_file", "write_file"), limits={"max_turns": 4, "time_limit_s": 60})
    add("A10", "agentic", "fixture_python", "single", "fixture_python_v1",
        {"prompt": {"task": "MOCK: infra failure"}, "workspace": {"kind": "none"}}, {"tests": ADD_TESTS},
        [{"http_error": 500}])

    body = {"name": "MOCK-fixtures-40", "schema": 1, "freeze_status": "mock", "mock": True, "banner": MOCK_BANNER,
            "cases": entries}
    body["manifest_sha256"] = sha256_obj(body)
    atomic_write_json(out_dir / "manifest.json", body)
    atomic_write_json(out_dir / "mock_scripts.json", scripts)
    return {"manifest": str(out_dir / "manifest.json"), "cases_dir": str(cases_dir), "hidden_dir": str(hidden_dir),
            "rubrics_dir": str(rub_dir), "scripts": str(out_dir / "mock_scripts.json")}
