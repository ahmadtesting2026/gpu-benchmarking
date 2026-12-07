from __future__ import annotations

from cbench.agent.loop import Limits, run_agent
from cbench.agent.tools import Workspace
from cbench.client import ChatClient
from cbench.mock_server import start_in_thread
from cbench.smoke import run_smoke

MODEL = {"id": "mock-model", "served_model_name": "mock-model", "sampling": {"temperature": 0}}


def test_smoke_tool_round_trip(tmp_path):
    httpd, url = start_in_thread({})
    try:
        res = run_smoke(ChatClient(url, "mock-model"), MODEL, tmp_path)
        assert res["plain"]["ok"] and res["tool_round_trip"]["ok"] and res["ok"]
        assert res["tool_round_trip"]["nonce_returned_to_model"] in res["tool_round_trip"]["call_2"]["content"]
        assert (tmp_path / "hosting.jsonl").exists()
    finally:
        httpd.shutdown()


def test_smoke_fails_when_model_ignores_tool(tmp_path):
    httpd, url = start_in_thread({"__smoke_tool__": [{"content": "I guess 42."}]})
    try:
        res = run_smoke(ChatClient(url, "mock-model"), MODEL, tmp_path)
        assert not res["tool_round_trip"]["ok"] and not res["ok"]
    finally:
        httpd.shutdown()


def _ws(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "a.txt").write_text("hello\n")
    return Workspace(root=tmp_path, writable=True)


def test_loop_detection_and_wrap_up(tmp_path):
    httpd, url = start_in_thread({
        "loop": [{"tool_calls": [{"name": "read_file", "arguments": {"path": "a.txt"}}]}],
        "wrap": [{"tool_calls": [{"name": "list_dir", "arguments": {"path": "."}}]},
                 {"tool_calls": [{"name": "read_file", "arguments": {"path": "a.txt"}}]},
                 {"content": "final"}],
    })
    try:
        c = ChatClient(url, "mock-model")
        msgs = [{"role": "user", "content": "go"}]
        o = run_agent(c, msgs, ["list_dir", "read_file"], _ws(tmp_path), Limits(max_turns=10, time_limit_s=30), case_id="loop")
        assert o.termination == "loop_detected"
        o = run_agent(c, msgs, ["list_dir", "read_file"], _ws(tmp_path), Limits(max_turns=3, time_limit_s=30), case_id="wrap")
        assert o.termination == "wrap_up_turns" and o.final_text == "final"
        # The wrap-up call carries no tools.
        assert o.calls[-1]["step"] == 2
    finally:
        httpd.shutdown()


def test_context_limit_is_reported_not_truncated(tmp_path):
    httpd, url = start_in_thread({"big": [{"content": "x"}]})
    try:
        o = run_agent(ChatClient(url, "mock-model"), [{"role": "user", "content": "y " * 20000}], [], None,
                      Limits(context_tokens=1000, max_turns=1), case_id="big")
        assert o.termination == "context_limit" and not o.calls
    finally:
        httpd.shutdown()


def test_workspace_confinement(tmp_path):
    from cbench.agent.tools import dispatch

    ws = _ws(tmp_path / "w")
    out, ev = dispatch(ws, "read_file", {"path": "../../etc/passwd"}, ["read_file"])
    assert not ev.ok
    out, ev = dispatch(ws, "write_file", {"path": "b.txt", "content": "z"}, ["read_file"])
    assert not ev.ok  # tool not allowed for this case
