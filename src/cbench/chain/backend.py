"""Container backends for a chain: one persistent agent container per task, a fresh verifier container per step.

DockerBackend runs the real thing. The runner only uses the small `Backend` interface, so tests use a directory-based fake.
The agent loop runs on the host and the container is only a tool backend: the model host is never reachable from inside it,
so a task that allows only the inference endpoint is satisfied with `--network none`.
"""
from __future__ import annotations

import shlex
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ExecResult:
    returncode: int
    output: str
    duration_s: float
    timed_out: bool = False


class Backend:
    def start(self) -> None: ...
    def exec(self, command: str, timeout_s: int) -> ExecResult: ...
    def snapshot(self, dest: Path) -> int: ...          # tar.gz of the workspace; returns bytes
    def restore(self, src: Path) -> None: ...           # replace the workspace with a snapshot
    def verify(self, step_name: str, tests_dir: Path, workspace_tgz: Path, timeout_s: int, out_dir: Path) -> dict: ...
    def stop(self) -> None: ...


def _run(cmd: list[str], timeout: float | None = None, input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, input=input_bytes)


class DockerBackend(Backend):
    def __init__(self, name: str, task_dir: Path, image: str, cpus: int, memory_mb: int, network: str,
                 artifacts: list[dict], verifier_cpus: int, verifier_memory_mb: int, build_timeout_s: int = 3600):
        self.name, self.task_dir, self.image = name, Path(task_dir), image
        self.cpus, self.memory_mb, self.network = cpus, memory_mb, network
        self.artifacts, self.vcpus, self.vmem, self.build_timeout_s = artifacts, verifier_cpus, verifier_memory_mb, build_timeout_s

    # -- lifecycle -----------------------------------------------------------------
    def build(self) -> None:
        p = _run(["docker", "build", "-t", self.image, str(self.task_dir / "environment")], timeout=self.build_timeout_s)
        if p.returncode:
            raise RuntimeError(f"agent image build failed: {(p.stderr or b'').decode(errors='replace')[-2000:]}")

    def start(self) -> None:
        _run(["docker", "rm", "-f", self.name])
        net = "none" if self.network == "allowlist" else "bridge"
        p = _run(["docker", "run", "-d", "--name", self.name, "--cpus", str(self.cpus), "--memory", f"{self.memory_mb}m",
                  "--network", net, "-w", "/app", self.image, "sleep", "infinity"])
        if p.returncode:
            raise RuntimeError(f"agent container start failed: {(p.stderr or b'').decode(errors='replace')[-1500:]}")

    def stop(self) -> None:
        _run(["docker", "rm", "-f", self.name])

    # -- tool execution ------------------------------------------------------------
    def exec(self, command: str, timeout_s: int) -> ExecResult:
        t0 = time.monotonic()
        inner = f"timeout -k 5 {int(timeout_s)} bash -c {shlex.quote(command)}"
        try:
            p = _run(["docker", "exec", "-w", "/app", self.name, "bash", "-c", inner], timeout=timeout_s + 30)
        except subprocess.TimeoutExpired:
            return ExecResult(-9, "[command timed out]", time.monotonic() - t0, True)
        out = (p.stdout + p.stderr).decode(errors="replace")
        return ExecResult(p.returncode, out, time.monotonic() - t0, p.returncode in (124, 137))

    # -- workspace carry-over --------------------------------------------------------
    def _excludes(self) -> list[str]:
        ex: list[str] = []
        for a in self.artifacts:
            for e in a.get("exclude", []):
                if not e.endswith("/**"):
                    ex.append(f"--exclude=./{e}")
        return ex

    def snapshot(self, dest: Path) -> int:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as f:
            p = subprocess.run(["docker", "exec", self.name, "tar", "-C", "/app", *self._excludes(), "-czf", "-", "."],
                               stdout=f, stderr=subprocess.PIPE)
        if p.returncode:
            raise RuntimeError(f"workspace snapshot failed: {p.stderr.decode(errors='replace')[-1000:]}")
        return dest.stat().st_size

    def restore(self, src: Path) -> None:
        _run(["docker", "exec", self.name, "bash", "-c", "find /app -mindepth 1 -delete"])
        with open(src, "rb") as f:
            p = subprocess.run(["docker", "exec", "-i", self.name, "tar", "-C", "/app", "-xzf", "-"], stdin=f, stderr=subprocess.PIPE)
        if p.returncode:
            raise RuntimeError(f"workspace restore failed: {p.stderr.decode(errors='replace')[-1000:]}")

    # -- verifier ------------------------------------------------------------------
    def verify(self, step_name: str, tests_dir: Path, workspace_tgz: Path, timeout_s: int, out_dir: Path) -> dict:
        """Build the step's verifier image, load the cumulative workspace into /app, run /tests/test.sh, read reward.json."""
        out_dir.mkdir(parents=True, exist_ok=True)
        vimage = f"{self.image}-verify-{step_name}".lower()
        vname = f"{self.name}-v-{step_name}"[:60]
        t0 = time.monotonic()
        b = _run(["docker", "build", "-t", vimage, str(tests_dir)], timeout=self.build_timeout_s)
        build_s = time.monotonic() - t0
        if b.returncode:
            return {"reward": None, "error": f"verifier image build failed: {(b.stderr or b'').decode(errors='replace')[-1500:]}",
                    "build_s": build_s, "run_s": 0.0}
        _run(["docker", "rm", "-f", vname])
        r = _run(["docker", "run", "-d", "--name", vname, "--cpus", str(self.vcpus), "--memory", f"{self.vmem}m", "--network", "bridge",
                  "-w", "/tests", vimage, "sleep", "infinity"])
        if r.returncode:
            return {"reward": None, "error": f"verifier container start failed: {(r.stderr or b'').decode(errors='replace')[-800:]}",
                    "build_s": build_s, "run_s": 0.0}
        try:
            _run(["docker", "exec", vname, "bash", "-c", "mkdir -p /app /logs/verifier && find /app -mindepth 1 -delete"])
            with open(workspace_tgz, "rb") as f:
                subprocess.run(["docker", "exec", "-i", vname, "tar", "-C", "/app", "-xzf", "-"], stdin=f, check=False)
            t1 = time.monotonic()
            timed_out = False
            try:
                p = _run(["docker", "exec", vname, "bash", "/tests/test.sh"], timeout=timeout_s)
                rc, log = p.returncode, (p.stdout + p.stderr).decode(errors="replace")
            except subprocess.TimeoutExpired:
                rc, log, timed_out = -9, "[verifier timed out]", True
            run_s = time.monotonic() - t1
            (out_dir / "verifier.log").write_text(log[-20000:], encoding="utf-8")
            subprocess.run(["docker", "cp", f"{vname}:/logs/verifier/.", str(out_dir / "verifier_logs")], capture_output=True)
            reward = None
            rj = out_dir / "verifier_logs" / "reward.json"
            if rj.exists():
                import json

                reward = float(json.loads(rj.read_text()).get("reward"))
            return {"reward": reward, "returncode": rc, "timed_out": timed_out, "build_s": build_s, "run_s": run_s,
                    "error": None if reward is not None else "verifier wrote no reward.json"}
        finally:
            _run(["docker", "rm", "-f", vname])
