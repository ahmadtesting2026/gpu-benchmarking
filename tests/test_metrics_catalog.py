"""Every metric in the user's checklist has its own row, under its exact name, with a status and a value."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cbench.report.metrics_catalog import catalog
from cbench.report.metrics_checklist import CHECKLIST, TOTAL
from cbench.util import REPO_ROOT

VALID = {"measured", "derived", "partial", "estimate", "pending", "not_measured", "n/a"}


def _check(sections):
    assert [s["title"] for s in sections] == [t for t, _ in CHECKLIST]
    n = 0
    for s, (_, names) in zip(sections, CHECKLIST):
        assert [r["metric"] for r in s["rows"]] == names, s["title"]
        for r in s["rows"]:
            assert r["value"] != "MISSING", f"no row produced for {r['metric']!r}"
            assert r["status"] in VALID, r
            assert r["value"] is not None or r["status"] != "measured", r
            n += 1
    assert n == TOTAL == 150


def test_every_checklist_metric_present_on_mock_run(mock_run):
    rep = json.loads((mock_run["report_dir"] / "report.json").read_text())
    _check(catalog(mock_run["run_dir"], rep, mock_run["out"] / "session"))


@pytest.mark.skipif(not (REPO_ROOT / "results" / "vm_export" / "pilot-qwen3.5-9b").exists(), reason="real run not on this machine")
def test_every_checklist_metric_present_on_real_run():
    rep = json.loads((REPO_ROOT / "reports" / "pilot-qwen3.5-9b" / "report.json").read_text())
    secs = catalog(REPO_ROOT / "results" / "vm_export" / "pilot-qwen3.5-9b", rep, REPO_ROOT / "results" / "session")
    _check(secs)
