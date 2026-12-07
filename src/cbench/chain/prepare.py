"""`cbench chain-prepare AG-31`: verify the pinned Klavis checkout and write the frozen one-case chain manifest.

Checks the commit, the task path and the step count against the plan, then writes data/cases/<ID>/visible.json, data/hidden/<ID>/
hidden.json and manifest/chain_<id>.frozen.json (hash-locked). The model never sees verifier files: only the instructions.
"""
from __future__ import annotations

from pathlib import Path

from ..util import REPO_ROOT, atomic_write_json, load_json, now_iso, sha256_obj
from .task import CHAINS, KLAVIS_URL, PINNED_COMMIT, head_commit, load_task

REPO_DIRNAME = "klavis-multistep-swe"


def prepare(plan_id: str, repos_dir: Path | None = None, out_root: Path | None = None) -> dict:
    if plan_id not in CHAINS:
        raise SystemExit(f"unknown chain {plan_id}; known: {sorted(CHAINS)}")
    task_name, want_steps = CHAINS[plan_id]
    repos = Path(repos_dir or REPO_ROOT / "data" / "repos")
    root = Path(out_root or REPO_ROOT)
    repo = repos / REPO_DIRNAME
    commit = head_commit(repo)
    if commit != PINNED_COMMIT:
        raise SystemExit(f"checkout is at {commit}, expected the pinned {PINNED_COMMIT}")
    task = load_task(repo / "tasks" / task_name)
    if len(task.steps) != want_steps:
        raise SystemExit(f"{task_name}: {len(task.steps)} steps found, the plan says {want_steps}")
    for s in task.steps:
        if not (s.tests_dir / "Dockerfile").exists() or not (s.tests_dir / "test.sh").exists():
            raise SystemExit(f"{task_name}/{s.name}: verifier Dockerfile or test.sh missing")
    visible = {"plan_id": plan_id, "repo_dir": REPO_DIRNAME, "task_path": f"tasks/{task_name}", "task": task.name,
               "commit": commit, "source_url": KLAVIS_URL, "n_steps": len(task.steps), "agent_network": task.agent_network,
               "steps": [{"name": s.name, "instruction_sha256": s.instruction_sha256, "agent_timeout_s": s.agent_timeout_s,
                          "verifier_timeout_s": s.verifier_timeout_s} for s in task.steps]}
    hidden = {"note": "verifiers and reference solutions stay in the pinned checkout, never in a model workspace",
              "verifier_dirs": [f"tasks/{task_name}/steps/{s.name}/tests" for s in task.steps]}
    atomic_write_json(root / "data" / "cases" / plan_id / "visible.json", visible)
    atomic_write_json(root / "data" / "hidden" / plan_id / "hidden.json", hidden)
    case = {"pilot_id": plan_id, "category": "agentic", "subtask": "multi_step_chain", "mode": "chain",
            "source": {"name": "klavis_multistep_swe", "dataset": "Klavis AI Multi-step SWE", "url": KLAVIS_URL, "version": commit,
                       "native_id": f"tasks/{task_name}", "record_sha256": sha256_obj(visible)},
            "repository": None, "prompt_builder": "chain_v1", "grader": "klavis_chain_v1",
            "allowed_tools": ["bash", "read_file", "write_file", "replace_in_file", "list_dir", "search"], "support_status": "supported",
            "input_hash": sha256_obj(visible), "hidden_hash": sha256_obj(hidden),
            "flags": [{"code": "long_chain", "severity": "info",
                       "message": f"{len(task.steps)} dependent steps; agent caps total {task.total_agent_cap_h:.1f} h, verifier caps {task.total_verifier_cap_h:.1f} h."}]}
    path = root / "manifest" / f"chain_{plan_id.lower().replace('-', '')}.frozen.json"
    if path.exists():       # keep the frozen manifest (its hash identifies the run); only the case files are (re)written
        man = load_json(path)
        if man["cases"][0]["input_hash"] != sha256_obj(visible) or man["cases"][0]["hidden_hash"] != sha256_obj(hidden):
            raise SystemExit(f"{path} does not match the verified checkout; refusing to overwrite a frozen manifest")
        return {"manifest": str(path), "task": task_name, "steps": len(task.steps), "commit": commit, "reused": True,
                "agent_cap_h": task.total_agent_cap_h, "verifier_cap_h": task.total_verifier_cap_h,
                "per_step": [(s.name, s.agent_timeout_s, s.verifier_timeout_s) for s in task.steps]}
    man = {"name": f"chain-{plan_id}", "schema": 1, "frozen_at": now_iso(), "freeze_status": "final", "open_items": [],
           "decisions": [], "category_counts": {"agentic": 1}, "evaluator_pins": {"klavis_multistep_swe": commit},
           "membership_note": "Finalist chain; separate from the 40-case pilot.", "cases": [case]}
    man["manifest_sha256"] = sha256_obj({k: v for k, v in man.items() if k != "manifest_sha256"})
    atomic_write_json(path, man)
    return {"manifest": str(path), "task": task_name, "steps": len(task.steps), "commit": commit,
            "agent_cap_h": task.total_agent_cap_h, "verifier_cap_h": task.total_verifier_cap_h,
            "per_step": [(s.name, s.agent_timeout_s, s.verifier_timeout_s) for s in task.steps]}
