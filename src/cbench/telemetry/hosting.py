"""Hosting timeline for one VM session: allocation, model launch, endpoint ready, scoring,
idle periods and release. Events are appended by `cbench hosting mark <event>` (run from the
runbook) and by the runner (scoring_start/scoring_end). Cost uses allocated elapsed time
from vm_allocated to vm_released (or 'now' if still running)."""
from __future__ import annotations

from pathlib import Path

from ..util import append_jsonl, now_iso, parse_iso, read_jsonl

EVENTS = [
    "vm_create_requested", "vm_allocated", "vm_ssh_ready", "weights_download_start", "weights_download_end",
    "images_prepared", "grader_verification_start", "grader_verification_end",
    "model_launch", "endpoint_ready", "smoke_start", "smoke_end", "scoring_start", "scoring_end",
    "model_stopped", "idle_start", "idle_end", "results_exported", "vm_stop_requested", "vm_released",
    "disk_created", "disk_deleted", "note",
    "excluded_start", "excluded_end", "excluded_estimate",
]


def timeline_path(session_dir: Path) -> Path:
    return Path(session_dir) / "hosting.jsonl"


def mark(session_dir: Path, event: str, at: str | None = None, **fields) -> dict:
    if event not in EVENTS:
        raise ValueError(f"unknown hosting event {event}; choose from {', '.join(EVENTS)}")
    rec = {"event": event, "ts": at or now_iso(), **fields}
    append_jsonl(timeline_path(session_dir), rec)
    return rec


def load(session_dir: Path) -> list[dict]:
    return sorted(read_jsonl(timeline_path(session_dir)), key=lambda r: r["ts"])


def first(events: list[dict], name: str, model: str | None = None) -> str | None:
    for e in events:
        if e["event"] == name and (model is None or e.get("model") in (None, model)):
            return e["ts"]
    return None


def last(events: list[dict], name: str, model: str | None = None) -> str | None:
    out = None
    for e in events:
        if e["event"] == name and (model is None or e.get("model") in (None, model)):
            out = e["ts"]
    return out


def hours_between(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    return max(0.0, (parse_iso(b) - parse_iso(a)).total_seconds() / 3600)


def allocated_hours(events: list[dict], now: str | None = None) -> tuple[float | None, bool]:
    """Returns (hours, still_running). Sums every vm_allocated -> vm_released interval, so a VM that is stopped
    overnight and started again is not billed for the time it was stopped. An allocation with no later release
    is still running (counted to `now`)."""
    total, open_at, seen = 0.0, None, False
    for e in events:
        if e["event"] == "vm_allocated":
            seen = True
            if open_at is None:
                open_at = e["ts"]
        elif e["event"] == "vm_released" and open_at is not None:
            total += hours_between(open_at, e["ts"]) or 0.0
            open_at = None
    if not seen:
        return None, False
    if open_at is not None:
        return total + (hours_between(open_at, now or now_iso()) or 0.0), True
    return total, False


def idle_hours(events: list[dict]) -> float:
    total, open_at = 0.0, None
    for e in events:
        if e["event"] == "idle_start":
            open_at = e["ts"]
        elif e["event"] == "idle_end" and open_at:
            total += hours_between(open_at, e["ts"]) or 0.0
            open_at = None
    return total


def excluded(events: list[dict]) -> list[dict]:
    """Time lost to tooling faults (our scripts, not the model or the benchmark): still billed, but excluded from run
    metrics. Two forms: excluded_start/excluded_end pairs (measured) and excluded_estimate with an `hours` field.
    Each item: {start, end, ts, hours, reason, phase, kind} where phase is verification | launch | scoring."""
    out, open_ = [], None
    for e in events:
        if e["event"] == "excluded_start":
            open_ = e
        elif e["event"] == "excluded_end" and open_:
            out.append({"start": open_["ts"], "end": e["ts"], "ts": open_["ts"], "hours": hours_between(open_["ts"], e["ts"]) or 0.0,
                        "reason": open_.get("reason") or open_.get("note", ""), "phase": open_.get("phase", "scoring"), "kind": "measured"})
            open_ = None
        elif e["event"] == "excluded_estimate":
            out.append({"start": None, "end": None, "ts": e["ts"], "hours": float(e.get("hours", 0)), "reason": e.get("reason") or e.get("note", ""),
                        "phase": e.get("phase", "verification"), "kind": "estimate"})
    return out


def allocation_intervals(events: list[dict], now: str | None = None) -> list[tuple[str, str]]:
    """Each vm_allocated -> vm_released stretch (a VM session). The last one runs to `now` if it was never released."""
    out, open_ = [], None
    for e in events:
        if e["event"] == "vm_allocated" and open_ is None:
            open_ = e["ts"]
        elif e["event"] == "vm_released" and open_ is not None:
            out.append((open_, e["ts"]))
            open_ = None
    if open_ is not None:
        out.append((open_, now or now_iso()))
    return out
