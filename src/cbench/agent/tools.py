"""Workspace tools exposed to the model in agentic cases.

The same tool set, schemas, output caps and permissions are used for every model.
All paths are confined to the case workspace. Tool outputs are capped; when a cap
applies the tool says so explicitly (the model can page with start_line/end_line),
so nothing is silently dropped from the model's view.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..sandbox import Sandbox

MAX_READ_LINES = 400
MAX_OUTPUT_CHARS = 16000
MAX_SEARCH_RESULTS = 60
SKIP_DIRS = {".git", ".m2", "node_modules", "__pycache__", ".pytest_cache", "target", ".gradle", "htmlcov"}


class ToolError(Exception):
    pass


def _cap(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[output truncated by tool: showing first {limit} of {len(text)} characters]"


@dataclass
class ToolEvent:
    name: str
    arguments: dict | None
    ok: bool
    duration_s: float
    output_chars: int
    error: str | None = None
    kind: str = "tool"  # tool | build | test


@dataclass
class Workspace:
    root: Path
    writable: bool = False
    build_command: str | None = None
    build_prefetch_command: str | None = None   # dependency download only; the one step allowed network
    build_image: str | None = None
    build_timeout_s: int = 600
    sandbox: Sandbox | None = None
    edits: int = 0
    builds: int = 0
    events: list[ToolEvent] = field(default_factory=list)

    def resolve(self, rel: str) -> Path:
        rel = (rel or ".").strip()
        if rel.startswith("/"):
            rel = rel.lstrip("/")
        p = (self.root / rel).resolve()
        root = self.root.resolve()
        if p != root and root not in p.parents:
            raise ToolError(f"path escapes workspace: {rel}")
        return p

    # -- read-only tools -------------------------------------------------------
    def list_dir(self, path: str = ".", depth: int = 1) -> str:
        base = self.resolve(path)
        if not base.is_dir():
            raise ToolError(f"not a directory: {path}")
        depth = max(1, min(int(depth or 1), 3))
        lines = []
        root_depth = len(base.parts)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            level = len(Path(dirpath).parts) - root_depth
            if level >= depth:
                dirnames[:] = []
            rel = Path(dirpath).relative_to(self.root.resolve())
            for d in dirnames:
                lines.append(f"{rel / d}/")
            for f in sorted(filenames):
                lines.append(str(rel / f))
            if len(lines) > 800:
                lines.append("[listing truncated by tool at 800 entries; list a subdirectory]")
                break
        return _cap("\n".join(lines) or "(empty)")

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        p = self.resolve(path)
        if not p.is_file():
            raise ToolError(f"not a file: {path}")
        text = p.read_text(encoding="utf-8", errors="replace")
        all_lines = text.splitlines()
        n = len(all_lines)
        s = max(1, int(start_line or 1))
        e = int(end_line) if end_line else s + MAX_READ_LINES - 1
        e = min(e, n, s + MAX_READ_LINES - 1)
        body = "\n".join(f"{i}: {all_lines[i - 1]}" for i in range(s, e + 1)) if n else ""
        header = f"[{path}: lines {s}-{e} of {n}]"
        if e < n:
            header += f" (more lines available; call read_file with start_line={e + 1})"
        return _cap(header + "\n" + body)

    def search(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        base = self.resolve(path)
        try:
            rx = re.compile(pattern)
        except re.error as ex:
            raise ToolError(f"invalid regex: {ex}")
        hits = []
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for f in sorted(filenames):
                if glob and not fnmatch.fnmatch(f, glob):
                    continue
                fp = Path(dirpath) / f
                try:
                    if fp.stat().st_size > 2_000_000:
                        continue
                    for i, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                        if rx.search(line):
                            hits.append(f"{fp.relative_to(self.root.resolve())}:{i}: {line.strip()[:200]}")
                            if len(hits) >= MAX_SEARCH_RESULTS:
                                hits.append(f"[search stopped at {MAX_SEARCH_RESULTS} matches; narrow the pattern or path]")
                                return _cap("\n".join(hits))
                except OSError:
                    continue
        return _cap("\n".join(hits) or "no matches")

    # -- edit tools ----------------------------------------------------------
    def write_file(self, path: str, content: str) -> str:
        if not self.writable:
            raise ToolError("workspace is read-only for this task")
        p = self.resolve(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        self.edits += 1
        return f"wrote {len(content)} characters to {path}"

    def replace_in_file(self, path: str, old: str, new: str) -> str:
        if not self.writable:
            raise ToolError("workspace is read-only for this task")
        p = self.resolve(path)
        if not p.is_file():
            raise ToolError(f"not a file: {path}")
        text = p.read_text(encoding="utf-8", errors="replace")
        count = text.count(old)
        if count != 1:
            raise ToolError(f"`old` must occur exactly once in {path}; found {count} occurrences")
        p.write_text(text.replace(old, new, 1), encoding="utf-8")
        self.edits += 1
        return f"replaced 1 occurrence in {path}"

    def run_build(self) -> str:
        if not self.build_command or not self.sandbox:
            raise ToolError("no build command is available for this task")
        self.builds += 1
        pre = ""
        if self.build_prefetch_command:
            p = self.sandbox.run(self.build_prefetch_command, self.root, timeout_s=self.build_timeout_s,
                                 image=self.build_image, network=True)
            if p.returncode != 0:
                pre = f"[dependency resolution exit code {p.returncode}]\n{(p.stdout + p.stderr)[-3000:]}\n"
        r = self.sandbox.run(self.build_command, self.root, timeout_s=self.build_timeout_s, image=self.build_image)
        status = "TIMED OUT" if r.timed_out else f"exit code {r.returncode}"
        out = (r.stdout + "\n" + r.stderr).strip()
        return _cap(pre + f"[build {status} in {r.duration_s:.1f}s]\n" + out[-MAX_OUTPUT_CHARS:])


TOOL_SCHEMAS = {
    "list_dir": {
        "description": "List files and directories under a path in the workspace.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Directory relative to the workspace root", "default": "."},
            "depth": {"type": "integer", "description": "Levels to descend (1-3)", "default": 1}}, "required": []},
    },
    "read_file": {
        "description": f"Read a text file with line numbers. Returns at most {MAX_READ_LINES} lines per call; page with start_line.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "start_line": {"type": "integer", "default": 1},
            "end_line": {"type": "integer"}}, "required": ["path"]},
    },
    "search": {
        "description": "Search files for a regular expression; returns path:line: text matches.",
        "parameters": {"type": "object", "properties": {
            "pattern": {"type": "string"}, "path": {"type": "string", "default": "."},
            "glob": {"type": "string", "description": "Optional filename glob, e.g. *.py"}}, "required": ["pattern"]},
    },
    "write_file": {
        "description": "Create or overwrite a file in the workspace with the given content.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
    },
    "replace_in_file": {
        "description": "Replace one exact, unique occurrence of `old` with `new` in a file.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}},
            "required": ["path", "old", "new"]},
    },
    "bash": {
        "description": "Run a shell command in the task container (working directory /app) and return its output. "
                       "Use it to install dependencies, build, run tests and inspect the project. Long commands are stopped at `timeout_s`.",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string", "description": "Shell command to run with bash"},
            "timeout_s": {"type": "integer", "description": "Stop the command after this many seconds (default 300, maximum 1800)", "default": 300}},
            "required": ["command"]},
    },
    "run_build": {
        "description": "Compile the target project and run its public tests in an isolated sandbox. Returns the build log tail.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


def tool_specs(names: list[str]) -> list[dict]:
    return [{"type": "function", "function": {"name": n, **TOOL_SCHEMAS[n]}} for n in names]


def dispatch(ws: Workspace, name: str, args: dict | None, allowed: list[str]) -> tuple[str, ToolEvent]:
    t0 = time.monotonic()
    kind = "build" if name == "run_build" else "tool"
    if args is None:
        out, ev = "ERROR: tool arguments were not valid JSON object", ToolEvent(name, None, False, 0.0, 0, "invalid_arguments", kind)
        ws.events.append(ev)
        return out, ev
    fn: Callable | None = getattr(ws, name, None) if name in allowed else None
    if fn is None:
        out = f"ERROR: unknown or disallowed tool `{name}`. Allowed: {', '.join(allowed)}"
        ev = ToolEvent(name, args, False, round(time.monotonic() - t0, 4), len(out), "unknown_tool", kind)
        ws.events.append(ev)
        return out, ev
    try:
        out = fn(**args)
        ev = ToolEvent(name, args, True, round(time.monotonic() - t0, 4), len(out), None, kind)
    except TypeError as ex:
        out = f"ERROR: bad arguments for {name}: {ex}"
        ev = ToolEvent(name, args, False, round(time.monotonic() - t0, 4), len(out), "bad_arguments", kind)
    except ToolError as ex:
        out = f"ERROR: {ex}"
        ev = ToolEvent(name, args, False, round(time.monotonic() - t0, 4), len(out), "tool_error", kind)
    ws.events.append(ev)
    return out, ev


def summarize_args(args: dict | None) -> str:
    if args is None:
        return "<invalid>"
    s = json.dumps({k: (v if not isinstance(v, str) or len(v) < 120 else v[:120] + "…") for k, v in args.items()})
    return s[:300]
