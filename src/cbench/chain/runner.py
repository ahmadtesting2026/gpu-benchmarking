"""Run one chain (e.g. AG-31) inside the normal case runner.

For each step in order: fresh conversation with the step's instruction, the persistent workspace carried over, the agent
loop with container tools, then the step's own verifier on a snapshot of the cumulative workspace. Every step is run and
scored even after a failed one (the workspace just carries forward). A step passes when its reward is exactly 1.0; the chain
passes when every step does. Each finished step is checkpointed (record + workspace snapshot), so an interrupted chain resumes
at the next step from the last good workspace.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from ..agent.loop import AttemptOutput, InfraError, Limits, run_agent
from ..graders import GradeResult
from ..util import atomic_write_json, load_json, now_iso
from .backend import Backend, DockerBackend
from .task import PINNED_COMMIT, ChainTask, head_commit, load_task

SYSTEM_PROMPT = (
    "You are an autonomous software engineer working inside a Linux container. The project is in /app and is the deliverable. "
    "Use the tools to read, edit, build and test it. Changes from earlier steps are already in /app. Work only from this "
    "workspace and its documentation. When the step is complete, reply with a brief summary and call no more tools.")
TOOLS = ["bash", "read_file", "write_file", "replace_in_file", "list_dir", "search"]
DEFAULTS = {"context_tokens": 120000, "max_output_tokens": 16384, "max_turns": 250}


def _merge(total: AttemptOutput, part: AttemptOutput) -> None:
    total.calls += part.calls
    total.tool_events += part.tool_events
    total.turns += part.turns
    total.invalid_tool_calls += part.invalid_tool_calls
    total.malformed_responses += part.malformed_responses
    total.length_truncations += part.length_truncations
    total.edits += part.edits
    total.builds += part.builds
    total.model_time_s += part.model_time_s
    total.tool_time_s += part.tool_time_s


def make_docker_backend(cfg: dict, task: ChainTask, run_id: str, pid: str) -> DockerBackend:
    tag = f"cbench-chain-{task.task_dir.name}:{head_commit(task.task_dir.parent.parent)[:8]}".lower()
    b = DockerBackend(f"cbench-{run_id}-{pid}".lower()[:60], task.task_dir, tag, task.cpus, task.memory_mb, task.agent_network,
                      task.artifacts, task.verifier_cpus, task.verifier_memory_mb)
    return b


def run_chain_case(*, cfg: dict, case: dict, visible: dict, client, sampling: dict | None, extra_body: dict | None,
                   count_tokens, run_dir: Path, run_id: str, budget_ok: Callable[[], bool] = lambda: True,
                   event: Callable[..., None] = lambda *a, **k: None, backend: Backend | None = None,
                   task: ChainTask | None = None) -> tuple[AttemptOutput, GradeResult]:
    pid = case["pilot_id"]
    repo = Path(cfg.get("repos_dir", "data/repos")) / visible["repo_dir"]
    if task is None:
        if head_commit(repo) != visible["commit"] or visible["commit"] != PINNED_COMMIT:
            raise RuntimeError(f"{pid}: Klavis checkout is not at the pinned commit {visible['commit']}")
        task = load_task(repo / visible["task_path"])
    if [s.name for s in task.steps] != [s["name"] for s in visible["steps"]]:
        raise RuntimeError(f"{pid}: task steps differ from the frozen case")
    for s, v in zip(task.steps, visible["steps"]):
        if s.instruction_sha256 != v["instruction_sha256"]:
            raise RuntimeError(f"{pid}: instruction of {s.name} differs from the frozen case")
    ch = {**DEFAULTS, **(cfg.get("chain") or {})}
    cdir = Path(run_dir) / "chains" / pid
    cdir.mkdir(parents=True, exist_ok=True)
    backend = backend or make_docker_backend(cfg, task, run_id, pid)
    if isinstance(backend, DockerBackend) and not cfg.get("_skip_build"):
        event("chain_image_build", pilot_id=pid)
        backend.build()
    backend.start()
    total = AttemptOutput()
    steps_out: list[dict] = []
    verifier_s = 0.0
    from .workspace import ContainerWorkspace

    try:
        last_snapshot = None
        for st in task.steps:                                   # restore from the last completed step, if resuming
            if (cdir / f"{st.name}.json").exists() and (cdir / f"{st.name}.tgz").exists():
                last_snapshot = cdir / f"{st.name}.tgz"
            else:
                break
        if last_snapshot:
            backend.restore(last_snapshot)
            event("chain_resumed", pilot_id=pid, from_snapshot=last_snapshot.name)
        cut = False
        for i, st in enumerate(task.steps):
            rec_path = cdir / f"{st.name}.json"
            if rec_path.exists() and (cdir / f"{st.name}.tgz").exists():
                rec = load_json(rec_path)
                steps_out.append(rec)
                verifier_s += float(rec.get("verifier_s") or 0)
                total.model_time_s += float(rec.get("model_s") or 0)
                total.tool_time_s += float(rec.get("tool_s") or 0)
                total.turns += int(rec.get("turns") or 0)
                continue
            if cut or not budget_ok():
                cut = True
                steps_out.append({"step": st.name, "index": i + 1, "status": "not_run", "reason": "spend limit reached"})
                continue
            event("chain_step_start", pilot_id=pid, step=st.name, index=i + 1, of=len(task.steps))
            limits = Limits(context_tokens=int(ch["context_tokens"]), max_output_tokens=int(ch["max_output_tokens"]),
                            max_turns=int(ch["max_turns"]), time_limit_s=st.agent_timeout_s)
            ws = ContainerWorkspace(backend, step_deadline=time.monotonic() + st.agent_timeout_s)
            msgs = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Step {i + 1} of {len(task.steps)}.\n\n{st.instruction}"}]
            t0 = time.monotonic()
            try:
                part = run_agent(client, msgs, TOOLS, ws, limits, sampling, extra_body, case_id=pid, count_tokens=count_tokens)
            except InfraError as ex:
                if ex.partial:
                    _merge(total, ex.partial)
                raise
            agent_s = time.monotonic() - t0
            _merge(total, part)
            tgz = cdir / f"{st.name}.tgz"
            snap_bytes = backend.snapshot(tgz)
            t1 = time.monotonic()
            ver = backend.verify(st.name, st.tests_dir, tgz, int(st.verifier_timeout_s), cdir / f"{st.name}_verifier")
            v_s = time.monotonic() - t1
            verifier_s += v_s
            reward = ver.get("reward")
            rec = {"step": st.name, "index": i + 1, "status": ("infra_failure" if reward is None else ("pass" if reward == 1.0 else "fail")),
                   "reward": reward, "termination": part.termination, "agent_s": round(agent_s, 1), "model_s": round(part.model_time_s, 1),
                   "tool_s": round(part.tool_time_s, 1), "verifier_s": round(v_s, 1), "turns": part.turns,
                   "completion_tokens": sum(c.get("completion_tokens") or 0 for c in part.calls if isinstance(c.get("completion_tokens"), int)),
                   "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in part.calls if isinstance(c.get("prompt_tokens"), int)),
                   "snapshot_bytes": snap_bytes, "verifier": {k: ver.get(k) for k in ("returncode", "timed_out", "build_s", "run_s", "error")},
                   "finished_at": now_iso()}
            atomic_write_json(rec_path, rec)
            steps_out.append(rec)
            event("chain_step_end", pilot_id=pid, step=st.name, status=rec["status"], reward=reward, agent_s=rec["agent_s"])
    finally:
        backend.stop()
    done = [s for s in steps_out if s["status"] in ("pass", "fail", "infra_failure")]
    passed = sum(1 for s in steps_out if s["status"] == "pass")
    total_steps = len(task.steps)
    rewards = [s.get("reward") or 0.0 for s in done]
    infra = any(s["status"] == "infra_failure" for s in steps_out)
    not_run = sum(1 for s in steps_out if s["status"] == "not_run")
    status = "infra_failure" if infra else ("budget_cutoff" if not_run else ("pass" if passed == total_steps else "fail_model"))
    out_term = "chain_complete" if not not_run else "budget_cutoff"
    total.termination = out_term
    total.extra["verifier_s"] = verifier_s
    total.extra["chain"] = {"steps": steps_out, "steps_passed": passed, "steps_total": total_steps, "chain_passed": status == "pass"}
    grade = GradeResult(status, "klavis_chain_v1", score=passed / total_steps, tests_passed=passed, tests_total=total_steps,
                        reason=f"{passed} of {total_steps} steps passed; whole chain {'passed' if status == 'pass' else 'not passed'}",
                        detail={"steps_passed": passed, "steps_total": total_steps, "mean_reward": (sum(rewards) / total_steps) if total_steps else 0.0,
                                "chain_passed": status == "pass", "steps": [{k: s.get(k) for k in ("step", "status", "reward", "agent_s", "verifier_s")} for s in steps_out]},
                        duration_s=verifier_s)
    return total, grade
