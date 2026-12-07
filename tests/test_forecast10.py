"""The 10-model forecast follows the user's spec: H100 80 GB and B300 288 GB only, Nebius cash, 368 public + 66 fresh cases."""
import pytest

from cbench.forecast import plan10
from cbench.util import REPO_ROOT, load_yaml

PRICING = REPO_ROOT / "configs" / "pricing.nebius.yaml"
CFG = load_yaml(plan10.CFG)
HAVE_REPORTS = (REPO_ROOT / "reports" / "pilot-qwen3.5-9b" / "report.json").exists()
needs_reports = pytest.mark.skipif(not HAVE_REPORTS, reason="needs the measured pilot reports (gitignored)")


def test_registry_matches_the_spec():
    ms = {m["name"]: m for m in CFG["models"]}
    assert len(ms) == 10 and not any("llama" in n.lower() for n in ms)
    assert "GPT-OSS-120B" in ms
    hw = {n: (m["hardware"]["gpu"], m["hardware"]["count"]) for n, m in ms.items()}
    assert hw["Z.ai GLM-5.3"] == ("B300", 4) and hw["Mistral Large 4"] == ("B300", 8)
    assert hw["Amazon Ergo"] == ("B300", 4) and hw["Moonshot Kimi K3.1 Pro"] == ("B300", 8)
    assert sum(g == "H100" and c == 1 for g, c in hw.values()) == 6
    assert {g for g, _ in hw.values()} == {"H100", "B300"}                    # no other GPU types
    assert ms["Amazon Ergo"]["precision"].startswith("MXFP4") and ms["GPT-OSS-120B"]["precision"].startswith("MXFP4")
    assert ms["Amazon Ergo"]["weights_gb"]["value"] == 626


def test_workload_counts_add_up():
    pub, fresh = CFG["workload"]["public"], CFG["workload"]["fresh"]
    assert {c: sum(v.values()) for c, v in pub.items()} == {"understanding": 110, "generation": 144, "maintenance": 88, "agentic": 24}
    assert sum(sum(v.values()) for v in pub.values()) == 366 and sum(fresh.values()) == 66
    assert CFG["chains"]["count"] == 2 and CFG["chains"]["steps_total"] == 23
    assert 366 + 2 + 66 == 434


def test_prices_are_the_stated_ones():
    rates = CFG["rates"]
    assert rates["h100_on_demand"] == 4.50 and rates["b300_on_demand"] == 9.50 and rates["b300_spot_floor"] == 0.99


def test_no_forbidden_gpu_types_in_config():
    text = plan10.CFG.read_text().lower()
    assert "a100" not in text and "h200" not in text and "ai farm" not in text


@needs_reports
def test_forecast_totals_and_ordering():
    m = plan10.build(REPO_ROOT / "reports", PRICING, REPO_ROOT / "results" / "session")
    assert m["scope"]["public_all"] == 3680 and m["scope"]["full_all"] == 4340
    rows = {r["name"]: r for r in m["models"]}
    assert len(rows) == 10
    for r in rows.values():
        for scope in ("gpu_hours_public", "gpu_hours_full"):
            assert r[scope]["low"] <= r[scope]["base"] <= r[scope]["high"]
        assert r["gpu_hours_full"]["base"] > r["gpu_hours_public"]["base"]          # the 66 fresh cases add time
    glm = rows["Z.ai GLM-5.3"]
    assert glm["gpu_hours_public"]["base"] == pytest.approx(glm["hours"]["public_total"]["base"] * 4)
    disk = glm["disk_gib"] * (load_yaml(PRICING)["boot_disk"]["usd_per_gib_month"] / 730) * glm["hours"]["public_total"]["base"]
    assert glm["cost_public"]["on_demand"]["base"] == pytest.approx(glm["gpu_hours_public"]["base"] * 9.50 + disk)
    assert glm["cost_public"]["spot_floor"]["base"] < glm["cost_public"]["on_demand"]["base"]
    q = rows["Qwen3.5-9B"]
    assert q["evidence"] == ["measured"] and rows["Mistral Devstral Small 2 24B"]["evidence"] == ["measured"]
    assert rows["IBM Granite 4.2 8B"]["chain_evidence"].startswith("measured")
    t = m["totals"]["public"]
    assert t["mixed"]["base"] == pytest.approx(sum(r["cost_public"]["spot"]["base"] if r["gpu"] == "H100" else r["cost_public"]["on_demand"]["base"] for r in m["models"]))
    assert t["b300_spot_floor"]["base"] < t["mixed"]["base"] < t["all_on_demand"]["base"]


@needs_reports
def test_setup_scales_with_checkpoint_size():
    m = plan10.build(REPO_ROOT / "reports", PRICING, REPO_ROOT / "results" / "session")
    rows = {r["name"]: r for r in m["models"]}
    assert rows["Moonshot Kimi K3.1 Pro"]["hours"]["setup"]["base"] > rows["Amazon Ergo"]["hours"]["setup"]["base"] > rows["Qwen3.5-9B"]["hours"]["setup"]["base"]


@needs_reports
def test_decode_model_reproduces_measured_h100_runs():
    """The decode model is fitted on Qwen3.5-9B and Devstral; Granite (not in the fit) must land inside the low-high band."""
    ms = {m["name"]: m for m in CFG["models"]}
    ref = CFG["decode"]["reference_tok_s"]
    qwen = {lv: 1000 / plan10._tok_time_ms(ms["Qwen3.5-9B"], CFG, lv) for lv in plan10.LV}
    assert qwen["base"] == pytest.approx(ref, rel=0.02)
    gr = {lv: 1000 / plan10._tok_time_ms(ms["IBM Granite 4.2 8B"], CFG, lv) for lv in plan10.LV}
    assert gr["high"] <= 125.44 <= gr["low"]
