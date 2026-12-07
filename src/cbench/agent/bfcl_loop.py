"""BFCL multi-turn inference loop (function-calling mode).

Mirrors bfcl_eval's BaseHandler.inference_multi_turn_FC for the OpenAI-compatible
completions style (bfcl-eval==2026.3.23): no system prompt, tools compiled with
convert_to_tool(..., ModelStyle.OPENAI_COMPLETIONS), holdout functions added at their
turn with DEFAULT_USER_PROMPT_FOR_ADDITIONAL_FUNCTION_FC, at most MAXIMUM_STEP_LIMIT
steps per turn, function calls executed with the official executor. Grading is done
afterwards by graders.bfcl with the official multi_turn_checker.
"""
from __future__ import annotations

import copy
import re
import time
from dataclasses import asdict

from ..client import ChatClient
from .loop import AttemptOutput, InfraError, Limits, _record_call, approx_tokens


def _bfcl():
    from bfcl_eval.constants.default_prompts import (
        DEFAULT_USER_PROMPT_FOR_ADDITIONAL_FUNCTION_FC,
        MAXIMUM_STEP_LIMIT,
    )
    from bfcl_eval.constants.enums import ModelStyle
    from bfcl_eval.constants.type_mappings import GORILLA_TO_OPENAPI
    from bfcl_eval.eval_checker.multi_turn_eval.multi_turn_utils import execute_multi_turn_func_call
    from bfcl_eval.model_handler.utils import convert_to_function_call, convert_to_tool
    from bfcl_eval.utils import _func_doc_language_specific_pre_processing

    return dict(
        ADD_FN_PROMPT=DEFAULT_USER_PROMPT_FOR_ADDITIONAL_FUNCTION_FC,
        MAX_STEPS=MAXIMUM_STEP_LIMIT,
        ModelStyle=ModelStyle,
        G2O=GORILLA_TO_OPENAPI,
        execute=execute_multi_turn_func_call,
        to_call=convert_to_function_call,
        to_tool=convert_to_tool,
        preprocess=_func_doc_language_specific_pre_processing,
    )


def compile_tools(functions: list[dict], test_category: str) -> list[dict]:
    b = _bfcl()
    funcs = b["preprocess"](copy.deepcopy(functions), test_category)
    return b["to_tool"](funcs, b["G2O"], b["ModelStyle"].OPENAI_COMPLETIONS)


def run_bfcl(
    client: ChatClient,
    entry: dict,
    limits: Limits,
    sampling: dict | None,
    extra_body: dict | None,
    case_id: str,
    executor_namespace: str,
) -> AttemptOutput:
    """entry: the BFCL test entry with `function` populated and `missed_function` holding docs."""
    b = _bfcl()
    entry = copy.deepcopy(entry)
    test_id = entry["id"]
    category = test_id.rsplit("_", 1)[0]
    long_context = "long_context" in category or "composite" in category
    holdout = entry.get("missed_function", {}) or {}
    functions = list(entry["function"])
    tools = compile_tools(functions, category)
    ns = re.sub(r"[^A-Za-z0-9_]", "_", executor_namespace)
    msgs: list[dict] = []
    out = AttemptOutput()
    per_turn_responses: list[list] = []
    force_quit = False
    t0 = time.monotonic()
    step_total = 0

    for turn_idx, turn_msgs in enumerate(entry["question"]):
        if str(turn_idx) in holdout:
            functions.extend(holdout[str(turn_idx)])
            tools = compile_tools(functions, category)
            assert len(turn_msgs) == 0, "Holdout turn should not have user message."
            turn_msgs = [{"role": "user", "content": b["ADD_FN_PROMPT"]}]
        msgs.extend(turn_msgs)
        turn_responses: list = []
        count = 0
        while True:
            if time.monotonic() - t0 > limits.time_limit_s:
                out.termination = "time_limit"
                force_quit = True
                break
            prompt_tokens = approx_tokens(msgs, tools)
            room = limits.context_tokens - prompt_tokens
            if room < limits.min_output_tokens:
                out.termination = "context_limit"
                out.extra["context_at_stop"] = prompt_tokens
                force_quit = True
                break
            rec = client.chat(msgs, tools=tools, max_tokens=min(limits.max_output_tokens, room),
                              sampling=sampling, extra_body=extra_body, case_header=case_id)
            _record_call(out, rec, step_total)
            step_total += 1
            if rec.error:
                if rec.http_status and 400 <= rec.http_status < 500:
                    out.termination = "context_limit" if "context" in rec.error.lower() else "request_rejected"
                    out.extra["error"] = rec.error
                    force_quit = True
                    break
                out.transcript = msgs
                raise InfraError(rec.error, out)
            assistant = {"role": "assistant", "content": rec.content or None}
            if rec.tool_calls:
                assistant["tool_calls"] = rec.tool_calls
            msgs.append(assistant)
            if rec.tool_calls:
                model_responses = [{tc["function"]["name"]: tc["function"]["arguments"]} for tc in rec.tool_calls]
            else:
                model_responses = rec.content or ""
            turn_responses.append(model_responses)
            try:
                if isinstance(model_responses, str):
                    raise ValueError("no function call")
                decoded = b["to_call"](model_responses)
            except Exception as ex:  # mirrors official: decode failure ends the turn
                if rec.tool_calls:
                    out.malformed_responses += 1
                    out.invalid_tool_calls += len(rec.tool_calls)
                    out.extra.setdefault("decode_errors", []).append(str(ex)[:200])
                break
            if not decoded:
                break
            ts = time.monotonic()
            results, _ = b["execute"](decoded, entry["initial_config"], entry["involved_classes"], ns, test_id,
                                      long_context=long_context, is_evaL_run=False)
            dur = time.monotonic() - ts
            out.tool_time_s += dur
            for tc, call_str, res in zip(rec.tool_calls, decoded, results):
                err = str(res).startswith("Error during execution")
                if err:
                    out.invalid_tool_calls += 1
                out.tool_events.append({"name": tc["function"]["name"], "arguments": call_str, "ok": not err,
                                        "duration_s": round(dur / max(1, len(results)), 4),
                                        "output_chars": len(str(res)), "error": str(res)[:200] if err else None,
                                        "kind": "tool", "step": step_total - 1, "turn": turn_idx})
                msgs.append({"role": "tool", "tool_call_id": tc.get("id"), "content": str(res)})
            count += 1
            if count > b["MAX_STEPS"]:
                force_quit = True
                out.termination = "max_turns"
                break
        per_turn_responses.append(turn_responses)
        if force_quit:
            break

    out.turns = step_total
    out.extra["bfcl_model_result"] = per_turn_responses
    out.extra["bfcl_force_quit"] = force_quit
    if not force_quit:
        out.termination = "final_answer"
    out.transcript = msgs
    return out
