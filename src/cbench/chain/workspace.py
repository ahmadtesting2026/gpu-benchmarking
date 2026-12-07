"""Tools for the model in a chain: the same names and output caps as the single-task tools, executed inside the container."""
from __future__ import annotations

import json
import shlex
import time
from dataclasses import dataclass, field

from ..agent.tools import MAX_OUTPUT_CHARS, MAX_READ_LINES, ToolError, ToolEvent, _cap
from .backend import Backend


@dataclass
class ContainerWorkspace:
    backend: Backend
    step_deadline: float                      # time.monotonic() value after which commands are cut off
    edits: int = 0
    builds: int = 0
    events: list[ToolEvent] = field(default_factory=list)

    def _run(self, command: str, timeout_s: int) -> str:
        remaining = int(self.step_deadline - time.monotonic())
        if remaining <= 1:
            raise ToolError("the time budget for this step is used up")
        r = self.backend.exec(command, max(1, min(int(timeout_s), remaining)))
        return r.output if not r.timed_out else r.output + f"\n[command stopped after {timeout_s}s]"

    def bash(self, command: str, timeout_s: int = 300) -> str:
        timeout_s = max(1, min(int(timeout_s or 300), 1800))
        t0 = time.monotonic()
        out = self._run(command, timeout_s)
        self.builds += 1 if any(k in command for k in ("npm run build", "cargo build", "npm test", "cargo test", "pytest")) else 0
        return _cap(out.strip() + f"\n[finished in {time.monotonic() - t0:.1f}s]" if out.strip() else f"[no output; finished in {time.monotonic() - t0:.1f}s]")

    def list_dir(self, path: str = ".", depth: int = 1) -> str:
        depth = max(1, min(int(depth), 3))
        return _cap(self._run(f"find {shlex.quote(path)} -maxdepth {depth} -not -path '*/node_modules/*' -not -path '*/.git/*' "
                              f"-not -path '*/target/*' | sort | head -400", 60) or "(empty)")

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        start = max(1, int(start_line))
        end = int(end_line) if end_line else start + MAX_READ_LINES - 1
        end = min(end, start + MAX_READ_LINES - 1)
        out = self._run(f"sed -n '{start},{end}p' {shlex.quote(path)} | cat -n | sed 's/^ *\\([0-9]*\\)/\\1/' ", 60)
        if not out.strip():
            raise ToolError(f"no such file or empty range: {path}")
        return _cap(out)

    def search(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        g = f"--glob {shlex.quote(glob)} " if glob else ""
        return _cap(self._run(f"rg -n --no-heading --max-count 5 {g}-e {shlex.quote(pattern)} {shlex.quote(path)} | head -60", 60) or "no matches")

    def write_file(self, path: str, content: str) -> str:
        cmd = f"mkdir -p \"$(dirname {shlex.quote(path)})\" && cat > {shlex.quote(path)} <<'CBENCH_EOF'\n{content}\nCBENCH_EOF"
        if "CBENCH_EOF" in content:
            raise ToolError("content contains the reserved marker CBENCH_EOF")
        self._run(cmd, 60)
        self.edits += 1
        return f"wrote {len(content)} characters to {path}"

    def replace_in_file(self, path: str, old: str, new: str) -> str:
        script = ("import sys,json;p,o,n=json.loads(sys.stdin.read());t=open(p,encoding='utf-8').read();c=t.count(o)\n"
                  "if c!=1: print('ERROR: old must occur exactly once; found',c); sys.exit(3)\n"
                  "open(p,'w',encoding='utf-8').write(t.replace(o,n,1)); print('replaced 1 occurrence in',p)")
        payload = json.dumps([path, old, new])
        out = self._run(f"python3 -c {shlex.quote(script)} <<'CBENCH_EOF'\n{payload}\nCBENCH_EOF", 60).strip()
        if out.startswith("ERROR"):
            raise ToolError(out[7:].strip())
        self.edits += 1
        return out
