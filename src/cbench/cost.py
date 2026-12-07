"""Explicit cost accounting (see docs/cost_model.md).

  GPU-hours            = GPU count x allocated elapsed hours (vm_allocated -> vm_released)
  GPU charge           = GPU-hours x hourly rate        (or actual billed amount if imported)
  Storage charge       = GiB x $/GiB-month / hours_per_month x disk lifetime hours
  Total allocated cost = GPU + storage + separate test host + billed transfer + API/judge
  Gross vs net         = resource value before credits vs cash after credits
  Cost per success     = assigned cost / first-valid-attempt passes; undefined if 0 passes

Self-hosted endpoint calls and GPU-resident KV cache consume GPU time already billed, so
they add nothing. Weights add disk usage only. Overlapping model calls and tool activity are
never summed: elapsed allocated time is measured independently from the hosting timeline.
"""
from __future__ import annotations

from pathlib import Path

from .telemetry import hosting
from .util import load_yaml, now_iso


def placeholders(pricing: dict) -> list[str]:
    out = []
    for key in ("gpu", "boot_disk", "transfer"):
        if (pricing.get(key) or {}).get("status") == "placeholder":
            out.append(key)
    if not pricing.get("quote_checked_at"):
        out.append("quote_checked_at")
    return out


def _disk_hours(events: list[dict], now: str) -> tuple[float, str]:
    created = hosting.first(events, "disk_created") or hosting.first(events, "vm_allocated")
    deleted = hosting.last(events, "disk_deleted")
    basis = "disk_created/disk_deleted events" if hosting.first(events, "disk_created") else "assumed = VM allocation start"
    if not created:
        return 0.0, "no timeline"
    if not deleted:
        basis += " (disk not yet deleted: counted to now)"
    return hosting.hours_between(created, deleted or now) or 0.0, basis


def session_costs(pricing: dict, events: list[dict], billing: dict | None = None, now: str | None = None) -> dict:
    now = now or now_iso()
    alloc_h, running = hosting.allocated_hours(events, now)
    gpu = pricing["gpu"]
    count = int(gpu.get("count", 1))
    gpu_hours = (alloc_h or 0.0) * count
    gpu_cost_est = gpu_hours * float(gpu["hourly_usd"])
    disk = pricing.get("boot_disk") or {}
    disk_h, disk_basis = _disk_hours(events, now)
    hpm = float(pricing.get("hours_per_month", 730))
    storage_est = float(disk.get("size_gib", 0)) * float(disk.get("usd_per_gib_month", 0)) / hpm * disk_h
    for d in pricing.get("extra_disks") or []:
        storage_est += float(d["size_gib"]) * float(d["usd_per_gib_month"]) / hpm * disk_h
    th = pricing.get("separate_test_host") or {}
    test_host = float(th.get("hourly_usd", 0)) * float(th.get("hours", 0)) if th.get("used") else 0.0
    transfer = float((pricing.get("transfer") or {}).get("egress_gib", 0)) * float((pricing.get("transfer") or {}).get("egress_usd_per_gib", 0))
    api = float(pricing.get("external_api_usd", 0))
    lines = {"gpu": gpu_cost_est, "storage": storage_est, "test_host": test_host, "transfer": transfer, "api_judge": api}
    basis = "estimated from timeline x configured rates"
    if billing:
        for k in lines:
            if billing.get(f"{k}_usd") is not None:
                lines[k] = float(billing[f"{k}_usd"])
        basis = "actual billed amounts where provided, estimates otherwise"
    gross = sum(lines.values())
    credits_avail = float((pricing.get("credits") or {}).get("promo_balance_usd", 0))
    credits_applied = float(billing["credits_applied_usd"]) if billing and billing.get("credits_applied_usd") is not None \
        else min(gross, credits_avail)
    net = float(billing["net_paid_usd"]) if billing and billing.get("net_paid_usd") is not None else max(0.0, gross - credits_applied)
    return {
        "allocated_hours": alloc_h, "vm_still_running": running, "gpu_count": count, "gpu_hours": gpu_hours,
        "gpu_hourly_usd": float(gpu["hourly_usd"]), "disk_hours": disk_h, "disk_basis": disk_basis,
        "lines_usd": {k: round(v, 4) for k, v in lines.items()}, "gross_usd": round(gross, 4),
        "credits_applied_usd": round(credits_applied, 4), "net_usd": round(net, 4), "basis": basis,
        "placeholder_rates": placeholders(pricing), "idle_hours": hosting.idle_hours(events),
        "computed_at": now,
    }


def spend_to_date(pricing: dict, events: list[dict]) -> dict:
    if not hosting.first(events, "vm_allocated"):
        return {"gross_usd": None, "reason": "vm_allocated not marked"}
    return session_costs(pricing, events)


def model_hours(events: list[dict], model_id: str, now: str | None = None) -> float:
    """Model-specific elapsed hours: model_launch -> model_stopped (or last scoring_end/now)."""
    start = hosting.first(events, "model_launch", model_id)
    if not start:
        return 0.0
    end = hosting.last(events, "model_stopped", model_id) or hosting.last(events, "scoring_end", model_id) or now or now_iso()
    return hosting.hours_between(start, end) or 0.0


def assign_to_model(session: dict, events: list[dict], model_id: str, models: list[str]) -> dict:
    """Allocation rule: model-specific hours are charged to that model; shared hours (VM boot,
    downloads, grader verification, idle, export) are split across models that ran in
    proportion to their model-specific hours (all to the single model if only one ran).
    Storage follows the same split."""
    mh = {m: model_hours(events, m) for m in models}
    total_mh = sum(mh.values())
    share = (mh[model_id] / total_mh) if total_mh else (1.0 if len(models) == 1 else 1.0 / len(models))
    alloc = session["allocated_hours"] or 0.0
    shared_h = max(0.0, alloc - total_mh)
    g = session["lines_usd"]
    gross = sum(g.values()) * share
    credits = session["credits_applied_usd"] * share
    return {"model": model_id, "share": round(share, 4), "model_specific_hours": round(mh[model_id], 4),
            "shared_hours_total": round(shared_h, 4), "assigned_hours": round(mh[model_id] + shared_h * share, 4),
            "assigned_gpu_hours": round((mh[model_id] + shared_h * share) * session["gpu_count"], 4),
            "gross_usd": round(gross, 4), "credits_applied_usd": round(credits, 4),
            "net_usd": round(max(0.0, gross - credits), 4),
            "rule": "model-specific hours to the model; shared hours split by model-hour share"}


def allocate_cases(results: dict[str, dict], model_cost: dict, gpu_hourly: float, gpu_count: int) -> dict:
    """Direct cost per case = case wall hours x GPU rate (one active case at a time).
    Overhead = assigned model cost - sum(direct) (startup, smoke tests, idle, storage),
    allocated to categories in proportion to their share of case wall time (documented rule)."""
    direct = {}
    for pid, r in results.items():
        wall = sum((a.get("wall_s") or 0) for a in r.get("attempts", []))  # includes failed/infra attempts
        direct[pid] = wall / 3600 * gpu_hourly * gpu_count
    total_direct = sum(direct.values())
    overhead = max(0.0, model_cost["gross_usd"] - total_direct)
    by_cat: dict[str, dict] = {}
    for pid, r in results.items():
        c = by_cat.setdefault(r["category"], {"direct_usd": 0.0, "wall_s": 0.0, "cases": 0, "passes": 0})
        c["direct_usd"] += direct[pid]
        c["wall_s"] += sum((a.get("wall_s") or 0) for a in r.get("attempts", []))
        c["cases"] += 1
        c["passes"] += int(r["status"] == "pass")
    total_wall = sum(c["wall_s"] for c in by_cat.values())
    for c in by_cat.values():
        c["overhead_usd"] = overhead * (c["wall_s"] / total_wall) if total_wall else overhead / max(1, len(by_cat))
        c["total_usd"] = c["direct_usd"] + c["overhead_usd"]
        c["cost_per_success_usd"] = (c["total_usd"] / c["passes"]) if c["passes"] else None
    passes = sum(int(r["status"] == "pass") for r in results.values())
    return {"direct_by_case_usd": {k: round(v, 5) for k, v in direct.items()}, "total_direct_usd": round(total_direct, 4),
            "overhead_usd": round(overhead, 4), "by_category": by_cat, "passes": passes,
            "cost_per_success_usd": (model_cost["gross_usd"] / passes) if passes else None,
            "net_cost_per_success_usd": (model_cost["net_usd"] / passes) if passes else None,
            "overhead_rule": "overhead allocated to categories by share of case wall time"}


def load_billing(path: str | Path | None) -> dict | None:
    if not path or not Path(path).exists():
        return None
    return load_yaml(path)
