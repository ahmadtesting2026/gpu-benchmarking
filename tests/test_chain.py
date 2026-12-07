"""Chain runner: step order, carried workspace, a failed step does not stop later ones, spend cutoff, resume at the next step."""
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

from cbench.chain.backend import Backend, ExecResult
from cbench.chain.runner import run_chain_case
from cbench.chain.task import ChainTask, Step
from cbench.client import CallRecord


class FakeBackend(Backend):
    def __init__(self, root: Path, rewards: dict):
        self.root, self.rewards, self.started = root, rewards, 0
        self.verified: list[tuple[str, list[str]]] = []

    def start(self):
        self.started += 1
        self.root.mkdir(parents=True, exist_ok=True)

    def exec(self, command, timeout_s):
        p = subprocess.run(["bash", "-c", command], cwd=self.root, capture_output=True, text=True)
        return ExecResult(p.returncode, p.stdout + p.stderr, 0.01)

    def snapshot(self, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(dest, "w:gz") as t:
            t.add(self.root, arcname=".")
        return dest.stat().st_size

    def restore(self, src):
        for f in self.root.iterdir():
            subprocess.run(["rm", "-rf", str(f)])
        with tarfile.open(src) as t:
            t.extractall(self.root)

    def verify(self, step_name, tests_dir, workspace_tgz, timeout_s, out_dir):
        with tarfile.open(workspace_tgz) as t:
            names = sorted(m.name.lstrip("./") for m in t.getmembers() if m.isfile())
        self.verified.append((step_name, names))
        return {"reward": self.rewards[step_name], "returncode": 0, "build_s": 0, "run_s": 0, "error": None}

    def stop(self):
        pass


class ScriptedClient:
    """Step 1 writes a file with a tool call, then answers; later steps answer straight away."""
    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None, max_tokens=0, sampling=None, extra_body=None, case_header=None, **kw):
        self.calls += 1
        last_user = [m for m in messages if m["role"] == "user"][-1]["content"]
        has_tool_result = any(m["role"] == "tool" for m in messages)
        if "Step 1 of" in last_user and not has_tool_result and tools:
            tc = [{"id": "c1", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": "echo one > one.txt"})}}]
            return CallRecord(started_at="t", request_messages_count=len(messages), content="", tool_calls=tc, finish_reason="tool_calls",
                              prompt_tokens=10, completion_tokens=5, latency_s=0.01)
        return CallRecord(started_at="t", request_messages_count=len(messages), content="done", finish_reason="stop",
                          prompt_tokens=10, completion_tokens=5, latency_s=0.01)


def make_task(tmp_path):
    steps = []
    for n in ("01-a", "02-b", "03-c"):
        d = tmp_path / "steps" / n / "tests"
        d.mkdir(parents=True, exist_ok=True)
        steps.append(Step(n, 60.0, 60.0, f"do {n}", d, "x"))
    return ChainTask(task_dir=tmp_path, name="stub/task", steps=steps)


def case():
    return {"pilot_id": "AG-T", "mode": "chain"}


def visible(task):
    return {"repo_dir": "unused", "steps": [{"name": s.name, "instruction_sha256": s.instruction_sha256} for s in task.steps]}


def run(tmp_path, rewards, backend=None, budget_ok=lambda: True):
    task = make_task(tmp_path / "task")
    backend = backend or FakeBackend(tmp_path / "ws", rewards)
    out, grade = run_chain_case(cfg={"repos_dir": str(tmp_path)}, case=case(), visible=visible(task), client=ScriptedClient(), sampling=None,
                                extra_body=None, count_tokens=None, run_dir=tmp_path / "run", run_id="r", budget_ok=budget_ok,
                                backend=backend, task=task)
    return out, grade, backend


def test_all_steps_pass_and_workspace_carries(tmp_path):
    out, grade, be = run(tmp_path, {"01-a": 1.0, "02-b": 1.0, "03-c": 1.0})
    assert grade.status == "pass" and grade.tests_passed == 3 and grade.detail["chain_passed"] is True
    assert [v[0] for v in be.verified] == ["01-a", "02-b", "03-c"]
    assert all("one.txt" in names for _, names in be.verified)       # step 1's file is in every later cumulative snapshot


def test_failed_step_does_not_stop_later_steps(tmp_path):
    out, grade, be = run(tmp_path, {"01-a": 0.0, "02-b": 1.0, "03-c": 1.0})
    assert grade.status == "fail_model" and grade.tests_passed == 2 and grade.detail["chain_passed"] is False
    assert [v[0] for v in be.verified] == ["01-a", "02-b", "03-c"]


def test_partial_reward_is_not_a_pass(tmp_path):
    _, grade, _ = run(tmp_path, {"01-a": 1.0, "02-b": 0.5, "03-c": 1.0})
    assert grade.tests_passed == 2 and grade.status == "fail_model"


def test_spend_cutoff_marks_remaining_steps_not_run(tmp_path):
    calls = {"n": 0}

    def budget():
        calls["n"] += 1
        return calls["n"] <= 1          # only the first step may start
    out, grade, be = run(tmp_path, {"01-a": 1.0, "02-b": 1.0, "03-c": 1.0}, budget_ok=budget)
    assert grade.status == "budget_cutoff" and grade.tests_passed == 1
    assert [s["status"] for s in out.extra["chain"]["steps"]] == ["pass", "not_run", "not_run"]


def test_resume_restores_snapshot_and_skips_finished_steps(tmp_path):
    rewards = {"01-a": 1.0, "02-b": 1.0, "03-c": 1.0}
    calls = {"n": 0}

    def budget():
        calls["n"] += 1
        return calls["n"] <= 2          # steps 1 and 2 run, step 3 is cut
    run(tmp_path, rewards, budget_ok=budget)
    be2 = FakeBackend(tmp_path / "ws2", rewards)
    out, grade, be2 = run(tmp_path, rewards, backend=be2)
    assert [v[0] for v in be2.verified] == ["03-c"]                  # only the unfinished step runs again
    assert "one.txt" in be2.verified[0][1]                           # from the restored snapshot
    assert grade.status == "pass" and grade.tests_passed == 3


def test_instruction_hash_mismatch_is_refused(tmp_path):
    task = make_task(tmp_path / "task")
    v = visible(task)
    v["steps"][0]["instruction_sha256"] = "wrong"
    with pytest.raises(RuntimeError):
        run_chain_case(cfg={}, case=case(), visible=v, client=ScriptedClient(), sampling=None, extra_body=None, count_tokens=None,
                       run_dir=tmp_path / "run", run_id="r", backend=FakeBackend(tmp_path / "w", {}), task=task)
