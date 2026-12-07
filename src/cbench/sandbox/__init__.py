"""Isolated execution of generated code.

DockerSandbox (default on the VM): throwaway container, no network, CPU/memory/pid
limits, only the case workspace mounted. Hidden grading files are copied into a
*separate* grading directory after the agent has finished, never into the agent's
workspace while the model can still act.

LocalSandbox: subprocess in a temp directory with rlimits and a scrubbed environment.
It is weaker isolation and exists so tests and mock runs work on machines without
Docker. The run metadata records which sandbox was used.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class ExecResult:
    returncode: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    sandbox: str

    def to_dict(self) -> dict:
        d = asdict(self)
        d["stdout"] = d["stdout"][-20000:]
        d["stderr"] = d["stderr"][-20000:]
        return d


class Sandbox:
    kind = "abstract"

    def run(self, cmd: str, workdir: Path, timeout_s: float = 60, image: str | None = None,
            env: dict | None = None, network: bool = False) -> ExecResult:
        raise NotImplementedError


def docker_available() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=15).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


class DockerSandbox(Sandbox):
    kind = "docker"

    def __init__(self, default_image: str = "python:3.12-slim", memory: str = "4g", cpus: str = "2",
                 pids: int = 512, platform: str | None = None):
        self.default_image = default_image
        self.memory = memory
        self.cpus = cpus
        self.pids = pids
        self.platform = platform

    def run(self, cmd, workdir, timeout_s=60, image=None, env=None, network=False):
        name = f"cbench-{uuid.uuid4().hex[:10]}"
        args = ["docker", "run", "--rm", "--name", name,
                "--memory", self.memory, "--cpus", self.cpus, "--pids-limit", str(self.pids),
                "--security-opt", "no-new-privileges",
                "-v", f"{Path(workdir).resolve()}:/work", "-w", "/work"]
        if not network:
            args += ["--network", "none"]
        if self.platform:
            args += ["--platform", self.platform]
        for k, v in (env or {}).items():
            args += ["-e", f"{k}={v}"]
        args += [image or self.default_image, "sh", "-c", cmd]
        t0 = time.monotonic()
        try:
            p = subprocess.run(args, capture_output=True, text=True, timeout=timeout_s)
            return ExecResult(p.returncode, p.stdout, p.stderr, round(time.monotonic() - t0, 3), False, self.kind)
        except subprocess.TimeoutExpired as e:
            subprocess.run(["docker", "kill", name], capture_output=True)
            return ExecResult(-9, _s(e.stdout), _s(e.stderr), round(time.monotonic() - t0, 3), True, self.kind)


class LocalSandbox(Sandbox):
    kind = "local"

    def __init__(self, memory_mb: int = 4096, python: str | None = None):
        self.memory_mb = memory_mb
        self.python = python or sys.executable

    def _preexec(self):
        import resource

        os.setsid()
        try:
            lim = self.memory_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
        except (ValueError, OSError):
            pass  # macOS does not enforce RLIMIT_AS; timeout still applies

    def run(self, cmd, workdir, timeout_s=60, image=None, env=None, network=False):
        # No network isolation is possible here; recorded as sandbox=local.
        clean_env = {"PATH": f"{Path(self.python).parent}:/usr/bin:/bin", "HOME": str(workdir),
                     "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
        clean_env.update(env or {})
        t0 = time.monotonic()
        p = subprocess.Popen(cmd, shell=True, cwd=workdir, env=clean_env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, preexec_fn=self._preexec)
        try:
            out, err = p.communicate(timeout=timeout_s)
            return ExecResult(p.returncode, out, err, round(time.monotonic() - t0, 3), False, self.kind)
        except subprocess.TimeoutExpired:
            import signal

            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            out, err = p.communicate()
            return ExecResult(-9, out or "", err or "", round(time.monotonic() - t0, 3), True, self.kind)


def _s(b) -> str:
    if b is None:
        return ""
    return b.decode(errors="replace") if isinstance(b, bytes) else b


def make_sandbox(kind: str = "auto", **kw) -> Sandbox:
    if kind == "docker" or (kind == "auto" and docker_available()):
        return DockerSandbox(**{k: v for k, v in kw.items() if k in ("default_image", "memory", "cpus", "pids", "platform")})
    return LocalSandbox(**{k: v for k, v in kw.items() if k in ("memory_mb", "python")})
