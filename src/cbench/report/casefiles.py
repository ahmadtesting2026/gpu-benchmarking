"""Per-case files: the exact question asked, the starting state ("before"), the model's result next to the expected
result ("after"), the grade, and links to the source record. Used by the dashboard's Cases tab and written as one
markdown file per case (reports/<run>/cases/<ID>.md).

"Exact question" is rebuilt by the same prompt builder the runner used, from the same visible input (whose hash is
pinned in the manifest), so it is the text the model received. Hidden/reference material is shown only here, after the
run, and is never part of the model's input.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from ..prompts import build_messages
from ..util import REPO_ROOT, load_json

CLIP_Q, CLIP = 14000, 9000


def _clip(s, n=CLIP):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[:n] + f"\n... [{len(s) - n:,} more characters not shown; full text in the files named in 'Source files']"


def _gh(repo_url: str) -> str:
    return repo_url.removesuffix(".git")


def hf_links(src: dict) -> list[dict]:
    url = src.get("url") or ""
    out = []
    if "huggingface.co/datasets/" in url:
        ds = url.split("huggingface.co/datasets/")[1].strip("/")
        cfg, split, pos = src.get("config") or "default", src.get("split") or "test", src.get("position")
        if src.get("name") == "bigcodebench":
            q = (src.get("native_id") or "").replace("/", "%2F")
            out.append({"label": "Dataset record (HF viewer, search)", "url": f"{url}/viewer/default/{split}?q={q}"})
        elif pos is not None:
            out.append({"label": f"Dataset record (HF viewer, row {pos})", "url": f"{url}/viewer/{cfg}/{split}?row={pos}"})
        else:
            q = str(src.get("native_id") or "").replace("/", "%2F")
            out.append({"label": "Dataset (HF viewer, search)", "url": f"{url}/viewer/default/{split}?q={q}"})
        ver, f = src.get("version"), src.get("file")
        if ver and re.fullmatch(r"[0-9a-f]{40}", str(ver)) and f:
            out.append({"label": f"Pinned data file @ {ver[:10]}", "url": f"{url}/blob/{ver}/{f}"})
        else:
            out.append({"label": "Dataset page", "url": url})
    elif url:
        out.append({"label": "Dataset / source page", "url": url})
    return out


def source_links(entry: dict, visible: dict, hidden: dict) -> list[dict]:
    s, name = entry["source"], entry["source"]["name"]
    p = visible.get("prompt") or {}
    links = hf_links(s)
    repo = entry.get("repository") or {}
    if name == "swe_qa_pro" and repo:
        links.append({"label": "Repository at the pinned commit", "url": f"{_gh(repo['url'])}/tree/{repo['commit']}"})
    elif name == "lca_cmg":
        links.append({"label": "The original commit on GitHub", "url": f"https://github.com/{p.get('repo')}/commit/{s.get('native_id')}"})
    elif name == "lca_modsum":
        links.append({"label": "Repository", "url": f"https://github.com/{str(p.get('repo', '')).replace('__', '/')}"})
        if hidden.get("path_to_docfile"):
            links.append({"label": "Documentation file the model had to write", "url": f"https://github.com/{str(p.get('repo', '')).replace('__', '/')}/blob/HEAD/{hidden['path_to_docfile']}"})
    elif name == "mlcq":
        row = hidden.get("row") or {}
        gh = str(row.get("repository") or "").replace("git@github.com:", "").removesuffix(".git")
        if gh and row.get("commit_hash"):
            links.append({"label": "The code under review on GitHub", "url": f"https://github.com/{gh}/blob/{row['commit_hash']}/{str(p.get('path', '')).lstrip('/')}#L{p.get('start_line')}-L{p.get('end_line')}"})
        links.append({"label": "MLCQ data set (Zenodo)", "url": "https://zenodo.org/records/3666840"})
    elif name == "swe_prbench":
        links.append({"label": "The pull request on GitHub", "url": f"https://github.com/{p.get('repo')}/pull/{p.get('pr_number')}"})
    elif name in ("swe_polybench", "swt_bench"):
        m = re.fullmatch(r"(.+?)__(.+)-(\d+)", str(s.get("native_id")))
        if m:
            links.append({"label": "Issue / pull request on GitHub", "url": f"https://github.com/{m.group(1)}/{m.group(2)}/pull/{m.group(3)}"})
        if repo:
            links.append({"label": "Repository at the base commit", "url": f"{_gh(repo['url'])}/tree/{repo['commit']}"})
    elif name == "bfcl":
        links.append({"label": f"BFCL entry {s.get('native_id')} (data file in the repository)", "url": "https://github.com/ShishirPatil/gorilla/tree/main/berkeley-function-call-leaderboard/bfcl_eval/data"})
        links.append({"label": "Package version used (bfcl-eval)", "url": "https://pypi.org/project/bfcl-eval/2026.3.23/"})
    elif name == "repotransbench":
        proj = str(s.get("native_id") or "")
        if "_" in proj:
            o, r = proj.split("_", 1)
            links.append({"label": "Original project on GitHub", "url": f"https://github.com/{o}/{r}"})
    elif name == "gitchameleon":
        pass
    elif name == "klavis_multistep_swe":
        base = f"{visible.get('source_url')}/tree/{visible.get('commit')}/{visible.get('task_path')}"
        links.append({"label": "Task at the pinned commit", "url": base})
        links += [{"label": f"Step {i + 1}: {st['name']}", "url": f"{base}/steps/{st['name']}"} for i, st in enumerate(visible.get("steps", []))]
    return links


def _chain_messages(visible: dict) -> tuple[list[dict], str]:
    from ..chain.runner import SYSTEM_PROMPT

    repo = REPO_ROOT / "data" / "repos" / str(visible.get("repo_dir"))
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    for i, st in enumerate(visible.get("steps", [])):
        f = repo / visible["task_path"] / "steps" / st["name"] / "instruction.md"
        text = f.read_text(encoding="utf-8") if f.exists() else "(instruction file not found in the local checkout)"
        msgs.append({"role": f"user (step {i + 1} of {visible.get('n_steps')}: {st['name']}; agent cap {int(st['agent_timeout_s'])} s)", "content": f"Step {i + 1} of {visible.get('n_steps')}.\n\n{text}"})
    return msgs, ("Each step is a separate conversation in the same container: the workspace from earlier steps is carried forward, the model's "
                  "history is not. Every step is run and scored, even after a failed one. The step instructions are shown in order below.")


def _messages(subtask: str, visible: dict) -> tuple[list[dict], str]:
    if subtask == "multi_step_chain":
        return _chain_messages(visible)
    if subtask == "bfcl_multi_turn":
        entry = visible.get("bfcl_entry") or {}
        turns = entry.get("question") or []
        msgs = []
        for i, t in enumerate(turns):
            for m in t:
                msgs.append({"role": f"{m.get('role', 'user')} (turn {i + 1})", "content": m.get("content", "")})
        funcs = entry.get("function") or []
        note = (f"Multi-turn function-calling task. The model also receives {len(funcs)} function definitions for the starting "
                f"tool set ({', '.join(f['name'] for f in funcs[:8])}{'...' if len(funcs) > 8 else ''}), plus any added mid-conversation. "
                "Each user turn is sent after the previous turn's function calls have run.")
        return msgs, note
    try:
        msgs = build_messages(subtask, visible)
        return [{"role": m["role"], "content": m["content"] if isinstance(m["content"], str) else json.dumps(m["content"])} for m in msgs], ""
    except Exception as ex:  # keep the file usable if a builder cannot rebuild
        return [{"role": "user", "content": json.dumps(visible.get("prompt"), indent=1)}], f"(prompt rebuilt from the stored input; builder error: {ex})"


def _ws_diff(orig: Path, ws: Path, limit=14000) -> str:
    if not orig.exists() or not ws.exists():
        return "(workspace not available)"
    try:
        r = subprocess.run(["diff", "-ruN", "-x", ".git", "-x", "node_modules", "-x", "target", "-x", "__pycache__", "-x", ".m2", str(orig), str(ws)],
                           capture_output=True, text=True, timeout=90)
        d = r.stdout.replace(str(orig), "a").replace(str(ws), "b")
    except Exception as ex:
        return f"(diff failed: {ex})"
    return _clip(d, limit) if d.strip() else "(the model made no changes to any file)"


def _bfcl_text(extra: dict) -> str:
    res = extra.get("bfcl_model_result")
    if not res:
        return "(no function calls recorded)"
    lines = []
    for i, turn in enumerate(res):
        lines.append(f"turn {i + 1}:")
        for step in turn:
            if isinstance(step, list):
                for c in step:
                    lines.append("   call " + json.dumps(c))
            else:
                lines.append(f"   {step}")
    return "\n".join(lines)


def _gold_steps(pid):
    """Steps whose reference solution scored 1.0, read from the saved reference check (never hard-coded)."""
    f = REPO_ROOT / "reports" / f"chain_gold_{pid}" / "chain_gold.json"
    try:
        ok = [r["step"].split("-")[0].lstrip("0") for r in load_json(f)["results"] if r["kind"].startswith("reference") and r.get("ok")]
    except Exception:
        return "the steps checked"
    return ("steps " + ", ".join(ok)) if ok else "the steps checked"


def build_case(pid: str, entry: dict, run_dir: Path, cfg: dict, ai_notes: dict) -> dict:
    cases_dir, hidden_dir = REPO_ROOT / cfg["cases_dir"], REPO_ROOT / cfg["hidden_dir"]
    visible = load_json(cases_dir / pid / "visible.json")
    hidden = load_json(hidden_dir / pid / "hidden.json")
    visible.setdefault("prompt", visible.get("prompt"))
    rec = load_json(run_dir / "cases" / f"{pid}.json") if (run_dir / "cases" / f"{pid}.json").exists() else {}
    atts = sorted((run_dir / "attempts" / pid).glob("attempt-*.json")) if (run_dir / "attempts" / pid).exists() else []
    att = load_json(atts[-1]) if atts else {}
    out = (att.get("output") or {})
    sub, name = entry["subtask"], entry["source"]["name"]
    p = visible.get("prompt") or {}
    msgs, note = _messages(sub, visible)
    final = (out.get("final_text") or "").strip()
    if not final:   # the model never produced a final answer: say why, and show the tail of its reasoning
        last = (out.get("calls") or [{}])[-1]
        why = ("it reached the output-token limit while still thinking (finish_reason=length)" if last.get("finish_reason") == "length"
               else f"the run ended by '{att.get('termination') or rec.get('termination')}' without a final answer")
        tail = (last.get("reasoning_content") or "")[-1500:]
        final = f"(no final answer: {why})" + (f"\n\nEnd of the model's reasoning:\n...{tail}" if tail else "")
    ws_dir = run_dir / "workspaces" / pid / f"attempt-{att.get('attempt', 1)}"
    wsk = (visible.get("workspace") or {})
    original = (REPO_ROOT / cfg["repos_dir"] / wsk["path"]) if wsk.get("path") else None

    before = after = expected = None
    if sub == "repo_qa":
        before = ("Starting state", f"Read-only checkout of {p.get('repo')} at commit {p.get('commit')}. The model explores it with list_dir / read_file / search.")
        after = ("Model's answer", final)
        expected = ("Reference answer (hidden from the model)", hidden.get("reference"))
    elif sub == "commit_message":
        before = ("The diff the model was given", p.get("diff"))
        after = ("Model's commit message", final)
        expected = ("Real commit message (hidden)", hidden.get("reference"))
    elif sub == "module_summary":
        before = ("Starting state", f"Read-only checkout of {p.get('repo')}; the target documentation file is removed. Task: '{p.get('intent')}' for {p.get('docfile_name')} using {', '.join(p.get('relevant_code_files') or [])}.")
        after = ("Model's documentation", final)
        expected = ("Reference documentation (hidden)", hidden.get("reference"))
    elif sub == "bigcodebench_instruct":
        before = ("Starting point (function signature and imports)", hidden.get("code_prompt"))
        after = ("Model's code", final)
        expected = ("Canonical solution (hidden)", (hidden.get("code_prompt") or "") + (hidden.get("canonical_solution") or ""))
    elif sub.startswith("safim"):
        before = ("Code with the hole the model must fill", p.get("prompt"))
        after = ("Model's completion", final)
        expected = ("Ground-truth completion (hidden)", hidden.get("ground_truth"))
    elif sub == "gitchameleon":
        before = ("Starting code", p.get("starting_code"))
        after = ("Model's code", final)
        expected = ("Reference solution (hidden)", hidden.get("solution"))
    elif sub == "code_smell":
        before = ("Code under review", p.get("code"))
        after = ("Model's rating", final)
        expected = ("Dataset label (hidden)", f"smell '{hidden.get('smell')}': reviewer severities {hidden.get('severities')} -> aggregated label")
    elif sub == "pr_review":
        before = ("Pull request given to the model", f"{p.get('title')}\n\n{p.get('description') or ''}\n\n{p.get('diff')}")
        after = ("Model's review comments", final)
        expected = ("Human reviewer comments (hidden)", "\n\n".join(f"[{c.get('comment_id')}] {c.get('file')}:{c.get('line')}\n{c.get('body')}" for c in hidden.get("substantive_comments", [])))
    elif sub == "issue_fix":
        before = ("Starting state", f"{p.get('repo')} ({p.get('language')}) at base commit {p.get('base_commit')} in a writable workspace.\n\nIssue:\n{p.get('problem_statement')}")
        after = ("Model's changes (diff of its workspace against the original)", _ws_diff(original, ws_dir) if original else "(none)")
        expected = ("Gold patch (hidden)", hidden.get("patch"))
    elif sub == "test_generation":
        before = ("Starting state", "The model gets the issue text and retrieved code (the exact prompt is above) and must write a test.")
        after = ("Model's test patch", final)
        expected = ("Gold test patch (hidden)", re.sub(r"^</?patch>\s*\n?", "", hidden.get("gold_test_patch") or "", flags=re.M))
    elif sub == "bfcl_multi_turn":
        before = ("Starting state", "A simulated API environment (files / math / vehicle / ...) in its initial state.")
        after = ("Model's function calls, per turn", _bfcl_text(out.get("extra") or {}))
        expected = ("Ground-truth calls (hidden)", "\n".join(f"turn {i + 1}: {c}" for i, c in enumerate(hidden.get("ground_truth") or [])))
    elif sub == "repo_translation":
        before = ("Starting state", f"Python project '{p.get('project')}' plus an empty Java target skeleton; public tests: {', '.join(p.get('public_test_files') or []) or 'none listed'}.")
        after = ("Model's changes (diff of its workspace against the original)", _ws_diff(original, ws_dir) if original else "(none)")
        expected = ("What counts as correct (hidden)", f"No reference translation exists. {hidden.get('hidden_test_files')} hidden JUnit test files from the original project must pass under mvn test.")
    elif sub == "multi_step_chain":
        steps = []
        for f in sorted((run_dir / "chains" / pid).glob("[0-9]*.json")):
            d = load_json(f)
            steps.append(f"{d.get('index')}. {d.get('step')}: {d.get('status')} (reward {d.get('reward')}, agent {d.get('agent_s')} s, verifier {d.get('verifier_s')} s, {d.get('turns')} turns, ended by {d.get('termination')})")
        before = ("Starting state", f"{visible.get('task')} at the pinned commit: the baseline repository in /app of the agent container. {visible.get('n_steps')} dependent steps; network: {visible.get('agent_network')}.")
        after = ("Result of each step (its own verifier)", "\n".join(steps) or "(no steps recorded)")
        expected = ("What counts as correct", "A step passes only when its verifier gives reward exactly 1.0; the chain passes when all steps do. The task's reference solution (in the pinned repository) scored 1.0 through the same harness on " + _gold_steps(pid) + " before the run; an untouched baseline scored 0.0.")
    g = (rec.get("grade") or {})
    detail = g.get("detail") or {}
    return {"pilot_id": pid, "category": entry["category"], "subtask": sub, "dataset": name, "native_id": entry["source"].get("native_id"),
            "links": source_links(entry, visible, hidden), "question": [{"role": m["role"], "content": _clip(m["content"], CLIP_Q)} for m in msgs],
            "question_note": note, "tools_offered": entry.get("allowed_tools") or [],
            "source_files": {"visible_input": f"data/cases/{pid}/visible.json", "hidden_material": f"data/hidden/{pid}/", "attempt_log": f"{run_dir}/attempts/{pid}/"},
            "before": {"title": before[0], "text": _clip(before[1])}, "model": {"title": after[0], "text": _clip(after[1])},
            "expected": {"title": expected[0], "text": _clip(expected[1])},
            "status": rec.get("status"), "termination": rec.get("termination"),
            "grade": {"reason": g.get("reason"), "score": g.get("score"), "tests_passed": g.get("tests_passed"), "tests_total": g.get("tests_total"),
                      "detail": {k: (v if isinstance(v, (int, float, str, bool, type(None))) else json.dumps(v)[:500]) for k, v in list(detail.items())[:8]}},
            "ai_notes": ai_notes.get(pid)}


def to_markdown(c: dict) -> str:
    L = [f"# {c['pilot_id']}: {c['subtask']} ({c['category']})", "", f"Dataset: **{c['dataset']}**, record `{c['native_id']}`", "", "**Links to the question's source:**", ""]
    L += [f"- [{l['label']}]({l['url']})" for l in c["links"]] or ["- (none)"]
    L += ["", f"**Result:** {c['status']} ({c['termination']}). Grader: {c['grade']['reason']}", "", "## The exact question asked", ""]
    if c["question_note"]:
        L += [c["question_note"], ""]
    for m in c["question"]:
        L += [f"**{m['role']}:**", "", "```text", m["content"], "```", ""]
    L += [f"## Before: {c['before']['title']}", "", "```text", c["before"]["text"], "```", "",
          f"## After: {c['model']['title']}", "", "```text", c["model"]["text"], "```", "",
          f"## Expected: {c['expected']['title']}", "", "```text", c["expected"]["text"], "```", ""]
    if c.get("ai_notes"):
        L += ["## AI grading", "", f"Score {c['ai_notes']['score']:.3f} ({'pass' if c['ai_notes']['pass'] else 'fail'}). {c['ai_notes']['rationale']}", ""]
    L += ["## Source files", ""] + [f"- {k}: `{v}`" for k, v in c["source_files"].items()]
    return "\n".join(L) + "\n"
