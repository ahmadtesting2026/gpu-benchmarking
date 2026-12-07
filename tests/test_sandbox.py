from __future__ import annotations

import pytest

from cbench.sandbox import DockerSandbox, LocalSandbox, docker_available


def test_local_sandbox_runs_and_times_out(tmp_path):
    sb = LocalSandbox()
    r = sb.run("python3 -c 'print(6*7)'", tmp_path, timeout_s=20)
    assert r.returncode == 0 and "42" in r.stdout
    r = sb.run("python3 -c 'while True: pass'", tmp_path, timeout_s=1)
    assert r.timed_out


def test_local_sandbox_scrubs_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "secret-should-not-leak")
    r = LocalSandbox().run("env", tmp_path, timeout_s=10)
    assert "secret-should-not-leak" not in r.stdout


@pytest.mark.skipif(not docker_available(), reason="docker not available")
def test_docker_sandbox_has_no_network(tmp_path):
    sb = DockerSandbox(default_image="python:3.12-slim")
    r = sb.run("python -c \"import socket; socket.create_connection(('1.1.1.1', 53), timeout=3)\"", tmp_path, timeout_s=120)
    if "Unable to find image" in r.stderr and r.returncode != 0 and "pull" in r.stderr:
        pytest.skip("image not available offline")
    assert r.returncode != 0
    r = sb.run("echo hi > out.txt && cat out.txt", tmp_path, timeout_s=120)
    assert r.returncode == 0 and (tmp_path / "out.txt").read_text().strip() == "hi"
