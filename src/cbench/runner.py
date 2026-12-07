"""Benchmark runner: executes manifest cases against an OpenAI-compatible endpoint.

Guarantees:
  * results are saved after every case (atomic per-case file + fsync'd event log);
  * a completed case is never re-run or re-scored on resume;
  * infrastructure failures are retried (bounded) and every attempt's trace and timing kept;
  * the run is reported as incomplete if interrupted, budget-limited, or cases remain.
"""
from __future__ import annotations

import platform
import shutil
import socket
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import CATEGORIES, UNAVAILABLE, __version__
from .agent.bfcl_loop import run_bfcl
from .agent.loop import AttemptOutput, InfraError, Limits, run_agent
from .agent.tools import Workspace
from .client import ChatClient
from .config import api_key, sampling_params
from .graders import GradeContext, GradeResult, get_grader
from .prompts import build_messages
from .sandbox import make_sandbox
from .store import RunStore
from .telemetry import gpu as gpu_tel
from .telemetry import hosting
from .telemetry import vllm_metrics as vm
from .util import REPO_ROOT, atomic_write_json, load_json, median, now_iso, percentile, sha256_obj


def load_manifest(path: str | Path) -> dict:
    m = load_json(path)
    body = {k: v for k, v in m.items() if k != "manifest_sha256"}
    if m.get("manifest_sha256") and m["manifest_sha256"] != sha256_obj(body):
        raise ValueError(f"manifest {path} hash mismatch: it was modified after freezing")
    return m


def case_limits(cfg: dict, case: dict) -> Limits:
    base = dict(cfg.get("limits", {}))
    base.update((cfg.get("limits_by_mode") or {}).get(case["mode"], {}))
    base.update(case.get("limits") or {})
    # limits_floor raises (never lowers) a per-case limit: used by sensitivity runs, since the frozen manifest bakes in the defaults
    for k, v in (cfg.get("limits_floor") or {}).items():
        base[k] = max(int(base.get(k, 0)), int(v))
    return Limits(context_tokens=int(base["context_tokens"]), max_output_tokens=int(base["max_output_tokens"]),
                  max_turns=int(base["max_turns"]), time_limit_s=float(base["time_limit_s"]),
                  wrap_up_reserve_tokens=int(base.get("wrap_up_reserve_tokens", 2048)))


def prepare_workspace(cfg: dict, case: dict, visible: dict, dest: Path, sandbox) -> Workspace | None:
    spec = visible.get("workspace") or {"kind": "none"}
    kind = spec["kind"]
    if kind == "none":
        return None
    if dest.exists():
        shutil.rmtree(dest)
    if kind == "files":
        dest.mkdir(parents=True)
        for rel, content in spec["files"].items():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_text(content, encoding="utf-8")
    elif kind == "repo_snapshot":
        src = REPO_ROOT / cfg["repos_dir"] / spec["path"] if not Path(spec["path"]).is_absolute() else Path(spec["path"])
        if not src.exists():
            raise InfraError(f"workspace source missing: {src} (run `cbench prepare`)")
        ignore = None if spec.get("keep_git") else shutil.ignore_patterns(".git")
        shutil.copytree(src, dest, symlinks=True, ignore=ignore)
    elif kind == "repotrans":
        root = REPO_ROOT / cfg["repos_dir"] / spec["path"]
        if not root.exists():
            raise InfraError(f"workspace source missing: {root} (run `cbench prepare`)")
        shutil.copytree(root, dest, symlinks=True)
    else:
        raise InfraError(f"unknown workspace kind {kind}")
    ws = Workspace(root=dest, writable=bool(spec.get("writable")), sandbox=sandbox)
    b = visible.get("build")
    if b:
        ws.build_command = b["command"]
        ws.build_prefetch_command = b.get("prefetch_command")
        ws.build_image = b.get("image")
        ws.build_timeout_s = int(b.get("timeout_s", 600))
    return ws


def usage_summary(calls: list[dict]) -> dict:
    def ints(key):
        vals = [c[key] for c in calls if isinstance(c.get(key), int)]
        return vals, len(vals) == len(calls) and bool(calls)

    out: dict = {"model_calls": len(calls)}
    for key in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_prompt_tokens"):
        vals, complete = ints(key)
        out[key] = sum(vals) if complete else (UNAVAILABLE if not vals else {"partial_sum": sum(vals), "calls_reporting": len(vals)})
    ttft = [c["ttft_s"] for c in calls if isinstance(c.get("ttft_s"), (int, float))]
    lat = [c["latency_s"] for c in calls if isinstance(c.get("latency_s"), (int, float))]
    tps = [c["generation_tps"] for c in calls if isinstance(c.get("generation_tps"), (int, float))]
    out["ttft_s"] = {"median": median(ttft), "p95": percentile(ttft, 95), "n": len(ttft)} if ttft else UNAVAILABLE
    out["latency_s"] = {"median": median(lat), "p95": percentile(lat, 95), "n": len(lat), "sum": round(sum(lat), 3)}
    out["generation_tps_median"] = median(tps) if tps else UNAVAILABLE
    out["reasoning_chars"] = sum(len(c.get("reasoning_content") or "") for c in calls)
    out["length_truncations"] = sum(1 for c in calls if c.get("finish_reason") == "length")
    out["call_errors"] = sum(1 for c in calls if c.get("error"))
    return out


class Runner:
    def __init__(self, cfg: dict, model: dict, run_id: str, session_dir: Path | None = None,
                 pricing: dict | None = None, case_filter: list[str] | None = None, mock: bool = False):
        self.cfg = cfg
        self.model = model
        self.run_id = run_id
        self.store = RunStore(Path(cfg["output_dir"]) / run_id)
        self.session_dir = Path(session_dir) if session_dir else Path(cfg["output_dir"]) / "session"
        self.pricing = pricing
        self.case_filter = set(case_filter or [])
        self.mock = mock
        self.client = ChatClient(cfg["endpoint"]["base_url"], model.get("served_model_name", model["id"]),
                                 api_key(cfg), timeout_s=float(cfg["endpoint"].get("request_timeout_s", 900)))
        self.sampling, self.extra_body = sampling_params(model)
        sb = cfg.get("sandbox") or {}
        self.sandbox = make_sandbox(sb.get("kind", "auto"), memory=sb.get("memory", "4g"), cpus=str(sb.get("cpus", "2")),
                                    platform=sb.get("platform"))
        self.manifest = load_manifest(cfg["manifest"])
        self.count_tokens = None
        self._lock = threading.Lock()
        self.stop_reason: str | None = None

    # -- run-level ---------------------------------------------------------------
    def _meta(self) -> dict:
        return {
            "run_id": self.run_id, "created_at": now_iso(), "cbench_version": __version__,
            "mock": self.mock, "model": {k: v for k, v in self.model.items() if not k.startswith("_")},
            "model_config_path": self.model.get("_config_path"),
            "manifest_path": self.cfg["manifest"], "manifest_sha256": self.manifest.get("manifest_sha256"),
            "manifest_name": self.manifest.get("name"), "run_config": self.cfg,
            "sandbox": self.sandbox.kind, "host": {"hostname": socket.gethostname(), "platform": platform.platform(),
                                                   "machine": platform.machine(), "python": platform.python_version()},
            "concurrency": int(self.cfg.get("concurrency", 1)),
        }

    def selected_cases(self) -> list[dict]:
        cases = self.manifest["cases"]
        if self.case_filter:
            cases = [c for c in cases if c["pilot_id"] in self.case_filter]
        return cases

    def run(self) -> dict:
        self.store.acquire_lock()
        try:
            meta = self.store.load_meta()
            if meta is None:
                self.store.write_meta(self._meta())
            elif meta.get("manifest_sha256") != self.manifest.get("manifest_sha256"):
                raise RuntimeError("resume refused: manifest changed since this run started")
            elif meta["model"].get("revision") != self.model.get("revision"):
                raise RuntimeError("resume refused: model revision differs from the run's recorded revision")
            from .tokens import counter_for

            self.count_tokens = None if self.mock else counter_for(self.model)
            self.store.event("run_resumed" if meta else "run_started", model=self.model["id"], pid_filter=sorted(self.case_filter))
            hosting.mark(self.session_dir, "scoring_start", model=self.model["id"], run_id=self.run_id)
            samplers = self._start_samplers()
            try:
                todo = [c for c in self.selected_cases() if not self.store.has_result(c["pilot_id"])]
                skipped = len(self.selected_cases()) - len(todo)
                if skipped:
                    self.store.event("resume_skip_completed", count=skipped)
                conc = max(1, int(self.cfg.get("concurrency", 1)))
                if conc == 1:
                    for c in todo:
                        if not self._budget_ok():
                            break
                        self.run_case(c)
                else:
                    with ThreadPoolExecutor(max_workers=conc) as ex:
                        for c in todo:
                            if not self._budget_ok():
                                break
                            ex.submit(self.run_case, c)
            except KeyboardInterrupt:
                self.stop_reason = "interrupted"
                self.store.event("run_interrupted")
                raise
            finally:
                for s in samplers:
                    s.stop()
                hosting.mark(self.session_dir, "scoring_end", model=self.model["id"], run_id=self.run_id)
                summary = self.finalize(samplers)
            return summary
        finally:
            self.store.release_lock()

    def _start_samplers(self):
        tel = self.cfg.get("telemetry") or {}
        g = gpu_tel.GpuSampler(self.store.dir / "telemetry" / "gpu.csv", tel.get("gpu_sample_interval_s", 2))
        m = vm.MetricsSampler(self.cfg["endpoint"]["base_url"], self.store.dir / "telemetry" / "vllm_metrics.csv",
                              tel.get("vllm_metrics_interval_s", 5))
        from .telemetry import system as sys_tel

        sysm = sys_tel.SystemSampler(self.store.dir / "telemetry" / "system.csv", tel.get("gpu_sample_interval_s", 2))
        g.start()
        m.start()
        sysm.start()
        return [g, m, sysm]

    def _budget_ok(self) -> bool:
        limit = (self.cfg.get("budget") or {}).get("run_spend_limit_usd")
        if limit is None or self.pricing is None:
            return True
        from .cost import spend_to_date

        spent = spend_to_date(self.pricing, hosting.load(self.session_dir))
        margin = float((self.cfg.get("budget") or {}).get("stop_margin_usd", 0.5))
        if spent["gross_usd"] is not None and spent["gross_usd"] + margin >= float(limit):
            self.stop_reason = "budget_cutoff"
            self.store.event("budget_cutoff", spent_usd=spent["gross_usd"], limit_usd=limit)
            return False
        return True

    def finalize(self, samplers=None) -> dict:
        results = self.store.all_results()
        cases = self.selected_cases()
        missing = [c["pilot_id"] for c in cases if c["pilot_id"] not in results]
        summary = {
            "run_id": self.run_id, "finished_at": now_iso(), "assigned": len(cases), "recorded": len(results),
            "missing": missing, "complete": not missing and self.stop_reason is None,
            "stop_reason": self.stop_reason or ("cases_missing" if missing else None),
            "telemetry_status": [s.status for s in samplers] if samplers else None, "mock": self.mock,
        }
        atomic_write_json(self.store.dir / "run_summary.json", summary)
        atomic_write_json(self.store.dir / "telemetry" / "telemetry_status.json", summary["telemetry_status"] or [])
        return summary

    # -- case-level --------------------------------------------------------------
    def run_case(self, case: dict) -> dict:
        pid = case["pilot_id"]
        visible = load_json(Path(self.cfg["cases_dir"]) / pid / "visible.json")
        if sha256_obj(visible) != case["input_hash"]:
            raise RuntimeError(f"{pid}: visible input hash does not match the frozen manifest")
        for n in self.store.interrupted_attempts(pid):
            self.store.event("interrupted_attempt_detected", pilot_id=pid, attempt=n,
                             note="process died mid-attempt; counted as infrastructure retry, cost kept in hosting time")
            self.store.write_attempt(pid, n, {"attempt": n, "outcome": "interrupted", "infra_error": "process interrupted"})
        max_retries = int(self.cfg.get("infra_retries", 2))
        attempts_meta = [{"attempt": a["attempt"], "outcome": a.get("outcome"), "wall_s": a.get("wall_s"),
                          "infra_error": a.get("infra_error")} for a in self.store.load_attempts(pid)]
        case_t0 = now_iso()
        result = None
        for _ in range(max_retries + 1):
            n = self.store.next_attempt_no(pid)
            self.store.mark_attempt_started(pid, n, {"pilot_id": pid})
            res = self._attempt(case, visible, n)
            attempts_meta.append({k: res[k] for k in ("attempt", "outcome", "wall_s", "infra_error")})
            if res["outcome"] != "infra_retry":
                result = res
                break
        if result is None:
            result = res
            result["status"] = "infra_failure"
        infra_retries = sum(1 for a in attempts_meta if a["outcome"] in ("infra_retry", "interrupted"))
        record = {
            "pilot_id": pid, "category": case["category"], "subtask": case["subtask"], "run_id": self.run_id,
            "model_id": self.model["id"], "model_revision": self.model.get("revision"), "mock": self.mock,
            "status": result["status"], "first_valid_attempt": result["attempt"] if result["status"] != "infra_failure" else None,
            "support_status": case.get("support_status", "supported"), "attempts": attempts_meta,
            "infra_retries": infra_retries, "termination": result.get("termination"), "grade": result.get("grade"),
            "timing": result.get("timing"), "usage": result.get("usage"), "agent": result.get("agent"),
            "telemetry": result.get("telemetry"), "limits": result.get("limits"), "case_started_at": case_t0,
            "sampling": self.sampling, "reasoning": self.model.get("reasoning"),
        }
        self.store.write_result(pid, record)
        return record

    def _attempt(self, case: dict, visible: dict, n: int) -> dict:
        pid = case["pilot_id"]
        limits = case_limits(self.cfg, case)
        t_start_iso, t0 = now_iso(), time.monotonic()
        before = vm.scrape(self.cfg["endpoint"]["base_url"])
        ws_dir = self.store.dir / "workspaces" / pid / f"attempt-{n}"
        out: AttemptOutput | None = None
        infra_error = None
        termination = None
        try:
            if case.get("support_status") == "unsupported":
                raise _Unsupported(case.get("unsupported_reason", "marked unsupported in manifest"))
            if case["mode"] == "chain":
                from .chain.runner import run_chain_case

                out, chain_grade = run_chain_case(
                    cfg=self.cfg, case=case, visible=visible, client=self.client, sampling=self.sampling, extra_body=self.extra_body,
                    count_tokens=self.count_tokens, run_dir=self.store.dir, run_id=self.run_id, budget_ok=self._budget_ok,
                    event=self.store.event)
                ws = None
            else:
                ws = prepare_workspace(self.cfg, case, visible, ws_dir, self.sandbox)
            if case["mode"] == "chain":
                pass
            elif case["mode"] == "bfcl":
                out = run_bfcl(self.client, visible["bfcl_entry"], limits, self.sampling, self.extra_body, pid,
                               executor_namespace=f"cbench_{self.run_id}_{pid}_{n}")
            else:
                msgs = build_messages(case["subtask"], visible)
                out = run_agent(self.client, msgs, case.get("allowed_tools") or [], ws, limits, self.sampling,
                                self.extra_body, case_id=pid, count_tokens=self.count_tokens)
            termination = out.termination
        except _Unsupported as ex:
            termination = "unsupported"
            out = AttemptOutput(termination="unsupported")
            out.extra["reason"] = str(ex)
        except InfraError as ex:
            infra_error = str(ex)
            out = ex.partial or AttemptOutput(termination="infra_error")
        except Exception as ex:  # unexpected runner error = infrastructure, keep traceback
            infra_error = f"{type(ex).__name__}: {ex}"
            out = out or AttemptOutput(termination="infra_error")
            out.extra["traceback"] = traceback.format_exc()[-4000:]
        model_end = time.monotonic()

        grade: GradeResult | None = None
        if infra_error:
            status, outcome = "infra_failure", "infra_retry"
        elif termination == "unsupported":
            status, outcome = "unsupported", "final"
            grade = GradeResult("unsupported", case["grader"], reason=out.extra.get("reason", ""))
        elif termination == "time_limit":
            status, outcome = "timeout", "final"
        elif termination == "context_limit":
            status, outcome = "context_limit", "final"
        elif case["mode"] == "chain":
            grade = chain_grade
            status, outcome = grade.status, "final"
            model_end = time.monotonic() - float(out.extra.get("verifier_s", 0.0))   # verifier time is grading time
        else:
            grade = self._grade(case, visible, out, ws_dir if ws_dir.exists() else None, n)
            status, outcome = grade.status, "final"
            if status == "infra_failure":
                outcome = "final"  # grading infra problems are not fixed by re-querying the model; see `cbench regrade`
        t_end = time.monotonic()
        after = vm.scrape(self.cfg["endpoint"]["base_url"])
        wall = t_end - t0
        grading_s = (t_end - model_end) if grade else 0.0
        timing = {"started_at": t_start_iso, "ended_at": now_iso(), "wall_s": round(wall, 3),
                  "model_s": round(out.model_time_s, 3), "tool_s": round(out.tool_time_s, 3),
                  "grading_s": round(grading_s, 3)}
        timing["unattributed_s"] = round(max(0.0, wall - timing["model_s"] - timing["tool_s"] - timing["grading_s"]), 3)
        ev = out.tool_events
        agent = {"turns": out.turns, "tool_calls": len(ev), "tool_errors": sum(1 for e in ev if not e.get("ok")),
                 "invalid_tool_calls": out.invalid_tool_calls, "malformed_responses": out.malformed_responses,
                 "loop_detected": termination == "loop_detected", "file_edits": out.edits,
                 "builds_or_test_runs": out.builds, "length_truncations": out.length_truncations,
                 "tool_wait_s": round(sum(e.get("duration_s", 0) for e in ev if e.get("kind") == "tool"), 3),
                 "build_test_wait_s": round(sum(e.get("duration_s", 0) for e in ev if e.get("kind") in ("build", "test")), 3)}
        telemetry = {"gpu": gpu_tel.summarize(self.store.dir / "telemetry" / "gpu.csv", t_start_iso, timing["ended_at"]),
                     "vllm": vm.delta(before, after)}
        attempt_record = {"attempt": n, "pilot_id": pid, "outcome": outcome, "status": status, "infra_error": infra_error,
                          "termination": termination, "wall_s": timing["wall_s"], "timing": timing,
                          "output": out.to_dict(), "grade": grade.to_dict() if grade else None}
        self.store.write_attempt(pid, n, attempt_record)
        if grade and grade.detail.get("review_kind"):
            from .review import write_packet

            write_packet(self.store, case, visible, out, grade)
        return {"attempt": n, "outcome": outcome, "status": status, "infra_error": infra_error,
                "termination": termination, "grade": grade.to_dict() if grade else None, "timing": timing,
                "usage": usage_summary(out.calls), "agent": agent, "telemetry": telemetry,
                "limits": limits.__dict__, "wall_s": timing["wall_s"]}

    def _grade(self, case: dict, visible: dict, out: AttemptOutput, ws: Path | None, n: int) -> GradeResult:
        pid = case["pilot_id"]
        hidden_path = Path(self.cfg["hidden_dir"]) / pid
        try:
            hidden = load_json(hidden_path / "hidden.json")
            ctx = GradeContext(case=case, visible=visible, hidden=hidden, hidden_path=hidden_path,
                               attempt=out.to_dict(), workspace=ws,
                               grading_dir=self.store.dir / "grading" / pid / f"attempt-{n}",
                               sandbox=self.sandbox, settings=self.cfg.get("grading", {}) | {"rubrics_dir": self.cfg.get("rubrics_dir", "rubrics")})
            return get_grader(case["grader"])(ctx)
        except Exception as ex:
            return GradeResult("infra_failure", case["grader"], reason=f"grader error: {type(ex).__name__}: {ex}",
                               detail={"traceback": traceback.format_exc()[-3000:]})


class _Unsupported(Exception):
    pass


def regrade(cfg: dict, run_dir: Path, pid: str) -> dict:
    """Re-run the grader on a saved attempt (no model calls). Allowed only for grading
    infrastructure failures, so a scored model outcome is never replaced."""
    store = RunStore(run_dir)
    rec = store.load_result(pid)
    if rec is None or rec["status"] != "infra_failure" or not rec.get("grade"):
        raise RuntimeError(f"{pid}: regrade only applies to cases whose grading failed for infrastructure reasons")
    att = store.load_attempts(pid)[-1]
    manifest = load_manifest(cfg["manifest"])
    case = next(c for c in manifest["cases"] if c["pilot_id"] == pid)
    visible = load_json(Path(cfg["cases_dir"]) / pid / "visible.json")
    out = AttemptOutput(**{k: v for k, v in att["output"].items() if k in AttemptOutput.__dataclass_fields__})
    ws = run_dir / "workspaces" / pid / f"attempt-{att['attempt']}"
    sb = cfg.get("sandbox") or {}
    r = Runner.__new__(Runner)
    r.cfg, r.store = cfg, store
    r.sandbox = make_sandbox(sb.get("kind", "auto"), memory=sb.get("memory", "4g"), cpus=str(sb.get("cpus", "2")))
    g = r._grade(case, visible, out, ws if ws.exists() else None, att["attempt"])
    rec["grade"] = g.to_dict()
    rec["status"] = g.status
    rec.setdefault("regrades", []).append({"at": now_iso(), "status": g.status})
    store.update_result(pid, rec, reason="regrade after grading infrastructure failure")
    return rec


def category_name(key: str) -> str:
    return CATEGORIES.get(key, key)
