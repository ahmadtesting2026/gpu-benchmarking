"""Grader registry and shared types.

A grader receives the attempt output plus the hidden grading material, which is read
from the hidden directory only at grading time and written to a separate grading
directory (never the agent's workspace).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from ..sandbox import Sandbox

# Grading outcomes (a case's final status is derived from these plus runner outcomes)
PASS = "pass"
FAIL = "fail_model"
PENDING = "pending_manual"
UNSUPPORTED = "unsupported"
INFRA = "infra_failure"


@dataclass
class GradeResult:
    status: str
    grader: str
    score: float | None = None
    tests_passed: int | None = None
    tests_total: int | None = None
    reason: str = ""
    detail: dict = field(default_factory=dict)
    duration_s: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GradeContext:
    case: dict                 # frozen manifest entry
    visible: dict
    hidden: dict
    hidden_path: Path          # data/hidden/<pid>
    attempt: dict              # AttemptOutput.to_dict()
    workspace: Path | None
    grading_dir: Path          # run_dir/grading/<pid>/attempt-N (separate from workspace)
    sandbox: Sandbox
    settings: dict             # images, harness paths, flags


def extract_code(text: str, prefer: tuple[str, ...] = ("python", "py", "")) -> str:
    """Return the first fenced code block (preferring given languages), else the raw text."""
    blocks = re.findall(r"```([A-Za-z0-9_+#-]*)[ \t]*\n(.*?)```", text or "", flags=re.S)
    if not blocks:
        return (text or "").strip()
    for lang in prefer:
        for b_lang, body in blocks:
            if b_lang.lower() == lang:
                return body.rstrip("\n")
    return blocks[0][1].rstrip("\n")


def strip_reasoning(text: str) -> str:
    """Remove inline <think>…</think> spans if a server returned reasoning in content."""
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def _registry() -> dict[str, Callable[[GradeContext], GradeResult]]:
    from . import bfcl, bigcodebench, fixture, gitchameleon, mlcq, polybench, prbench, repotrans, rubric, safim, swtbench

    return {
        "rubric_v1": rubric.grade,
        "bigcodebench_v1": bigcodebench.grade,
        "safim_v1": safim.grade,
        "gitchameleon_v1": gitchameleon.grade,
        "mlcq_v1": mlcq.grade,
        "prbench_v1": prbench.grade,
        "polybench_v1": polybench.grade,
        "swtbench_v1": swtbench.grade,
        "bfcl_v1": bfcl.grade,
        "repotrans_v1": repotrans.grade,
        "fixture_python_v1": fixture.grade_python,
        "fixture_agent_v1": fixture.grade_agent,
    }


GRADER_FOR_SUBTASK = {
    "repo_qa": "rubric_v1",
    "commit_message": "rubric_v1",
    "module_summary": "rubric_v1",
    "bigcodebench_instruct": "bigcodebench_v1",
    "safim_block": "safim_v1",
    "safim_control": "safim_v1",
    "safim_api": "safim_v1",
    "gitchameleon": "gitchameleon_v1",
    "code_smell": "mlcq_v1",
    "pr_review": "prbench_v1",
    "issue_fix": "polybench_v1",
    "test_generation": "swtbench_v1",
    "bfcl_multi_turn": "bfcl_v1",
    "repo_translation": "repotrans_v1",
    "fixture_python": "fixture_python_v1",
    "fixture_agent": "fixture_agent_v1",
}


def get_grader(name: str) -> Callable[[GradeContext], GradeResult]:
    reg = _registry()
    if name not in reg:
        raise KeyError(f"unknown grader {name}")
    return reg[name]
