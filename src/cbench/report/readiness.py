"""Readiness report: per pilot ID, four separate evidence columns that are never merged:

  mock-tested                the runner/grader code path ran end to end on the MOCK endpoint
  dataset resolved           the case was resolved from the pinned dataset revision and its
                             model-visible input matches the frozen manifest hash
  reference grader verified  gold answer passes and a bad answer fails (verify-graders)
  real GPU run               a non-mock result exists for this case from a real model endpoint

Also lists blockers/decisions by pilot ID, the disk estimate and the exact Qwen launch commands.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .. import CATEGORIES
from ..util import REPO_ROOT, atomic_write_json, atomic_write_text, load_json, load_yaml, now_iso, sha256_obj

MOCK_GRADERS = {"rubric_v1", "mlcq_v1", "bfcl_v1"}   # real grader code exercised on synthetic inputs in the mock run
GRADER_LOCAL_OK = {"rubric_v1", "mlcq_v1", "bfcl_v1", "prbench_v1", "bigcodebench_v1", "safim_v1", "gitchameleon_v1"}


def _du_gb(p: Path) -> float | None:
    if not p.exists():
        return None
    try:
        out = subprocess.run(["du", "-sk", str(p)], capture_output=True, text=True, timeout=120).stdout.split()[0]
        return int(out) / 1024 / 1024
    except Exception:
        return None


def _mock_status(results_dir: Path) -> dict:
    """Find the latest complete mock run and the graders/statuses it covered."""
    best = None
    for rd in sorted(list(Path(results_dir).glob("*/run_summary.json")) + list(Path(results_dir).glob("*/*/run_summary.json"))):
        s = load_json(rd)
        if s.get("mock"):
            best = rd.parent
    if not best:
        return {"run": None, "statuses": {}, "graders": set()}
    statuses, graders = {}, set()
    man = load_json(Path(load_json(best / "run_meta.json")["manifest_path"]))
    gmap = {c["pilot_id"]: c["grader"] for c in man["cases"]}
    for p in (best / "cases").glob("*.json"):
        r = load_json(p)
        statuses[r["pilot_id"]] = r["status"]
        graders.add(gmap.get(r["pilot_id"]))
    return {"run": best.name, "statuses": statuses, "graders": graders}


def _real_runs(results_dir: Path) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for mp in sorted(list(Path(results_dir).glob("*/run_meta.json")) + list(Path(results_dir).glob("*/*/run_meta.json"))):
        meta = load_json(mp)
        if meta.get("mock"):
            continue
        for p in (mp.parent / "cases").glob("*.json"):
            r = load_json(p)
            out.setdefault(r["pilot_id"], []).append({"model": meta["model"]["id"], "run": meta["run_id"], "status": r["status"]})
    return out


def disk_estimate(models: list[dict]) -> dict:
    items = []
    for m in models:
        b = (m.get("weights") or {}).get("download_bytes")
        items.append({"item": f"weights {m['display_name']}", "gb": round(b / 1e9, 1) if b else None, "basis": "HF file sizes at pinned revision"})
    items += [
        {"item": "vLLM image (v0.34.0, amd64)", "gb": 20.0, "basis": "assumption: CUDA vLLM images are 8-10 GB compressed, ~20 GB on disk (registry manifest not readable from the Mac)"},
        {"item": "grader images: gcc, maven, BigCodeBench, 2x GitChameleon, python", "gb": 8.0, "basis": "measured on the Mac (arm64 sizes: 1.9+0.8+0.8+2.0+2.0+0.4 GB); x86 similar"},
        {"item": "SWE-PolyBench (2) + SWT-bench (2): base/env/instance images and build cache", "gb": 25.0, "basis": "assumption: local builds, 4-8 GB each plus shared layers; the most uncertain line"},
        {"item": "main Python env incl. torch + CUDA libs (bfcl-eval -> sentence-transformers -> torch)", "gb": 8.0, "basis": "assumption: Mac env is 1.2 GB but Linux locks add torch 2.15 + ~15 nvidia-* packages"},
        {"item": "harness venvs (SWE-PolyBench, swt-bench) + checkouts + pip/uv cache", "gb": 8.0, "basis": "assumption"},
        {"item": "datasets + repos (re-downloaded on VM)", "gb": round(sum(x or 0 for x in (_du_gb(REPO_ROOT / 'data' / d) for d in ('hf_cache', 'raw', 'repos'))), 1),
         "basis": "measured on the Mac (du data/hf_cache, raw, repos)"},
        {"item": "Maven repo, results, workspaces, telemetry", "gb": 5.0, "basis": "assumption"},
        {"item": "OS image + Docker/NVIDIA stack", "gb": 25.0, "basis": "assumption for the Ubuntu 24.04 NVIDIA GPU image"},
        {"item": "Docker layer extraction / pull temporary space", "gb": 10.0, "basis": "assumption"},
    ]
    total = sum(x["gb"] or 0 for x in items)
    return {"items": items, "total_gb": round(total, 1), "recommended_gib": int(total * 1.4 // 50 + 1) * 50,
            "note": "Recommended size keeps ≥40% headroom (Docker layer extraction needs temporary space)."}


def launch_commands(model_cfg_name: str = "qwen3.5-9b") -> list[str]:
    return [
        "[Mac] ssh -L 8000:127.0.0.1:8000 ubuntu@<VM_IP>          # tunnel for monitoring only",
        "[VM]  cd ~/gpu-benchmarking && tmux new -s pilot",
        f"[VM]  ops/scripts/serve_model.sh configs/models/{model_cfg_name}.yaml --check     # prints the docker command, verifies digest",
        f"[VM]  ops/scripts/serve_model.sh configs/models/{model_cfg_name}.yaml             # starts vLLM on 127.0.0.1:8000",
        f"[VM]  .venv/bin/cbench smoke --model {model_cfg_name}",
        f"[VM]  ops/scripts/run_pilot.sh {model_cfg_name}                                 # scored run, resumable",
    ]


def build(cfg: dict, out_dir: Path, results_dir: Path | None = None) -> dict:
    man_path = REPO_ROOT / cfg["manifest"]
    man = load_json(man_path)
    ver_p = REPO_ROOT / "reports" / "grader_verification.json"
    ver = load_json(ver_p)["cases"] if ver_p.exists() else {}
    mock = _mock_status(Path(results_dir or REPO_ROOT / cfg["output_dir"]))
    real = _real_runs(Path(results_dir or REPO_ROOT / cfg["output_dir"]))
    rows, blockers = [], []
    for c in man["cases"]:
        pid, g = c["pilot_id"], c["grader"]
        vis = Path(cfg["cases_dir"]) / pid / "visible.json"
        if not vis.is_absolute():
            vis = REPO_ROOT / vis
        if c.get("support_status") == "blocked":
            resolved = "no — blocked"
        elif not vis.exists():
            resolved = "no — case files missing (run cbench resolve)"
        elif sha256_obj(load_json(vis)) != c["input_hash"]:
            resolved = "no — input hash mismatch"
        else:
            resolved = "yes"
        if g in MOCK_GRADERS and mock["run"]:
            mocked = f"yes (grader {g} on synthetic input)"
        elif mock["run"]:
            mocked = "pipeline only (runner/agent/store on synthetic case; this grader not in the mock set)"
        else:
            mocked = "no mock run found"
        v = ver.get(pid, {})
        vs = v.get("status", "not run")
        vtxt = {"verified": "yes", "negative_only": "partial — negative check only (no reference exists)",
                "auto_part_verified": "automatic part only — final grade is human", "needs_x86": "pending — run on x86 VM",
                "failed": "FAILED", "error": "error", "blocked": "n/a — blocked"}.get(vs, vs)
        if v.get("machine"):
            vtxt += f" [{v['machine']}]"
        rr = real.get(pid)
        rtxt = ", ".join(f"{x['model']}: {x['status']}" for x in rr) if rr else "no"
        rows.append({"pilot_id": pid, "category": c["category"], "dataset": c["source"].get("name"), "grader": g,
                     "mock_tested": mocked, "dataset_resolved": resolved, "reference_grader_verified": vtxt,
                     "verification_status": vs, "real_gpu_run": rtxt})
        for f in c.get("flags", []):
            if f["severity"] in ("blocker", "decision"):
                blockers.append({"pilot_id": pid, "severity": f["severity"], "code": f["code"], "message": f["message"],
                                 "proposed_action": f.get("proposed_action")})
        if vs in ("failed", "error"):
            blockers.append({"pilot_id": pid, "severity": "blocker", "code": f"grader_{vs}", "message": v.get("note") or str(v.get("gold"))})
    models = [load_yaml(REPO_ROOT / "configs" / "models" / f) for f in ("qwen3.5-9b.yaml", "devstral-small-2.yaml")]
    pricing = load_yaml(REPO_ROOT / "configs" / "pricing.nebius.yaml")
    from ..cost import placeholders

    out = {"generated_at": now_iso(), "manifest": {"path": str(man_path.relative_to(REPO_ROOT)), "freeze_status": man["freeze_status"],
                                                    "sha256": man["manifest_sha256"], "open_items": man.get("open_items", [])},
           "mock_run": mock["run"], "cases": rows, "blockers": blockers, "disk": disk_estimate(models),
           "pricing_placeholders": placeholders(pricing), "qwen_launch": launch_commands(),
           "docker_local": bool(shutil.which("docker")),
           "summary": {k: sum(1 for r in rows if r[k].startswith("yes")) for k in
                       ("mock_tested", "dataset_resolved", "reference_grader_verified", "real_gpu_run")}}
    out["summary"]["real_gpu_run"] = sum(1 for r in rows if r["real_gpu_run"] != "no")
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(out_dir / "readiness.json", out)
    atomic_write_text(out_dir / "READINESS.md", render(out))
    return out


def render(o: dict) -> str:
    s, m = o["summary"], o["manifest"]
    L = ["# Pilot readiness", "", f"Generated {o['generated_at']}. Manifest `{m['path']}` — **{m['freeze_status']}** "
         f"(`{m['sha256'][:12]}`), {len(m['open_items'])} open items.", "",
         "The four columns are separate kinds of evidence. A mock test is not a real run, and a resolved dataset is not a verified grader.", "",
         f"- Mock-tested with the real grader: {s['mock_tested']}/40 (other cases: pipeline only)",
         f"- Dataset resolved: {s['dataset_resolved']}/40", f"- Reference grader verified: {s['reference_grader_verified']}/40",
         f"- Real GPU run: **{s['real_gpu_run']}/40**", ""]
    if o["pricing_placeholders"]:
        L += [f"> Pricing still uses placeholders ({', '.join(o['pricing_placeholders'])}). Enter the live Nebius quote before any paid step.", ""]
    L += ["## Per case", "", "| ID | Category | Dataset | Grader | Mock-tested | Dataset resolved | Reference grader verified | Real GPU run |",
          "|---|---|---|---|---|---|---|---|"]
    for r in o["cases"]:
        L.append(f"| {r['pilot_id']} | {CATEGORIES[r['category']]} | {r['dataset']} | {r['grader']} | {r['mock_tested']} | "
                 f"{r['dataset_resolved']} | {r['reference_grader_verified']} | {r['real_gpu_run']} |")
    L += ["", "## Blockers and decisions (by pilot ID)", ""]
    L += [f"- **{b['pilot_id']}** [{b['severity']}] `{b['code']}`: {b['message']}" + (f" — proposed: {b['proposed_action']}" if b.get("proposed_action") else "")
          for b in o["blockers"]] or ["- none"]
    L += ["", "Open freeze items:", ""] + [f"- {x}" for x in m["open_items"]]
    d = o["disk"]
    L += ["", "## Disk estimate (VM boot disk)", "", "| Item | GB | Basis |", "|---|---|---|"]
    L += [f"| {x['item']} | {x['gb']} | {x['basis']} |" for x in d["items"]]
    L += ["", f"Total ≈ **{d['total_gb']} GB**; recommended disk **{d['recommended_gib']} GiB**. {d['note']}", "",
          "## Qwen launch (after the runbook's pre-flight steps; GPU stays stopped until you start it)", "", "```"]
    L += o["qwen_launch"] + ["```", "", "Full sequence: `ops/RUNBOOK.md`.", ""]
    return "\n".join(L)
