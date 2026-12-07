"""Validate the 16,384-token starting limit for every case with each model's tokenizer.

For each case: initial prompt tokens (messages + tool schemas), the output reservation, and a
projection of tool history for agentic modes. Cases that cannot fit are flagged
`context_over_limit` (needs an approved adaptation before the final freeze); cases likely to
exhaust the window during an agent loop are flagged `context_risk`. Nothing is truncated.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..agent.bfcl_loop import compile_tools
from ..agent.tools import tool_specs
from ..config import load_model_config
from ..prompts import build_messages
from ..tokens import count_messages, load_tokenizer
from ..util import REPO_ROOT, atomic_write_json, atomic_write_text, load_json, now_iso

# Planning assumption for agent loops: average tokens added per turn (assistant call + tool output).
TOKENS_PER_TURN = {"readonly_agent": 1800, "edit_agent": 2200, "translate_agent": 2600, "bfcl": 600}
EXPECTED_TURNS = {"readonly_agent": 10, "edit_agent": 15, "translate_agent": 30, "bfcl": 8}


def _repo_tokens(tok, root: Path, exts: tuple[str, ...]) -> int | None:
    if not root.exists():
        return None
    n = 0
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in exts and ".git" not in p.parts:
            n += len(tok.encode(p.read_text(encoding="utf-8", errors="ignore")).ids)
    return n


def check(model_ids: list[str], run_cfg: dict, log=print) -> dict:
    manifest = load_json(REPO_ROOT / "manifest" / "pilot_manifest.frozen.json")
    out = {"checked_at": now_iso(), "method": "tokenizers library with each model's pinned tokenizer.json; "
           "+8 tokens per message for chat-template overhead; tool schemas tokenised as JSON",
           "assumptions": {"tokens_per_turn": TOKENS_PER_TURN, "expected_turns": EXPECTED_TURNS}, "models": {}, "cases": {}}
    toks = {}
    for mid in model_ids:
        m = load_model_config(mid)
        toks[mid] = load_tokenizer(m["tokenizer"]["hf_repo"], m["tokenizer"]["revision"], str(REPO_ROOT / "data" / "hf_cache"))
        out["models"][mid] = {"tokenizer": m["tokenizer"]}
    for c in manifest["cases"]:
        pid = c["pilot_id"]
        if c.get("support_status") == "blocked" or not c.get("mode"):
            out["cases"][pid] = {"status": "blocked"}
            continue
        v = load_json(REPO_ROOT / "data" / "cases" / pid / "visible.json")
        limits = c["limits"]
        row = {"mode": c["mode"], "context_limit": limits["context_tokens"], "max_output": limits["max_output_tokens"], "per_model": {}}
        for mid, tok in toks.items():
            if c["mode"] == "bfcl":
                entry = v["bfcl_entry"]
                tools = compile_tools(entry["function"], entry["id"].rsplit("_", 1)[0])
                msgs = entry["question"][0]
            else:
                msgs = build_messages(c["subtask"], v)
                tools = tool_specs(c["allowed_tools"]) if c.get("allowed_tools") else None
            prompt = count_messages(tok, msgs, tools)
            proj_hist = TOKENS_PER_TURN.get(c["mode"], 0) * EXPECTED_TURNS.get(c["mode"], 0)
            need = prompt + limits["max_output_tokens"] + proj_hist
            pm = {"initial_prompt_tokens": prompt, "projected_history_tokens": proj_hist, "projected_total": need}
            ws = v.get("workspace") or {}
            if ws.get("kind") in ("repo_snapshot", "repotrans"):
                root = REPO_ROOT / run_cfg["repos_dir"] / ws["path"]
                exts = (".py",) if c["subtask"] != "repo_translation" else (".py",)
                pm["workspace_source_tokens"] = _repo_tokens(tok, root / ("source" if ws["kind"] == "repotrans" else ""), exts)
            row["per_model"][mid] = pm
        worst = max(row["per_model"].values(), key=lambda x: x["projected_total"])
        if worst["initial_prompt_tokens"] + 256 > limits["context_tokens"]:
            row["verdict"] = "context_over_limit"
        elif worst["projected_total"] > limits["context_tokens"]:
            row["verdict"] = "context_risk"
        else:
            row["verdict"] = "fits"
        out["cases"][pid] = row
        log(f"[context] {pid} {row['verdict']} " + " ".join(f"{m}:{p['initial_prompt_tokens']}" for m, p in row["per_model"].items()))
    atomic_write_json(REPO_ROOT / "reports" / "context_check.json", out)
    _apply_flags(out)
    atomic_write_text(REPO_ROOT / "reports" / "context_check.md", render(out))
    return out


ADAPTATION_TEXT = {
    "test_generation": "The SWT-bench bm25_27k prompt alone exceeds 16,384 tokens (and 32,768 for M10 once output is reserved). "
                       "Proposal: set context_tokens=40960 for this case for every model (both models support far more; the vLLM server max_model_len is 40960). "
                       "Alternative: swap in the same instance from a shorter-retrieval SWT-bench variant.",
    "repo_translation": "A whole-repository translation agent loop will accumulate file contents and edits well past "
                        "16,384 tokens. Proposal: context_tokens=32768 for A09-A10 for every model. Otherwise context "
                        "exhaustion will be the expected outcome, reported as context_limit.",
    "bfcl_multi_turn": "Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any "
                       "context_limit stop as a measured outcome, or raise to 32768 for A08 only.",
}


def _apply_flags(out: dict) -> None:
    p = REPO_ROOT / "manifest" / "resolution_log.json"
    res = load_json(p)
    for pid, row in out["cases"].items():
        if pid not in res["cases"]:
            continue
        r = res["cases"][pid]
        r["flags"] = [f for f in r["flags"] if f["code"] not in ("context_over_limit", "context_risk")]
        v = row.get("verdict")
        if v in ("context_over_limit", "context_risk"):
            sub = r["entry"].get("subtask")
            nums = ", ".join(f"{m}: prompt {x['initial_prompt_tokens']:,}, projected {x['projected_total']:,}" for m, x in row["per_model"].items())
            r["flags"].append({"code": v, "severity": "decision" if v == "context_over_limit" else "warning",
                               "message": f"Context check vs {row['context_limit']:,} tokens ({nums}).",
                               "proposed_action": ADAPTATION_TEXT.get(sub, "Review whether the limit is adequate; report context_limit outcomes.")})
    atomic_write_json(p, res)


def render(out: dict) -> str:
    models = list(out["models"])
    lines = ["# Context-limit check (16,384-token starting limit)", "", f"Checked {out['checked_at']}. Method: {out['method']}.", "",
             "Agent-loop projection = expected turns × tokens per turn (planning assumption): "
             + ", ".join(f"{k}: {EXPECTED_TURNS[k]}×{TOKENS_PER_TURN[k]}" for k in TOKENS_PER_TURN), "",
             "| Case | Mode | Limit | " + " | ".join(f"{m} prompt / projected" for m in models) + " | Verdict |",
             "|---|---|---|" + "---|" * len(models) + "---|"]
    for pid, row in out["cases"].items():
        if row.get("status") == "blocked":
            lines.append(f"| {pid} | — | — | " + " | ".join("blocked" for _ in models) + " | blocked |")
            continue
        cells = [f"{row['per_model'][m]['initial_prompt_tokens']:,} / {row['per_model'][m]['projected_total']:,}" for m in models]
        lines.append(f"| {pid} | {row['mode']} | {row['context_limit']:,} | " + " | ".join(cells) + f" | **{row['verdict']}** |")
    return "\n".join(lines) + "\n"
