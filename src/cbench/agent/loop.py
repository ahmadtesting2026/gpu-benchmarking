"""Generic agent loop: model calls, tool calls, limits and failure classification.

One *attempt* may contain many model calls and tool calls. The loop ends with one of:
  final_answer   model replied without tool calls
  max_turns      turn limit reached
  time_limit     wall-clock limit reached
  loop_detected  same tool call (name+args) issued 3 times in a row
  context_limit  next request would exceed the per-case context limit
  request_rejected  server returned HTTP 4xx (not retried; counted as a model/limit failure)
  wrap_up_turns / wrap_up_context
                 the turn limit or context window was nearly used, so one final call WITHOUT tools
                 asked for the answer (uniform for all models; the answer is graded normally)
Transport errors and HTTP 5xx raise InfraError so the runner can retry the case while
keeping the failed attempt's cost.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

from ..client import CallRecord, ChatClient, parse_tool_args
from .tools import ToolEvent, Workspace, dispatch, summarize_args, tool_specs


class InfraError(Exception):
    def __init__(self, msg: str, partial: "AttemptOutput | None" = None):
        super().__init__(msg)
        self.partial = partial


@dataclass
class Limits:
    context_tokens: int = 16384
    max_output_tokens: int = 4096
    max_turns: int = 1
    time_limit_s: float = 600
    min_output_tokens: int = 256
    wrap_up_reserve_tokens: int = 2048


WRAP_UP_MESSAGE = ("You have reached the {what} for this task. Do not call any more tools. "
                   "Give your final answer now based on what you have found so far.")


@dataclass
class AttemptOutput:
    final_text: str = ""
    termination: str = "final_answer"
    calls: list[dict] = field(default_factory=list)
    tool_events: list[dict] = field(default_factory=list)
    transcript: list[dict] = field(default_factory=list)
    turns: int = 0
    invalid_tool_calls: int = 0
    malformed_responses: int = 0
    length_truncations: int = 0
    edits: int = 0
    builds: int = 0
    model_time_s: float = 0.0
    tool_time_s: float = 0.0
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def approx_tokens(messages: list[dict], tools: list[dict] | None = None) -> int:
    """Conservative character-based estimate (~3.2 chars/token) used when exact counts are unavailable."""
    n = sum(len(json.dumps(m, ensure_ascii=False)) for m in messages)
    if tools:
        n += len(json.dumps(tools))
    return int(n / 3.2) + 16


def _record_call(out: AttemptOutput, rec: CallRecord, step: int) -> None:
    d = rec.to_dict()
    d["step"] = step
    out.calls.append(d)
    out.model_time_s += rec.latency_s
    if rec.finish_reason == "length":
        out.length_truncations += 1


def run_agent(
    client: ChatClient,
    messages: list[dict],
    tool_names: list[str],
    ws: Workspace | None,
    limits: Limits,
    sampling: dict | None = None,
    extra_body: dict | None = None,
    case_id: str | None = None,
    count_tokens: Callable[[list[dict], list[dict] | None], int] | None = None,
) -> AttemptOutput:
    count_tokens = count_tokens or approx_tokens
    tools = tool_specs(tool_names) if tool_names else None
    msgs = list(messages)
    out = AttemptOutput()
    t_start = time.monotonic()
    recent: list[str] = []

    for step in range(limits.max_turns):
        if time.monotonic() - t_start > limits.time_limit_s:
            out.termination = "time_limit"
            break
        prompt_tokens = count_tokens(msgs, tools)
        room = limits.context_tokens - prompt_tokens
        wrap = None
        if tools and step > 0:
            if room < 2 * limits.wrap_up_reserve_tokens:
                wrap = ("wrap_up_context", "context budget")
            elif step == limits.max_turns - 1:
                wrap = ("wrap_up_turns", "turn limit")
        if wrap:
            msgs.append({"role": "user", "content": WRAP_UP_MESSAGE.format(what=wrap[1])})
            prompt_tokens = count_tokens(msgs, None)
            room = limits.context_tokens - prompt_tokens
        if room < limits.min_output_tokens:
            out.termination = "context_limit"
            out.extra["context_at_stop"] = prompt_tokens
            break
        max_tokens = min(limits.max_output_tokens, room)
        rec = client.chat(msgs, tools=None if wrap else tools, max_tokens=max_tokens, sampling=sampling,
                          extra_body=extra_body, case_header=case_id)
        _record_call(out, rec, step)
        out.turns = step + 1
        if rec.error:
            if rec.http_status and 400 <= rec.http_status < 500:
                out.termination = "context_limit" if "context" in rec.error.lower() else "request_rejected"
                out.extra["error"] = rec.error
                break
            out.transcript = msgs
            raise InfraError(rec.error, out)

        assistant: dict = {"role": "assistant", "content": rec.content or None}
        if rec.tool_calls:
            assistant["tool_calls"] = rec.tool_calls
        msgs.append(assistant)

        if wrap or not rec.tool_calls:
            out.final_text = rec.content
            out.termination = wrap[0] if wrap else "final_answer"
            if wrap and rec.tool_calls:
                out.invalid_tool_calls += len(rec.tool_calls)
            break

        if rec.malformed_tool_calls:
            out.malformed_responses += 1
        loop_hit = False
        for tc in rec.tool_calls:
            name = (tc.get("function") or {}).get("name", "")
            args = parse_tool_args(tc)
            if ws is None:
                result, ev = f"ERROR: no tools are available for this task", ToolEvent(name, args, False, 0.0, 0, "no_tools")
            else:
                result, ev = dispatch(ws, name, args, tool_names)
            if not ev.ok:
                out.invalid_tool_calls += 1
            out.tool_time_s += ev.duration_s
            out.tool_events.append({**asdict(ev), "step": step, "args_summary": summarize_args(args)})
            msgs.append({"role": "tool", "tool_call_id": tc.get("id"), "content": result})
            sig = f"{name}:{json.dumps(args, sort_keys=True) if args is not None else '<invalid>'}"
            recent.append(sig)
            if len(recent) >= 3 and len(set(recent[-3:])) == 1:
                loop_hit = True
        if loop_hit:
            out.termination = "loop_detected"
            break
    else:
        out.termination = "max_turns"

    if out.termination != "final_answer" and not out.final_text:
        # Keep the last assistant text (if any) so graders can still inspect it.
        for m in reversed(msgs):
            if m.get("role") == "assistant" and m.get("content"):
                out.final_text = m["content"]
                break
    if ws is not None:
        out.edits, out.builds = ws.edits, ws.builds
    out.transcript = msgs
    return out
