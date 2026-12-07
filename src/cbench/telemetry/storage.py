"""Disk-usage snapshots on the VM, taken at labelled stages (after bootstrap, after weights
download, after images, after the run). Written to <session>/storage.jsonl; missing pieces are
recorded as "unavailable" with a reason, never 0."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .. import UNAVAILABLE
from ..util import append_jsonl, now_iso, read_jsonl

GB = 1e9


def _du_bytes(p: Path) -> int | None:
    if not p.exists():
        return None
    try:
        out = subprocess.run(["du", "-sk", str(p)], capture_output=True, text=True, timeout=300).stdout.split()[0]
        return int(out) * 1024
    except Exception:
        return None


def _docker_df() -> dict | str:
    if not shutil.which("docker"):
        return UNAVAILABLE
    try:
        r = subprocess.run(["docker", "system", "df", "--format", "{{json .}}"], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return UNAVAILABLE
        out = {}
        for line in r.stdout.splitlines():
            d = json.loads(line)
            out[d["Type"]] = {"size": d.get("Size"), "reclaimable": d.get("Reclaimable"), "count": d.get("TotalCount")}
        return out
    except Exception:
        return UNAVAILABLE


def snapshot(session_dir: Path, label: str, extra_paths: dict[str, str] | None = None) -> dict:
    du = shutil.disk_usage("/")
    paths = {"venv": ".venv", "results": "results", "weights": str(Path.home() / "weights"),
             "harness": str(Path.home() / "harness")} | (extra_paths or {})
    sizes = {}
    for k, p in paths.items():
        b = _du_bytes(Path(p))
        sizes[k] = round(b / GB, 2) if b is not None else UNAVAILABLE
    rec = {"ts": now_iso(), "label": label, "disk_total_gb": round(du.total / GB, 1), "disk_used_gb": round(du.used / GB, 1),
           "disk_free_gb": round(du.free / GB, 1), "dirs_gb": sizes, "docker": _docker_df()}
    append_jsonl(Path(session_dir) / "storage.jsonl", rec)
    return rec


def load(session_dir: Path) -> list[dict]:
    p = Path(session_dir) / "storage.jsonl"
    return read_jsonl(p) if p.exists() else []
