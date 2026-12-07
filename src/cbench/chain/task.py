"""Read a Klavis Multi-step SWE task directory (task.toml, steps/<name>/instruction.md, verifier build contexts)."""
from __future__ import annotations

import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ..util import sha256_bytes

KLAVIS_URL = "https://github.com/Klavis-AI/Multi-step-SWE"
PINNED_COMMIT = "346719bbb9eb9afaf16ac1eda038cff87ca9f343"
# Plan IDs for the two finalist chains: task directory and the step count the plan states.
CHAINS = {"AG-31": ("react-classes-to-19", 8), "AG-32": ("turso-engine-multiversion", 15)}


@dataclass
class Step:
    name: str
    agent_timeout_s: float
    verifier_timeout_s: float
    instruction: str
    tests_dir: Path
    instruction_sha256: str


@dataclass
class ChainTask:
    task_dir: Path
    name: str
    steps: list[Step]
    artifacts: list[dict] = field(default_factory=list)
    cpus: int = 4
    memory_mb: int = 8192
    agent_network: str = "public"          # public | allowlist (only the inference endpoint is reachable)
    verifier_cpus: int = 4
    verifier_memory_mb: int = 8192
    reward_strategy: str = "mean"

    @property
    def total_agent_cap_h(self) -> float:
        return sum(s.agent_timeout_s for s in self.steps) / 3600

    @property
    def total_verifier_cap_h(self) -> float:
        return sum(s.verifier_timeout_s for s in self.steps) / 3600


def head_commit(repo_dir: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_dir, capture_output=True, text=True, check=True).stdout.strip()


def load_task(task_dir: Path) -> ChainTask:
    task_dir = Path(task_dir)
    cfg = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    env, ver = cfg.get("environment", {}), (cfg.get("verifier") or {}).get("environment", {})
    default_agent = float((cfg.get("agent") or {}).get("timeout_sec", 7200.0))
    default_ver = float((cfg.get("verifier") or {}).get("timeout_sec", 1800.0))
    steps = []
    for s in cfg.get("steps", []):
        d = task_dir / "steps" / s["name"]
        instr = (d / "instruction.md").read_text(encoding="utf-8")
        steps.append(Step(name=s["name"], agent_timeout_s=float((s.get("agent") or {}).get("timeout_sec", default_agent)),
                          verifier_timeout_s=float((s.get("verifier") or {}).get("timeout_sec", default_ver)),
                          instruction=instr, tests_dir=d / "tests", instruction_sha256=sha256_bytes(instr.encode())))
    return ChainTask(task_dir=task_dir, name=cfg["task"]["name"], steps=steps, artifacts=cfg.get("artifacts", []),
                     cpus=int(env.get("cpus", 4)), memory_mb=int(env.get("memory_mb", 8192)),
                     agent_network=(cfg.get("agent") or {}).get("network_mode", env.get("network_mode", "public")),
                     verifier_cpus=int(ver.get("cpus", 4)), verifier_memory_mb=int(ver.get("memory_mb", 8192)),
                     reward_strategy=cfg.get("multi_step_reward_strategy", "mean"))
