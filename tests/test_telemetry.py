"""Missing telemetry is labelled 'unavailable' (never zero)."""
from __future__ import annotations

from cbench import UNAVAILABLE
from cbench.client import ChatClient
from cbench.mock_server import start_in_thread
from cbench.runner import usage_summary
from cbench.telemetry import gpu, vllm_metrics


def test_gpu_summary_unavailable_without_samples(tmp_path):
    s = gpu.summarize(tmp_path / "missing.csv")
    assert s["status"] == UNAVAILABLE and s.get("reason")


def test_gpu_sampler_records_reason_without_nvidia_smi(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu, "nvidia_smi_available", lambda: False)
    smp = gpu.GpuSampler(tmp_path / "g.csv", 0.1)
    smp.start()
    smp.stop()
    assert smp.status["gpu_telemetry"] == UNAVAILABLE


def test_vllm_metrics_missing_endpoint():
    assert vllm_metrics.scrape("http://127.0.0.1:9/v1") is None
    d = vllm_metrics.delta(None, None)
    assert d["status"] == UNAVAILABLE and d["reason"]


def test_usage_unavailable_when_server_omits_it():
    httpd, url = start_in_thread({"c": [{"content": "hi"}]}, report_usage=False)
    try:
        rec = ChatClient(url, "m").chat([{"role": "user", "content": "x"}], max_tokens=10, case_header="c")
        s = usage_summary([rec.to_dict()])
        assert s["completion_tokens"] == UNAVAILABLE and s["prompt_tokens"] == UNAVAILABLE
    finally:
        httpd.shutdown()


def test_mock_report_marks_missing_values(mock_run):
    import json

    r = json.loads((mock_run["report_dir"] / "report.json").read_text())
    assert r["mock"] is True and r["banner"]
    assert r["gpu"]["status"] == UNAVAILABLE
    assert "MOCK DATA" in (mock_run["report_dir"] / "report.md").read_text().splitlines()[0]
