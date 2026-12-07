"""Helpers for graders that shell out to an official x86 Docker harness."""
from __future__ import annotations

import platform
import subprocess
import time
from pathlib import Path


def x86_docker_ok(settings: dict) -> tuple[bool, str]:
    if settings.get("allow_emulated_x86"):
        return True, "emulation explicitly allowed"
    arch = platform.machine().lower()
    if arch in ("x86_64", "amd64"):
        return True, arch
    return False, f"host architecture {arch}: x86_64 harness images need the Nebius VM (or an x86 Docker host)"


def run_harness(cmd: list[str], cwd: Path, timeout_s: int) -> tuple[int, str, float, bool]:
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout_s)
        return p.returncode, (p.stdout + "\n" + p.stderr)[-20000:], time.monotonic() - t0, False
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return -9, out[-20000:], time.monotonic() - t0, True
    except FileNotFoundError as e:
        return -2, f"harness not installed: {e}", time.monotonic() - t0, False


def git_diff(workspace: Path) -> str:
    """Full diff of the agent's edits (tracked + new files) against the checkout commit."""
    subprocess.run(["git", "add", "-A"], cwd=workspace, capture_output=True)
    p = subprocess.run(["git", "diff", "--cached", "--binary"], cwd=workspace, capture_output=True, text=True)
    return p.stdout
