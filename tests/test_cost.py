"""Finance edge cases: zero passes, incomplete runs, shared overhead, credits."""
from __future__ import annotations

import copy

import pytest

from cbench.cost import allocate_cases, assign_to_model, session_costs
from cbench.util import REPO_ROOT, load_yaml

P = load_yaml(REPO_ROOT / "configs" / "pricing.nebius.yaml")


def pricing(rate=2.0, credits=25.0, disk=0.0):
    p = copy.deepcopy(P)
    p["gpu"]["hourly_usd"], p["credits"]["promo_balance_usd"], p["boot_disk"]["usd_per_gib_month"] = rate, credits, disk
    p["boot_disk"]["size_gib"] = 200
    return p


def tl(*evs):
    return [{"event": e, "ts": ts, **({"model": m} if m else {})} for e, ts, m in evs]


T = tl(("vm_allocated", "2026-01-01T00:00:00+00:00", None),
       ("model_launch", "2026-01-01T00:30:00+00:00", "a"), ("model_stopped", "2026-01-01T02:30:00+00:00", "a"),
       ("model_launch", "2026-01-01T02:30:00+00:00", "b"), ("model_stopped", "2026-01-01T03:30:00+00:00", "b"),
       ("vm_released", "2026-01-01T04:00:00+00:00", None))


def res(*statuses, wall=360):
    return {f"G{i:02d}": {"pilot_id": f"G{i:02d}", "category": "generation", "status": s, "attempts": [{"wall_s": wall}]}
            for i, s in enumerate(statuses, 1)}


def test_gross_vs_net_with_credits():
    s = session_costs(pricing(credits=5.0), T)
    assert s["gpu_hours"] == pytest.approx(4.0)
    assert s["gross_usd"] == pytest.approx(8.0)
    assert s["credits_applied_usd"] == pytest.approx(5.0) and s["net_usd"] == pytest.approx(3.0)
    s = session_costs(pricing(credits=25.0), T)
    assert s["net_usd"] == 0.0 and s["credits_applied_usd"] == pytest.approx(8.0)


def test_disk_billed_until_deleted():
    p = pricing(disk=0.073)  # 200 GiB x 0.073 / 730 = $0.02/h
    s = session_costs(p, T + tl(("disk_deleted", "2026-01-01T10:00:00+00:00", None)))
    assert s["lines_usd"]["storage"] == pytest.approx(0.2, abs=1e-3)


def test_shared_overhead_split_by_model_hours():
    s = session_costs(pricing(), T)
    a = assign_to_model(s, T, "a", ["a", "b"])
    b = assign_to_model(s, T, "b", ["a", "b"])
    assert a["share"] == pytest.approx(2 / 3, abs=1e-3) and b["share"] == pytest.approx(1 / 3, abs=1e-3)
    assert a["gross_usd"] + b["gross_usd"] == pytest.approx(s["gross_usd"], abs=1e-3)
    assert a["assigned_hours"] + b["assigned_hours"] == pytest.approx(4.0, abs=1e-3)


def test_zero_passes_cost_per_success_undefined():
    s = session_costs(pricing(), T)
    m = assign_to_model(s, T, "a", ["a"])
    al = allocate_cases(res("fail_model", "fail_model"), m, 2.0, 1)
    assert al["passes"] == 0 and al["cost_per_success_usd"] is None
    assert al["by_category"]["generation"]["cost_per_success_usd"] is None


def test_infra_failure_cost_kept_and_overhead_allocated():
    s = session_costs(pricing(), T)
    m = assign_to_model(s, T, "a", ["a"])
    r = res("pass", "infra_failure")
    r["G02"]["attempts"] = [{"wall_s": 360}, {"wall_s": 360}, {"wall_s": 360}]
    al = allocate_cases(r, m, 2.0, 1)
    assert al["direct_by_case_usd"]["G02"] == pytest.approx(3 * 0.2)
    assert al["total_direct_usd"] + al["overhead_usd"] == pytest.approx(m["gross_usd"], abs=1e-3)
    assert al["cost_per_success_usd"] == pytest.approx(m["gross_usd"])


def test_incomplete_run_reported(tmp_path):
    """A budget cutoff leaves cases unrun: the report marks the run incomplete and counts them."""
    from cbench.cli import run_mock_pilot
    from cbench.report import model_report

    out = tmp_path / "inc"
    run_mock_pilot(out, "inc", stop_after=5, sandbox="local", case_timeout_s=3)
    from cbench.store import RunStore

    RunStore(out / "inc").event("budget_cutoff", spent_usd=19.6, limit_usd=20)
    r = model_report.build(out / "inc", REPO_ROOT / "configs" / "pricing.nebius.yaml", tmp_path / "rep", session_dir=out / "session")
    assert r["complete"] is False
    assert r["quality"]["overall"]["budget_cutoff"] == 35
    assert "INCOMPLETE" in (tmp_path / "rep" / "report.md").read_text().upper()


def test_projection_and_forecast_shapes(mock_run):
    import json

    from cbench.forecast.estimator import forecast_models10

    r = json.loads((mock_run["report_dir"] / "report.json").read_text())
    p = r["projection_432"]
    assert set(p["by_category"]) == {"understanding", "generation", "maintenance", "agentic"}
    assert p["total_hours"]["low"] <= p["total_hours"]["base"] <= p["total_hours"]["high"]
    f = forecast_models10(None, P)
    assert len(f["models"]) == 10 and f["workload_source"].startswith("prior")
    aif = [m for m in f["models"] if m["site"] == "AI Farm"]
    assert all(m["cost_usd"]["base"] is None and "R_AIF" in m["cost_formula"]["base"] for m in aif)


def test_stop_and_restart_not_billed_while_stopped():
    """VM allocated 2 h, stopped for 10 h, allocated again for 1 h: 3 billed hours, not 13."""
    ev = tl(("vm_allocated", "2026-01-01T00:00:00+00:00", None), ("vm_released", "2026-01-01T02:00:00+00:00", None),
            ("vm_allocated", "2026-01-01T12:00:00+00:00", None), ("vm_released", "2026-01-01T13:00:00+00:00", None))
    s = session_costs(pricing(), ev)
    assert s["allocated_hours"] == pytest.approx(3.0)
    assert not s["vm_still_running"]
    running = tl(("vm_allocated", "2026-01-01T00:00:00+00:00", None), ("vm_released", "2026-01-01T02:00:00+00:00", None),
                 ("vm_allocated", "2026-01-01T12:00:00+00:00", None))
    s = session_costs(pricing(), running, now="2026-01-01T13:30:00+00:00")
    assert s["allocated_hours"] == pytest.approx(3.5) and s["vm_still_running"]


def test_limits_floor_raises_but_never_lowers():
    from cbench.runner import case_limits

    cfg = {"limits": {"context_tokens": 16384, "max_output_tokens": 8192, "max_turns": 1, "time_limit_s": 600}, "limits_by_mode": {},
           "limits_floor": {"context_tokens": 32768, "max_output_tokens": 16384}}
    low = case_limits(cfg, {"mode": "single", "limits": {"context_tokens": 16384}})
    high = case_limits(cfg, {"mode": "single", "limits": {"context_tokens": 40960}})
    assert low.context_tokens == 32768 and low.max_output_tokens == 16384
    assert high.context_tokens == 40960          # M09/M10-style case keeps its higher limit
    assert case_limits({**cfg, "limits_floor": {}}, {"mode": "single"}).context_tokens == 16384


def test_system_sampler_unavailable_or_sampling(tmp_path):
    import time
    from pathlib import Path

    from cbench.telemetry.system import SystemSampler

    s = SystemSampler(tmp_path / "s.csv", 0.1)
    s.start()
    time.sleep(0.5)
    s.stop()
    if Path("/proc/stat").exists():
        assert s.status["system_telemetry"] == "sampling" and (tmp_path / "s.csv").read_text().count("\n") >= 2
    else:
        assert s.status["system_telemetry"] == "unavailable" and s.status["reason"]
