"""Two unscored smoke tests run before each model's scored pilot:
  1. ordinary request  -> the endpoint answers a plain chat request;
  2. tool round trip   -> the model calls a tool, the runner executes it and returns a
                          random nonce, and the model's final answer must contain it.
Results go to <session>/smoke/<model>/ — outside the benchmark results. Their elapsed time
is part of the hosting timeline (smoke_start/smoke_end), so their cost is billed, not scored.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path

from .client import ChatClient
from .config import sampling_params
from .telemetry import hosting
from .util import atomic_write_json, now_iso

MAGIC_TOOL = [{"type": "function", "function": {
    "name": "get_magic_number", "description": "Returns today's magic number. Always call this to learn it.",
    "parameters": {"type": "object", "properties": {"seed": {"type": "string", "description": "any string"}},
                   "required": ["seed"]}}}]


def run_smoke(client: ChatClient, model: dict, session_dir: Path, max_tokens: int = 2048) -> dict:
    sampling, extra = sampling_params(model)
    hosting.mark(session_dir, "smoke_start", model=model["id"])
    res = {"model": model["id"], "started_at": now_iso(), "scored": False}
    r1 = client.chat([{"role": "user", "content": "Reply with exactly one word: pong"}], max_tokens=max_tokens,
                     sampling=sampling, extra_body=extra, case_header="__smoke_plain__")
    res["plain"] = {"ok": (r1.error is None and "pong" in r1.content.lower()), "call": r1.to_dict()}

    nonce = str(secrets.randbelow(900000) + 100000)
    msgs = [{"role": "user", "content": "What is today's magic number? Use the tool, then state the number."}]
    r2 = client.chat(msgs, tools=MAGIC_TOOL, max_tokens=max_tokens, sampling=sampling, extra_body=extra,
                     case_header="__smoke_tool__")
    tool_ok = r2.error is None and bool(r2.tool_calls) and r2.tool_calls[0]["function"]["name"] == "get_magic_number"
    step = {"tool_called": tool_ok, "call_1": r2.to_dict()}
    if tool_ok:
        tc = r2.tool_calls[0]
        msgs.append({"role": "assistant", "content": r2.content or None, "tool_calls": [tc]})
        msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": nonce})
        r3 = client.chat(msgs, tools=MAGIC_TOOL, max_tokens=max_tokens, sampling=sampling, extra_body=extra,
                         case_header="__smoke_tool__")
        step["call_2"] = r3.to_dict()
        step["nonce_returned_to_model"] = nonce
        step["ok"] = r3.error is None and nonce in (r3.content or "")
    else:
        step["ok"] = False
    res["tool_round_trip"] = step
    res["ok"] = res["plain"]["ok"] and step["ok"]
    res["finished_at"] = now_iso()
    hosting.mark(session_dir, "smoke_end", model=model["id"], ok=res["ok"])
    out = Path(session_dir) / "smoke" / model["id"] / f"smoke-{res['started_at'].replace(':', '')}.json"
    atomic_write_json(out, res)
    res["saved_to"] = str(out)
    return res
