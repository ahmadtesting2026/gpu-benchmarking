"""Deterministic mock of an OpenAI-compatible (vLLM-like) endpoint.

MOCK ONLY: output from this server is never benchmark performance.

Behaviour is driven by a script file: {case_id: [step, ...]}. The step used is the
number of assistant messages already in the request (so a multi-turn agent loop walks
through the script). The case id comes from the X-Cbench-Case header. Step forms:

  {"content": "text"}                          final text answer
  {"tool_calls": [{"name": n, "arguments": {..}}]}
  {"echo_last_tool": "The answer is {tool}"}   echo the most recent tool result
  {"http_error": 500}                          simulate a server error
  {"sleep": 2.5, ...}                          delay before answering (any form)

Every request body can be logged to a JSONL file to prove hidden data never reaches
the model. /metrics optionally emulates a subset of vLLM Prometheus metrics.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEFAULT_SCRIPTS = {
    "__smoke_plain__": [{"content": "pong"}],
    "__smoke_tool__": [
        {"tool_calls": [{"name": "get_magic_number", "arguments": {"seed": "smoke"}}]},
        {"echo_last_tool": "The magic number is {tool}."},
    ],
    "__default__": [{"content": "MOCK: no script for this case."}],
}


class MockState:
    def __init__(self, scripts: dict, log_path: str | None, emulate_metrics: bool, report_usage: bool):
        self.scripts = {**DEFAULT_SCRIPTS, **scripts}
        self.log_path = log_path
        self.emulate_metrics = emulate_metrics
        self.report_usage = report_usage
        self.lock = threading.Lock()
        self.requests = 0
        self.prompt_tokens_total = 0
        self.gen_tokens_total = 0


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def make_handler(state: MockState):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _json(self, code: int, obj: dict):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.rstrip("/") in ("/v1/models", "/models"):
                self._json(200, {"object": "list", "data": [{"id": "mock-model", "object": "model"}]})
            elif self.path == "/health":
                self._json(200, {"status": "ok"})
            elif self.path == "/metrics" and state.emulate_metrics:
                body = (
                    "# MOCK vLLM-style metrics\n"
                    f'vllm:kv_cache_usage_perc{{model_name="mock-model"}} 0.{state.requests % 9 + 1}\n'
                    f'vllm:prefix_cache_queries_total{{model_name="mock-model"}} {state.prompt_tokens_total}\n'
                    f'vllm:prefix_cache_hits_total{{model_name="mock-model"}} {state.prompt_tokens_total // 3}\n'
                    f'vllm:num_requests_waiting{{model_name="mock-model"}} 0\n'
                    f'vllm:num_requests_running{{model_name="mock-model"}} 0\n'
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
                self._json(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            case = self.headers.get("X-Cbench-Case") or "__default__"
            if state.log_path:
                with state.lock, open(state.log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"case": case, "body": body}) + "\n")
            messages = body.get("messages", [])
            step_idx = sum(1 for m in messages if m.get("role") == "assistant")
            script = state.scripts.get(case) or state.scripts["__default__"]
            step = script[min(step_idx, len(script) - 1)]
            if step.get("sleep"):
                time.sleep(float(step["sleep"]))
            if step.get("http_error"):
                self._json(int(step["http_error"]), {"error": {"message": "MOCK injected error"}})
                return

            content, tool_calls = "", []
            if "content" in step:
                content = step["content"]
            elif "echo_last_tool" in step:
                last_tool = next((m for m in reversed(messages) if m.get("role") == "tool"), None)
                content = step["echo_last_tool"].format(tool=(last_tool or {}).get("content", ""))
            elif "tool_calls" in step:
                for tc in step["tool_calls"]:
                    args = tc.get("arguments", {})
                    tool_calls.append(
                        {
                            "id": f"call_{uuid.uuid4().hex[:8]}",
                            "type": "function",
                            "function": {
                                "name": tc["name"],
                                "arguments": args if isinstance(args, str) else json.dumps(args),
                            },
                        }
                    )
            prompt_toks = _approx_tokens(json.dumps(messages))
            gen_text = content + "".join(t["function"]["arguments"] for t in tool_calls)
            gen_toks = _approx_tokens(gen_text) if gen_text else 1
            with state.lock:
                state.requests += 1
                state.prompt_tokens_total += prompt_toks
                state.gen_tokens_total += gen_toks
            finish = "tool_calls" if tool_calls else "stop"
            usage = (
                {"prompt_tokens": prompt_toks, "completion_tokens": gen_toks, "total_tokens": prompt_toks + gen_toks}
                if state.report_usage
                else None
            )
            rid = f"chatcmpl-mock-{uuid.uuid4().hex[:8]}"
            if not body.get("stream"):
                msg = {"role": "assistant", "content": content or None}
                if tool_calls:
                    msg["tool_calls"] = tool_calls
                out = {"id": rid, "object": "chat.completion", "model": "mock-model",
                       "choices": [{"index": 0, "message": msg, "finish_reason": finish}]}
                if usage:
                    out["usage"] = usage
                self._json(200, out)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            def send(obj):
                self.wfile.write(f"data: {json.dumps(obj)}\n\n".encode())
                self.wfile.flush()

            base = {"id": rid, "object": "chat.completion.chunk", "model": "mock-model"}
            send({**base, "choices": [{"index": 0, "delta": {"role": "assistant"}}]})
            for i in range(0, len(content), 16):
                send({**base, "choices": [{"index": 0, "delta": {"content": content[i:i + 16]}}]})
            for i, tc in enumerate(tool_calls):
                send({**base, "choices": [{"index": 0, "delta": {"tool_calls": [
                    {"index": i, "id": tc["id"], "type": "function",
                     "function": {"name": tc["function"]["name"], "arguments": ""}}]}}]})
                args = tc["function"]["arguments"]
                for j in range(0, len(args), 20):
                    send({**base, "choices": [{"index": 0, "delta": {"tool_calls": [
                        {"index": i, "function": {"arguments": args[j:j + 20]}}]}}]})
            send({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
            if usage and (body.get("stream_options") or {}).get("include_usage"):
                send({**base, "choices": [], "usage": usage})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.close_connection = True

    return Handler


def serve(host: str, port: int, scripts: dict, log_path: str | None = None,
          emulate_metrics: bool = True, report_usage: bool = True) -> ThreadingHTTPServer:
    state = MockState(scripts, log_path, emulate_metrics, report_usage)
    httpd = ThreadingHTTPServer((host, port), make_handler(state))
    httpd.daemon_threads = True
    return httpd


def start_in_thread(scripts: dict | None = None, log_path: str | None = None,
                    emulate_metrics: bool = True, report_usage: bool = True) -> tuple[ThreadingHTTPServer, str]:
    httpd = serve("127.0.0.1", 0, scripts or {}, log_path, emulate_metrics, report_usage)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/v1"


def load_scripts(paths: list[str]) -> dict:
    scripts: dict = {}
    for p in paths:
        scripts.update(json.loads(Path(p).read_text()))
    return scripts


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="MOCK OpenAI-compatible endpoint (not a model)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8011)
    ap.add_argument("--scripts", nargs="*", default=[])
    ap.add_argument("--log-requests")
    ap.add_argument("--no-metrics", action="store_true")
    ap.add_argument("--no-usage", action="store_true")
    a = ap.parse_args(argv)
    httpd = serve(a.host, a.port, load_scripts(a.scripts), a.log_requests, not a.no_metrics, not a.no_usage)
    print(f"MOCK endpoint on http://{a.host}:{a.port}/v1 (not a real model)", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
