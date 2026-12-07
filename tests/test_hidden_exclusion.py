"""Hidden answers, tests and grader material never reach the model or its workspace."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cbench.mock import ADD_TESTS, AGENT_TESTS
from cbench.util import REPO_ROOT, load_json


def test_no_hidden_material_in_requests(mock_run):
    reqs = mock_run["requests"].read_text()
    assert reqs.strip(), "request log is empty"
    needles = [l.strip() for l in (ADD_TESTS + AGENT_TESTS).splitlines() if len(l.strip()) > 12]
    needles.append("The service retries 3 times with exponential backoff.")  # rubric reference
    for n in needles:
        assert n not in reqs, f"hidden text leaked into a model request: {n!r}"
    # BFCL ground truth: the exact ground-truth call strings are never in a user/system/tool message
    fx = mock_run["fixtures"]
    for pid in ("A01", "A02"):
        gt = load_json(fx / "hidden" / pid / "hidden.json")["ground_truth"]
        for line in reqs.splitlines():
            body = json.loads(line).get("body") or json.loads(line)
            for m in body.get("messages", []):
                if m.get("role") in ("user", "system", "tool"):
                    for turn in gt:
                        for call in turn:
                            assert call not in (m.get("content") or ""), f"{pid} ground truth leaked"


def test_workspaces_contain_no_hidden_files(mock_run):
    ws = mock_run["run_dir"] / "workspaces"
    names = {p.name for p in ws.rglob("*") if p.is_file()}
    assert "hidden.json" not in names
    for p in ws.rglob("*"):
        if p.is_file() and p.suffix in (".txt", ".md", ".py"):
            assert "assert 'retries=3'" not in p.read_text(errors="ignore")


HIDDEN_KEYS = {"canonical_solution", "ground_truth", "solution", "test", "test_patch", "patch", "reference", "severities"}


@pytest.mark.skipif(not (REPO_ROOT / "data" / "cases").exists(), reason="real cases not resolved on this machine")
def test_real_visible_inputs_exclude_hidden_values():
    cases, hidden = REPO_ROOT / "data" / "cases", REPO_ROOT / "data" / "hidden"
    checked = 0
    for d in sorted(cases.iterdir()):
        vis = (d / "visible.json").read_text()
        hp = hidden / d.name / "hidden.json"
        if not hp.exists():
            continue
        h = load_json(hp)
        for k in HIDDEN_KEYS & set(h):
            v = h[k]
            text = v if isinstance(v, str) else json.dumps(v)
            if isinstance(v, str) and len(v.strip()) >= 40:
                assert v.strip() not in vis, f"{d.name}: hidden '{k}' appears in visible input"
                checked += 1
        files = hidden / d.name / "files"
        if files.exists():
            for f in files.rglob("*"):
                if f.is_file() and f.stat().st_size > 200:
                    snippet = f.read_text(errors="ignore")[:200]
                    assert snippet not in vis, f"{d.name}: hidden file {f.name} content in visible input"
    assert checked > 0


def test_prompt_builders_only_take_visible():
    import inspect

    from cbench import prompts

    src = inspect.getsource(prompts)
    assert "hidden_dir" not in src and "hidden.json" not in src
    assert list(inspect.signature(prompts.build_messages).parameters) == ["subtask", "v"]  # v = the visible part only
