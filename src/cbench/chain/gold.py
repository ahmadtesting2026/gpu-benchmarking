"""`cbench chain-gold AG-31 --steps 1,4,8`: check OUR verifier plumbing against the task's own reference solution.

For each chosen step the task's reference solution (steps/<name>/solution/solve.sh) is applied to a fresh container, the workspace
is snapshotted and verified exactly as a model's work would be. Expected: reward 1.0. A negative control (the untouched baseline
after step 1's agent work is not done) must score below 1.0. If either is wrong, the plumbing is at fault, not a model.
Costs VM time (verifier about 10 minutes per step for AG-31) but no GPU work: run it before starting vLLM.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

from ..util import REPO_ROOT, atomic_write_json, load_yaml, now_iso
from .prepare import REPO_DIRNAME
from .runner import make_docker_backend
from .task import CHAINS, PINNED_COMMIT, head_commit, load_task


def run(plan_id: str, steps: list[int], out_dir: Path, negative: bool = True, repos_dir: Path | None = None,
        cumulative: bool = False) -> dict:
    """cumulative=False: each chosen step's reference solution is applied to the pinned baseline (right for tasks whose solutions replace
    the whole tree, e.g. AG-31). cumulative=True: solutions 1..max(steps) are applied in order in ONE container and the workspace is
    verified after each chosen step (needed when solutions are incremental patches, e.g. AG-32)."""
    name, _ = CHAINS[plan_id]
    repo = Path(repos_dir or REPO_ROOT / "data" / "repos") / REPO_DIRNAME
    if head_commit(repo) != PINNED_COMMIT:
        raise SystemExit("Klavis checkout is not at the pinned commit")
    task = load_task(repo / "tasks" / name)
    b = make_docker_backend({}, task, "gold", plan_id)
    b.build()
    results = []
    out_dir.mkdir(parents=True, exist_ok=True)

    def apply(i: int) -> tuple[bool, float]:
        st = task.steps[i - 1]
        sol = task.task_dir / "steps" / st.name / "solution"
        subprocess.run(["docker", "rm", "-f", "-v", "x"], capture_output=True) if False else None
        subprocess.run(["docker", "exec", b.name, "rm", "-rf", "/solution"], capture_output=True)
        subprocess.run(["docker", "cp", str(sol), f"{b.name}:/solution"], check=True, capture_output=True)
        r = b.exec("bash /solution/solve.sh", 3600)
        if r.returncode != 0:
            print(f"[chain-gold] apply step {i} failed (rc {r.returncode}): {r.output[-600:]}", flush=True)
        return r.returncode == 0, r.duration_s

    def check(kind: str, i: int, applied: bool, apply_s: float):
        st = task.steps[i - 1]
        tgz = out_dir / f"{kind}-{st.name}.tgz"
        b.snapshot(tgz)
        t0 = time.monotonic()
        ver = b.verify(st.name, st.tests_dir, tgz, int(st.verifier_timeout_s), out_dir / f"{kind}-{st.name}_verifier")
        reward = ver.get("reward")
        expect_pass = kind != "negative-baseline"
        good = applied and reward is not None and ((reward == 1.0) if expect_pass else (reward < 1.0))
        results.append({"kind": kind, "step": st.name, "applied": applied, "apply_s": round(apply_s, 1), "reward": reward,
                        "expected": "1.0" if expect_pass else "<1.0", "ok": bool(good), "verifier_s": round(time.monotonic() - t0, 1),
                        "error": ver.get("error")})
        print(f"[chain-gold] {kind} {st.name}: reward={reward} ok={good}", flush=True)

    try:
        if negative:
            b.start()
            check("negative-baseline", 1, True, 0.0)
            b.stop()
        if cumulative:
            b.start()
            for i in range(1, max(steps) + 1):
                ok, secs = apply(i)
                if i in steps:
                    check("reference-cumulative", i, ok, secs)
                if not ok:
                    break
            b.stop()
        else:
            for i in steps:
                b.start()
                ok, secs = apply(i)
                check("reference", i, ok, secs)
                b.stop()
    finally:
        b.stop()
    summary = {"plan_id": plan_id, "commit": PINNED_COMMIT, "checked_at": now_iso(), "cumulative": cumulative, "results": results,
               "all_ok": bool(results) and all(r["ok"] for r in results)}
    atomic_write_json(out_dir / "chain_gold.json", summary)
    return summary


def build_images(plan_id: str, repos_dir: Path | None = None, steps: list[int] | None = None) -> dict:
    """Build the agent image and every step's verifier image BEFORE any timed run: image building is setup, not model work."""
    name, _ = CHAINS[plan_id]
    repo = Path(repos_dir or REPO_ROOT / "data" / "repos") / REPO_DIRNAME
    if head_commit(repo) != PINNED_COMMIT:
        raise SystemExit("Klavis checkout is not at the pinned commit")
    task = load_task(repo / "tasks" / name)
    b = make_docker_backend({}, task, "build", plan_id)
    t0 = time.monotonic()
    b.build()
    res = {"agent_image": b.image, "agent_build_s": round(time.monotonic() - t0, 1), "verifier_images": []}
    print(f"[chain-build] agent image {b.image}: {res['agent_build_s']} s", flush=True)
    for i, st in enumerate(task.steps, 1):
        if steps and i not in steps:
            continue
        t1 = time.monotonic()
        p = subprocess.run(["docker", "build", "-t", f"{b.image}-verify-{st.name}".lower(), str(st.tests_dir)], capture_output=True)
        s = round(time.monotonic() - t1, 1)
        res["verifier_images"].append({"step": st.name, "ok": p.returncode == 0, "build_s": s,
                                       "error": None if p.returncode == 0 else p.stderr.decode(errors="replace")[-800:]})
        print(f"[chain-build] verifier {st.name}: {'ok' if p.returncode == 0 else 'FAILED'} {s} s", flush=True)
    res["all_ok"] = all(v["ok"] for v in res["verifier_images"])
    return res
