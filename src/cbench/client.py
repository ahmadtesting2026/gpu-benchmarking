"""OpenAI-compatible chat client with streaming telemetry.

Records, per model call: time to first token (first streamed delta of any kind),
request latency, token usage (as reported by the server; otherwise 'unavailable'),
tool calls, finish reason and any transport error. Nothing here is billed per call:
self-hosted calls consume GPU time already accounted for in the hosting timeline.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from . import UNAVAILABLE
from .util import now_iso


@dataclass
class CallRecord:
    started_at: str
    request_messages_count: int
    content: str = ""
    reasoning_content: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    finish_reason: str | None = None
    prompt_tokens: int | str = UNAVAILABLE
    completion_tokens: int | str = UNAVAILABLE
    reasoning_tokens: int | str = UNAVAILABLE
    cached_prompt_tokens: int | str = UNAVAILABLE
    ttft_s: float | str = UNAVAILABLE
    latency_s: float = 0.0
    generation_tps: float | str = UNAVAILABLE
    error: str | None = None
    http_status: int | None = None
    malformed_tool_calls: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


class ChatClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "EMPTY",
        timeout_s: float = 600.0,
        extra_headers: dict | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.headers = {"Authorization": f"Bearer {api_key}", **(extra_headers or {})}
        self.timeout = httpx.Timeout(timeout_s, connect=10.0)

    # -- discovery -----------------------------------------------------------
    def list_models(self) -> list[str]:
        r = httpx.get(f"{self.base_url}/models", headers=self.headers, timeout=10.0)
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    # -- chat ----------------------------------------------------------------
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int = 2048,
        sampling: dict | None = None,
        extra_body: dict | None = None,
        stream: bool = True,
        case_header: str | None = None,
    ) -> CallRecord:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        if stream:
            body["stream_options"] = {"include_usage": True}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        body.update(sampling or {})
        body.update(extra_body or {})
        headers = dict(self.headers)
        if case_header:
            # Used only by the mock server to pick a script; real servers ignore it.
            headers["X-Cbench-Case"] = case_header

        rec = CallRecord(started_at=now_iso(), request_messages_count=len(messages))
        t0 = time.monotonic()
        first_token_t: float | None = None
        try:
            if stream:
                first_token_t = self._stream(body, headers, rec, t0)
            else:
                r = httpx.post(
                    f"{self.base_url}/chat/completions", json=body, headers=headers, timeout=self.timeout
                )
                rec.http_status = r.status_code
                r.raise_for_status()
                data = r.json()
                choice = data["choices"][0]
                msg = choice.get("message", {})
                rec.content = msg.get("content") or ""
                rec.reasoning_content = msg.get("reasoning_content") or msg.get("reasoning") or ""
                rec.tool_calls = msg.get("tool_calls") or []
                rec.finish_reason = choice.get("finish_reason")
                self._apply_usage(rec, data.get("usage"))
        except httpx.HTTPStatusError as e:
            rec.error = f"http_{e.response.status_code}: {e.response.text[:500]}"
            rec.http_status = e.response.status_code
        except (httpx.TransportError, httpx.TimeoutException) as e:
            rec.error = f"transport: {type(e).__name__}: {e}"
        except (json.JSONDecodeError, KeyError, IndexError) as e:
            rec.error = f"malformed_response: {type(e).__name__}: {e}"
        rec.latency_s = round(time.monotonic() - t0, 4)
        if first_token_t is not None:
            rec.ttft_s = round(first_token_t - t0, 4)
            gen_time = rec.latency_s - rec.ttft_s
            if isinstance(rec.completion_tokens, int) and gen_time > 0 and rec.completion_tokens > 1:
                rec.generation_tps = round((rec.completion_tokens - 1) / gen_time, 2)
        rec.malformed_tool_calls = sum(1 for tc in rec.tool_calls if not _valid_tool_call(tc))
        return rec

    def _stream(self, body: dict, headers: dict, rec: CallRecord, t0: float) -> float | None:
        first: float | None = None
        tc_acc: dict[int, dict] = {}
        with httpx.stream(
            "POST", f"{self.base_url}/chat/completions", json=body, headers=headers, timeout=self.timeout
        ) as r:
            rec.http_status = r.status_code
            if r.status_code >= 400:
                r.read()
                raise httpx.HTTPStatusError("error", request=r.request, response=r)
            for line in r.iter_lines():
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                chunk = json.loads(payload)
                if chunk.get("usage"):
                    self._apply_usage(rec, chunk["usage"])
                for choice in chunk.get("choices", []):
                    delta = choice.get("delta", {}) or {}
                    got = False
                    if delta.get("content"):
                        rec.content += delta["content"]
                        got = True
                    rc = delta.get("reasoning_content") or delta.get("reasoning")
                    if rc:
                        rec.reasoning_content += rc
                        got = True
                    for tcd in delta.get("tool_calls") or []:
                        got = True
                        idx = tcd.get("index", 0)
                        acc = tc_acc.setdefault(
                            idx, {"id": None, "type": "function", "function": {"name": "", "arguments": ""}}
                        )
                        if tcd.get("id"):
                            acc["id"] = tcd["id"]
                        fn = tcd.get("function") or {}
                        if fn.get("name"):
                            acc["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            acc["function"]["arguments"] += fn["arguments"]
                    if got and first is None:
                        first = time.monotonic()
                    if choice.get("finish_reason"):
                        rec.finish_reason = choice["finish_reason"]
        rec.tool_calls = [tc_acc[i] for i in sorted(tc_acc)]
        for i, tc in enumerate(rec.tool_calls):
            if not tc["id"]:
                tc["id"] = f"call_{i}"
        return first

    @staticmethod
    def _apply_usage(rec: CallRecord, usage: dict | None) -> None:
        if not usage:
            return
        if usage.get("prompt_tokens") is not None:
            rec.prompt_tokens = usage["prompt_tokens"]
        if usage.get("completion_tokens") is not None:
            rec.completion_tokens = usage["completion_tokens"]
        det = usage.get("completion_tokens_details") or {}
        if det.get("reasoning_tokens") is not None:
            rec.reasoning_tokens = det["reasoning_tokens"]
        pdet = usage.get("prompt_tokens_details") or {}
        if pdet.get("cached_tokens") is not None:
            rec.cached_prompt_tokens = pdet["cached_tokens"]


def _valid_tool_call(tc: dict) -> bool:
    fn = tc.get("function") or {}
    if not fn.get("name"):
        return False
    try:
        args = json.loads(fn.get("arguments") or "{}")
    except json.JSONDecodeError:
        return False
    return isinstance(args, dict)


def parse_tool_args(tc: dict) -> dict | None:
    try:
        args = json.loads((tc.get("function") or {}).get("arguments") or "{}")
        return args if isinstance(args, dict) else None
    except json.JSONDecodeError:
        return None
