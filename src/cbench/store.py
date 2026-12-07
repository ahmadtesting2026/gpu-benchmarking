"""Run directory layout and crash-safe persistence.

results/<run_id>/
  run.lock                      flock held by the active runner (prevents two runners)
  run_meta.json                 config snapshot, model config, manifest hash, host info
  events.jsonl                  append-only event log (fsync'd): run/case/attempt/infra events
  attempts/<pid>/attempt-N.started   marker written before an attempt starts
  attempts/<pid>/attempt-N.json      full trace of a finished (or failed) attempt
  cases/<pid>.json              THE scored result for a case (written once, atomically)
  telemetry/gpu.csv, vllm_metrics.csv, telemetry_status.json
  review/                       blinded review packets + map (manual grading)
  run_summary.json              written at the end (complete | incomplete)

Resume rule: a case with cases/<pid>.json is never run or scored again. An attempt marker
without a matching attempt JSON means the process died mid-attempt; on resume it is logged
as an interrupted (infrastructure) attempt and the case is re-attempted. Elapsed time of the
interrupted attempt is preserved through the hosting timeline, so its cost is not lost.
"""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path

from .util import append_jsonl, atomic_write_json, load_json, now_iso, read_jsonl

TERMINAL_STATUSES = {"pass", "fail_model", "unsupported", "timeout", "infra_failure", "pending_manual",
                     "budget_cutoff", "context_limit"}


class RunLockedError(RuntimeError):
    pass


class RunStore:
    def __init__(self, run_dir: str | Path):
        self.dir = Path(run_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        for sub in ("cases", "attempts", "telemetry", "review", "grading", "workspaces"):
            (self.dir / sub).mkdir(exist_ok=True)
        self._lock_fd: int | None = None

    # -- locking ---------------------------------------------------------------
    def acquire_lock(self) -> None:
        fd = os.open(self.dir / "run.lock", os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise RunLockedError(f"another runner holds {self.dir / 'run.lock'}")
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode())
        self._lock_fd = fd

    def release_lock(self) -> None:
        if self._lock_fd is not None:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)
            self._lock_fd = None

    # -- metadata ----------------------------------------------------------------
    def meta_path(self) -> Path:
        return self.dir / "run_meta.json"

    def load_meta(self) -> dict | None:
        return load_json(self.meta_path()) if self.meta_path().exists() else None

    def write_meta(self, meta: dict) -> None:
        atomic_write_json(self.meta_path(), meta)

    def event(self, kind: str, **fields) -> None:
        append_jsonl(self.dir / "events.jsonl", {"ts": now_iso(), "event": kind, **fields})

    def events(self) -> list[dict]:
        return read_jsonl(self.dir / "events.jsonl")

    # -- cases ---------------------------------------------------------------------
    def case_path(self, pid: str) -> Path:
        return self.dir / "cases" / f"{pid}.json"

    def has_result(self, pid: str) -> bool:
        return self.case_path(pid).exists()

    def load_result(self, pid: str) -> dict | None:
        p = self.case_path(pid)
        return load_json(p) if p.exists() else None

    def write_result(self, pid: str, result: dict) -> None:
        p = self.case_path(pid)
        if p.exists():
            raise RuntimeError(f"refusing to overwrite scored result for {pid}")
        atomic_write_json(p, result)
        self.event("case_result", pilot_id=pid, status=result.get("status"))

    def update_result(self, pid: str, result: dict, reason: str) -> None:
        """Only for post-hoc manual grading of pending cases; logged as an event."""
        atomic_write_json(self.case_path(pid), result)
        self.event("case_result_updated", pilot_id=pid, status=result.get("status"), reason=reason)

    def all_results(self) -> dict[str, dict]:
        out = {}
        for p in sorted((self.dir / "cases").glob("*.json")):
            out[p.stem] = load_json(p)
        return out

    # -- attempts ------------------------------------------------------------------
    def attempt_dir(self, pid: str) -> Path:
        d = self.dir / "attempts" / pid
        d.mkdir(parents=True, exist_ok=True)
        return d

    def interrupted_attempts(self, pid: str) -> list[int]:
        d = self.attempt_dir(pid)
        out = []
        for m in d.glob("attempt-*.started"):
            n = int(m.stem.split("-")[1].split(".")[0])
            if not (d / f"attempt-{n}.json").exists():
                out.append(n)
        return sorted(out)

    def next_attempt_no(self, pid: str) -> int:
        d = self.attempt_dir(pid)
        nums = [int(m.name.split("-")[1].split(".")[0]) for m in d.glob("attempt-*.started")]
        return max(nums, default=0) + 1

    def mark_attempt_started(self, pid: str, n: int, info: dict) -> None:
        atomic_write_json(self.attempt_dir(pid) / f"attempt-{n}.started", {"started_at": now_iso(), **info})
        self.event("attempt_started", pilot_id=pid, attempt=n)

    def write_attempt(self, pid: str, n: int, data: dict) -> None:
        atomic_write_json(self.attempt_dir(pid) / f"attempt-{n}.json", data)
        self.event("attempt_finished", pilot_id=pid, attempt=n, outcome=data.get("outcome"))

    def load_attempts(self, pid: str) -> list[dict]:
        d = self.attempt_dir(pid)
        out = []
        for p in sorted(d.glob("attempt-*.json"), key=lambda x: int(x.stem.split("-")[1])):
            out.append(load_json(p))
        return out

    def started_markers(self, pid: str) -> list[dict]:
        d = self.attempt_dir(pid)
        return [json.loads(p.read_text()) | {"attempt": int(p.name.split("-")[1].split(".")[0])}
                for p in sorted(d.glob("attempt-*.started"))]
