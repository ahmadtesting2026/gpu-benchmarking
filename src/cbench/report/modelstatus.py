"""docs/MODELS_AND_STATUS.md: the 10-model registry, what has been benchmarked, what has not, and the dataset registry.

Generated from configs/forecast/plan10.yaml, the measured reports, the frozen manifests and reports/forecast_plan/forecast_plan.json.
Hardware is NVIDIA H100 80 GB and B300 288 GB only; GPU counts are preliminary until validated.
"""
from __future__ import annotations

from pathlib import Path

from ..util import REPO_ROOT, load_json, load_yaml, now_iso

# model name (as in plan10.yaml) -> {origin, active, rules from the benchmark spec}
SPEC = {
    "IBM Granite 4.2 8B": ("United States", "IBM. Reasoning and general-purpose instruction model; small enterprise baseline. Thinking mode on; reasoning parser plugin from the model repo."),
    "Qwen3.5-9B": ("China", "Alibaba/Qwen. Record whether thinking mode is enabled and freeze the mode before the scored run (frozen: thinking on)."),
    "JetBrains Mellum 2.1 12B Thinking": ("Czech Republic", "JetBrains. Standard Thinking checkpoint; no speculative decoding and no separate MTP checkpoint in the baseline."),
    "Mistral Devstral Small 2 24B": ("France", "Mistral AI. Official FP8 checkpoint; record the effective compute precision."),
    "Qwen3-Coder-30B-A3B-Instruct": ("China", "Alibaba/Qwen. BF16 primary (an FP8 checkpoint is a separate optional precision experiment). 61 GB of weights on one H100 must be validated."),
    "GPT-OSS-120B": ("United States", "OpenAI. Native MXFP4, do not convert to BF16 or quantize further. Medium reasoning effort is the baseline, high is optional. Record reasoning tokens separately from answer tokens."),
    "Z.ai GLM-5.3": ("China", "Z.ai / Zhipu AI. FP8; official repository https://github.com/zai-org/GLM-5."),
    "Mistral Large 4": ("France", "Mistral AI. FP8; validate distributed-inference compatibility, actual tensor precision and available KV cache before the full run."),
    "Amazon Ergo": ("United States", "Amazon. Native MXFP4 primary (MXFP8 and BF16 variants exist). MXFP4 reduces storage and memory, not the parameter count. Published context 1M, benchmark context 16,384."),
    "Moonshot Kimi K3.1 Pro": ("China", "Moonshot AI. Native MXFP4 weights with MXFP8 activations; validate the official serving config, runtime compatibility and the actual checkpoint size."),
}
CATEGORIES = {   # per-model categories decided 2026-12-07 (docs/DECISIONS_AND_NOTES.md)
    "IBM Granite 4.2 8B": "Understanding, Generation", "Qwen3.5-9B": "Understanding, Generation",
    "JetBrains Mellum 2.1 12B Thinking": "Generation, Maintenance", "Mistral Devstral Small 2 24B": "Maintenance, Agentic",
    "Qwen3-Coder-30B-A3B-Instruct": "Generation, Maintenance, Agentic", "GPT-OSS-120B": "Understanding, Generation, Agentic",
    "Z.ai GLM-5.3": "all four", "Mistral Large 4": "all four", "Amazon Ergo": "all four", "Moonshot Kimi K3.1 Pro": "all four",
}
RUN_FOR = {"Qwen3.5-9B": ["pilot-qwen3.5-9b", "pilot-qwen3.5-9b-relaxed"], "Mistral Devstral Small 2 24B": ["pilot-devstral-small-2"],
           "IBM Granite 4.2 8B": ["granite-4.2-8b-ag31", "granite-4.2-8b-ag32"]}
# dataset: (understanding, generation, maintenance, agentic, adapter status in this repo, pilot cases that ran, note)
DATASETS = [
    ("SWE-QA-Pro", 20, 0, 0, 0, "built (repo Q&A, read-only agent)", 4, "rubric graded by Claude (AI-graded), human spot-check pending; 16 more rows to select"),
    ("Long Code Arena", 40, 0, 0, 0, "built (commit messages and module summaries)", 6, "rubric graded by Claude; 34 more rows to select"),
    ("SWE-PRBench", 20, 0, 20, 0, "built for the review task (maintenance); the understanding variant is not adapted", 2, "use distinct cases for the two categories; hide review comments and PR descriptions"),
    ("FreshStack", 20, 0, 0, 0, "NOT built (retrieval benchmark, needs a grounded Q&A adaptation)", 0, "give every model identical documentation; do not mix retrieval quality with generation quality"),
    ("SWT-Bench", 10, 0, 10, 0, "built for test generation (maintenance); the diagnosis variant is not adapted", 2, "generated tests must fail on the buggy version and pass on the fixed one"),
    ("BigCodeBench (Instruct)", 0, 40, 0, 0, "built", 3, "hidden unit tests, pass@1"),
    ("SAFIM", 0, 80, 0, 0, "built (block, control, API)", 5, "executed with our g++ runner unless ExecEval is built; label adapted FIM for models without native FIM tokens; report autocomplete latency separately"),
    ("GitChameleon 2.0", 0, 20, 0, 0, "built", 2, "pin package versions; identical version docs to every model"),
    ("Multi-step SWE (Klavis)", 0, 4, 8, 2, "chains built and run (AG-31, AG-32); the 12 single steps are NOT built", 0, "report step-level and whole-chain success separately; keep the two chains identifiable"),
    ("SWE-PolyBench (Verified)", 0, 0, 10, 0, "built", 2, "hidden regression and targeted tests"),
    ("MLCQ", 0, 0, 40, 0, "built (code smells)", 4, "broader architectural debt needs separately authored cases"),
    ("BFCL (multi-turn)", 0, 0, 0, 20, "built (pinned release and evaluator)", 8, "pin a specific BFCL release"),
    ("RepoTransBench", 0, 0, 0, 4, "built (Python to Java, whole project)", 2, "no substitute dataset without approval"),
    ("Fresh custom cases", 40, 10, 10, 6, "NOT authored (66 cases, deferred)", 0, "report public and fresh scores separately"),
]


def _reports(reports_dir: Path) -> dict:
    out = {}
    for p in Path(reports_dir).glob("*/report.json"):
        r = load_json(p)
        if not r.get("mock") and r.get("case_walls") and p.parent.name == r.get("run_id"):
            out[r["run_id"]] = r
    return out


def _steps(results_dir: Path, run_id: str) -> tuple[int, int] | None:
    ds = list((results_dir / "vm_export" / run_id / "chains").glob("*/[0-9]*.json"))
    if not ds:
        return None
    st = [load_json(p).get("status") for p in ds]
    return sum(s == "pass" for s in st), len(st)


def build(reports_dir: Path = REPO_ROOT / "reports", results_dir: Path = REPO_ROOT / "results") -> str:
    cfg = load_yaml(REPO_ROOT / "configs" / "forecast" / "plan10.yaml")
    reps = _reports(reports_dir)
    fp = reports_dir / "forecast_plan" / "forecast_plan.json"
    fc = load_json(fp) if fp.exists() else None
    L = ["# Models and benchmark status", "",
         f"Generated {now_iso()} by `cbench models-status` from `configs/forecast/plan10.yaml`, the measured reports and the forecast. Hardware: NVIDIA H100 80 GB and B300 288 GB only. "
         "GPU counts are preliminary until validated against checkpoint memory, engine compatibility, context length, KV cache, concurrency and distributed-inference needs. "
         "Total parameters set the memory for weights; active parameters set per-token compute: never size memory from active parameters alone.", "",
         "## 1. Scope", "",
         "- 10 open-weight models, 4 categories, 25 developer subtasks, 13 public datasets, **434 cases per model** = 368 public + 66 fresh; 4,340 attempts for one complete run. Llama is excluded.",
         "- Categories: Understanding & Communication 150, Code Generation 154, Quality & Maintenance 98, Agentic Programming 32 (the 2 long Klavis chains are in the public 368).",
         "- Cost estimates cover the 368 public attempts and, separately, the 66 fresh cases.", "",
         "## 2. Model registry", "",
         "| # | Model | Origin | Size (total / active) | Precision | GPUs | Weights (GB) | Checkpoint | Categories tested | Optional cross-hardware |", "|---|---|---|---|---|---|---|---|---|---|"]
    for i, m in enumerate(cfg["models"], 1):
        hw = m["hardware"]
        opt = "1× B300 (feasible)" if hw["gpu"] == "H100" else "none: not practical on H100"
        L.append(f"| {i} | {m['name']} | {SPEC[m['name']][0]} | {m['params']} | {m['precision']} | {hw['count']}× {hw['gpu']} | {m['weights_gb']['value']:,.0f} ({m['weights_gb']['basis']}) | `{m['checkpoint']}` | {CATEGORIES.get(m['name'], 'all four')} | {opt} |")
    L += ["", "Rules from the benchmark spec:", ""] + [f"- **{n}**: {SPEC[n][1]}" for n in SPEC]
    L += ["", "Fit notes (preliminary):", ""] + [f"- **{m['name']}**: {m['feasibility']}" for m in cfg["models"] if m.get("feasibility")]
    L += ["", "## 3. What has been benchmarked and what has not", "",
          "| Model | Benchmarked so far | Not yet run |", "|---|---|---|"]
    for m in cfg["models"]:
        done, parts = [], []
        for rid in RUN_FOR.get(m["name"], []):
            r = reps.get(rid)
            if not r:
                continue
            o = r["quality"]["overall"]
            if rid.startswith("granite"):
                stp = _steps(results_dir, rid)
                chain = "AG-31 (8 steps)" if rid.endswith("ag31") else "AG-32 (15 steps)"
                done.append(f"{chain}: {stp[0]}/{stp[1]} steps passed, chain {'passed' if o['pass'] else 'not passed'}" if stp else f"{chain}: chain {'passed' if o['pass'] else 'not passed'}")
            else:
                lim = " (relaxed limits)" if "relaxed" in rid else ""
                done.append(f"40-case pilot{lim}: {o['pass']}/{o['assigned']} passed")
        if m["name"] == "IBM Granite 4.2 8B":
            parts.append("the 366 public main cases and the 66 fresh cases")
        elif done:
            parts.append("the 2 Klavis chains and the 366 public main cases (only the 40-case pilot subset ran)" if m["name"] in ("Qwen3.5-9B", "Mistral Devstral Small 2 24B") else "")
            parts = [p for p in parts if p] + ["the 66 fresh cases"]
        else:
            parts.append("everything: no run, no pinned revision, not launched")
        L.append(f"| {m['name']} | {'; '.join(done) or 'nothing'} | {'; '.join(parts)} |")
    L += ["", "Pilot result summary: Qwen3.5-9B 14/40 (standard limits) and 18/40 (relaxed limits); Devstral Small 2 16/40; Granite 4.2 8B 0 of 23 chain steps (0/8 and 0/15). One attempt per case; differences of a few cases are within noise. "
          "Written answers were graded by Claude, not by a human.", "",
          "Optional runs not done and not in the cost totals: GPT-OSS-120B at high reasoning effort; every cross-hardware run (H100 models on 1× B300).", "",
          "## 4. Dataset registry and case allocation", "",
          "| Dataset | Understanding | Generation | Maintenance | Agentic | Total | Adapter / grader status | Pilot cases run | Notes |", "|---|---|---|---|---|---|---|---|---|"]
    tot = [0, 0, 0, 0]
    for n, u, g, mt, a, st, pc, note in DATASETS:
        tot = [tot[0] + u, tot[1] + g, tot[2] + mt, tot[3] + a]
        L.append(f"| {n} | {u} | {g} | {mt} | {a} | {u + g + mt + a} | {st} | {pc} | {note} |")
    L.append(f"| **Total** | **{tot[0]}** | **{tot[1]}** | **{tot[2]}** | **{tot[3]}** | **{sum(tot)}** | | 40 | |")
    L += ["", "The public datasets sum to 368 (the fresh row is the other 66). The 40-case pilot covered 10 cases per category; the other 326 main rows are not selected yet (the 2 chains are separate) (`cbench select434` is not built).", ""]
    if fc:
        t, sc = fc["totals"], fc["scope"]
        h100_base = sum(x["cost_public"]["spot"]["base"] for x in fc["models"] if x["gpu"] == "H100")
        b300_share = sum(x["cost_public"]["on_demand"]["base"] for x in fc["models"] if x["gpu"] == "B300") / t["public"]["mixed"]["base"]
        tri = lambda d: " / ".join(f"${d[k]:,.0f}" for k in ("low", "base", "high"))
        L += ["## 5. Cost summary (details: `reports/forecast_plan/forecast_plan.md`)", "",
              f"- Prices (USD per GPU-hour): H100 spot ${fc['rates']['h100_spot']:.2f}, H100 on-demand ${fc['rates']['h100_on_demand']:.2f}, B300 on-demand ${fc['rates']['b300_on_demand']:.2f}.",
              f"- Public scope ({sc['public_all']:,} attempts), H100 at spot and B300 at on-demand, low / base / high: **{tri(t['public']['mixed'])}**; everything on-demand {tri(t['public']['all_on_demand'])}.",
              f"- Full scope ({sc['full_all']:,} attempts): **{tri(t['full']['mixed'])}**.",
              f"- The B300 models are {b300_share:.0%} of the base public-scope cost; the six H100 models together cost about ${h100_base:,.0f} at spot (base).", ""]
    L += ["## 6. Open items", "",
          "- Pin revisions for every checkpoint not yet pinned (Mellum, GPT-OSS, Mistral Large 4, GLM-5.3, Ergo, Kimi, Qwen3-Coder) and read the real checkpoint sizes.",
          "- Validate the preliminary GPU counts (GLM-5.3 4× B300, Mistral Large 4 8× B300, Ergo 4× B300, Kimi 8× B300) and the single-H100 fit of Qwen3-Coder and GPT-OSS-120B.",
          "- Live Nebius B300 spot price and capacity (the headline uses on-demand $9.50).",
          "- Build the selection of the 328 remaining public rows, the FreshStack adaptation, the 12 single Klavis steps and the other-category variants of SWE-PRBench and SWT-Bench.",
          "- Author the 66 fresh cases (deferred); import the real Nebius bill; spot-check AI grades; delete the disk only after confirmation.", ""]
    return "\n".join(L)
