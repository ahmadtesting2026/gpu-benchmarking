"""Spot interruption: completed cases are never re-run or re-scored; interrupted attempts are
counted as infrastructure retries and the case is finished exactly once."""
from __future__ import annotations

import json
from collections import Counter

import pytest

from cbench.cli import run_mock_pilot
from cbench.store import RunStore


def test_resume_after_partial_run_no_duplicates(tmp_path):
    out = tmp_path / "r"
    run_mock_pilot(out, "resume", stop_after=12, sandbox="local", case_timeout_s=3)
    st = RunStore(out / "resume")
    first = {p: (st.case_path(p).read_bytes()) for p in st.all_results()}
    assert len(first) == 12

    # Simulate a spot interruption in the middle of case 13: an attempt was started, no result written.
    pid13 = json.loads((out / "_fixtures" / "manifest.json").read_text())["cases"][12]["pilot_id"]
    st.mark_attempt_started(pid13, st.next_attempt_no(pid13), {"pilot_id": pid13})

    run_mock_pilot(out, "resume", sandbox="local", case_timeout_s=3)
    res = st.all_results()
    assert len(res) == 40
    for p, b in first.items():
        assert st.case_path(p).read_bytes() == b, f"{p} was re-scored on resume"
    writes = Counter(e["pilot_id"] for e in st.events() if e["event"] == "case_result")
    assert all(n == 1 for n in writes.values()), writes
    assert any(e["event"] == "resume_skip_completed" and e["count"] == 12 for e in st.events())
    assert res[pid13]["infra_retries"] >= 1
    assert any(a["outcome"] == "interrupted" for a in res[pid13]["attempts"])


def test_write_once_and_lock(tmp_path):
    st = RunStore(tmp_path / "x")
    st.write_result("G01", {"pilot_id": "G01", "status": "pass"})
    with pytest.raises(RuntimeError):
        st.write_result("G01", {"pilot_id": "G01", "status": "fail_model"})
    st.acquire_lock()
    from cbench.store import RunLockedError

    with pytest.raises(RunLockedError):
        RunStore(tmp_path / "x").acquire_lock()
    st.release_lock()
