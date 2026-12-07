"""Shared fixtures. Everything here is offline: the MOCK endpoint runs in-process."""
from __future__ import annotations

import pytest

from cbench.cli import run_mock_pilot


@pytest.fixture(scope="session")
def mock_run(tmp_path_factory):
    """One full 40-case mock pilot (local sandbox, 3 s test timeout) with request logging."""
    out = tmp_path_factory.mktemp("mockrun")
    log = out / "requests.jsonl"
    rep = out / "report"
    summary = run_mock_pilot(out, "mock-pilot", report_dir=rep, log_requests=log, sandbox="local", case_timeout_s=3)
    return {"out": out, "run_dir": out / "mock-pilot", "requests": log, "report_dir": rep, "summary": summary,
            "fixtures": out / "_fixtures"}
