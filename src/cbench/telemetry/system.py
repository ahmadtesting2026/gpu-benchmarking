"""Host CPU and RAM sampler (Linux /proc). Writes telemetry/system.csv; on hosts without /proc (macOS) it records
'unavailable' with the reason, never zeros."""
from __future__ import annotations

import csv
import threading
from pathlib import Path

from .. import UNAVAILABLE
from ..util import now_iso

FIELDS = ["cpu_pct", "mem_used_mb", "mem_total_mb", "load1"]


def _cpu_times():
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return idle, sum(v)


def _mem():
    d = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, _, rest = line.partition(":")
            d[k] = int(rest.split()[0])
    return (d["MemTotal"] - d["MemAvailable"]) / 1024, d["MemTotal"] / 1024


class SystemSampler(threading.Thread):
    def __init__(self, out_csv: Path, interval_s: float = 2.0):
        super().__init__(daemon=True)
        self.out_csv, self.interval = Path(out_csv), interval_s
        self._stop = threading.Event()
        self.status = {"system_telemetry": "pending"}

    def run(self) -> None:
        if not Path("/proc/stat").exists():
            self.status = {"system_telemetry": UNAVAILABLE, "reason": "/proc not available on this host"}
            return
        new = not self.out_csv.exists()
        prev = _cpu_times()
        with open(self.out_csv, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["ts"] + FIELDS)
            self.status = {"system_telemetry": "sampling", "interval_s": self.interval}
            while not self._stop.wait(self.interval):
                try:
                    idle, total = _cpu_times()
                    di, dt = idle - prev[0], total - prev[1]
                    prev = (idle, total)
                    used, tot = _mem()
                    load1 = float(open("/proc/loadavg").read().split()[0])
                    w.writerow([now_iso(), round(100 * (1 - di / dt), 1) if dt else 0.0, round(used, 0), round(tot, 0), load1])
                    f.flush()
                except Exception:
                    self.status = {"system_telemetry": UNAVAILABLE, "reason": "sampling failed"}

    def stop(self) -> None:
        self._stop.set()
