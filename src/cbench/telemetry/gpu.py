"""nvidia-smi sampler (utilisation, memory) written to CSV in a background thread."""
from __future__ import annotations

import csv
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .. import UNAVAILABLE
from ..util import now_iso

FIELDS = ["index", "name", "utilization.gpu", "utilization.memory", "memory.used", "memory.total",
          "power.draw", "temperature.gpu"]


def nvidia_smi_available() -> bool:
    return shutil.which("nvidia-smi") is not None


def query_once() -> list[dict] | None:
    try:
        p = subprocess.run(["nvidia-smi", f"--query-gpu={','.join(FIELDS)}", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    rows = []
    for line in p.stdout.strip().splitlines():
        vals = [v.strip() for v in line.split(",")]
        rows.append(dict(zip(FIELDS, vals)))
    return rows


class GpuSampler(threading.Thread):
    def __init__(self, out_csv: Path, interval_s: float = 2.0):
        super().__init__(daemon=True)
        self.out_csv = Path(out_csv)
        self.interval = interval_s
        self._stop = threading.Event()
        self.status = {"gpu_telemetry": "pending"}

    def run(self) -> None:
        if not nvidia_smi_available():
            self.status = {"gpu_telemetry": UNAVAILABLE, "reason": "nvidia-smi not found on this host"}
            return
        new = not self.out_csv.exists()
        with open(self.out_csv, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["ts"] + FIELDS)
            self.status = {"gpu_telemetry": "sampling", "interval_s": self.interval}
            while not self._stop.is_set():
                rows = query_once()
                if rows is None:
                    self.status = {"gpu_telemetry": UNAVAILABLE, "reason": "nvidia-smi query failed"}
                else:
                    ts = now_iso()
                    for r in rows:
                        w.writerow([ts] + [r.get(k, "") for k in FIELDS])
                    f.flush()
                self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()


def summarize(csv_path: Path, start_iso: str | None = None, end_iso: str | None = None, exclude: list | None = None) -> dict:
    """Mean/peak utilisation and peak memory between two timestamps (ISO strings compare lexically)."""
    if not Path(csv_path).exists():
        return {"status": UNAVAILABLE, "reason": "no GPU samples recorded"}
    util, mem = [], []
    with open(csv_path) as f:
        for row in csv.DictReader(f):
            if start_iso and row["ts"] < start_iso:
                continue
            if end_iso and row["ts"] > end_iso:
                continue
            if exclude and any(a <= row["ts"] <= b for a, b in exclude):   # time excluded from the run's metrics
                continue
            try:
                util.append(float(row["utilization.gpu"]))
                mem.append(float(row["memory.used"]))
            except (ValueError, KeyError):
                continue
    if not util:
        return {"status": UNAVAILABLE, "reason": "no GPU samples in interval"}
    return {"status": "measured", "samples": len(util), "util_mean_pct": round(sum(util) / len(util), 1),
            "util_peak_pct": max(util), "mem_peak_mib": max(mem), "mem_mean_mib": round(sum(mem) / len(mem), 1)}
