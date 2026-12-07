"""Resolve each pilot selection to a native record and split it into model-visible inputs
and hidden grading material.

Outputs (all under data/, gitignored):
  data/cases/<pid>/visible.json     what prompt builders and the agent workspace may use
  data/hidden/<pid>/hidden.json     answers, tests, labels (grader-only)
  data/hidden/<pid>/files/...       hidden test files (grader-only)
and returns manifest entries + per-case flags for manifest/issues.md.
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

from ..prompts import PROMPT_BUILDERS
from ..graders import GRADER_FOR_SUBTASK
from ..util import REPO_ROOT, atomic_write_json, sha256_obj, sha256_text
from .sources import DATA, SOURCES, hf_file, load_records, repotrans_archive, repotrans_project_names

CASES = DATA / "cases"
HIDDEN = DATA / "hidden"
REPOS = DATA / "repos"


def flag(code: str, message: str, severity: str = "warning", proposal: str | None = None) -> dict:
    f = {"code": code, "severity": severity, "message": message}
    if proposal:
        f["proposed_action"] = proposal
    return f


def _source_block(sel: dict, prov: dict, native_id: str | None, record: dict | None) -> dict:
    s = SOURCES[sel["source"]]
    block = {"name": sel["source"], "dataset": s["dataset"], "url": s["url"],
             "version": s.get("revision") or s.get("version") or s.get("sha256"),
             "config": sel.get("config"), "split": sel.get("split"), "position": sel.get("position"),
             "native_id": native_id, "record_sha256": sha256_obj(record) if record is not None else None,
             "file": prov.get("file"), "file_sha256": prov.get("file_sha256")}
    if s.get("evaluator"):
        block["evaluator"] = s["evaluator"]
    return block


def _get(records: list[dict], sel: dict, key: str | None = None) -> tuple[dict | None, int | None, str | None]:
    if sel.get("native_id") and key:
        for i, r in enumerate(records):
            if str(r.get(key)) == sel["native_id"]:
                return r, i, None
        return None, None, f"native id {sel['native_id']} not found"
    pos = sel["position"]
    if pos >= len(records):
        return None, pos, f"position {pos} out of range: the split has {len(records)} records (valid 0..{len(records) - 1})"
    return records[pos], pos, None


def build_case(sel: dict) -> dict:
    """Returns {entry, visible, hidden, hidden_files, flags, prepare}."""
    src, sub = sel["source"], sel["subtask"]
    flags: list[dict] = []
    prepare: list[dict] = []
    hidden_files: dict[str, str] = {}
    visible: dict = {}
    hidden: dict = {}
    repo = None
    native = None
    rec = None
    prov: dict = {}

    if src == "swe_qa_pro":
        rows, prov = load_records(src, "test")
        rec, _, err = _get(rows, sel)
        if rec:
            native = f"{rec['repo']}@{rec['commit_id'][:12]}#q{sha256_text(rec['question'])[:10]}"
            owner, name = rec["repo"].split("/")
            path = f"{owner}__{name}@{rec['commit_id']}"
            repo = {"url": f"https://github.com/{rec['repo']}.git", "commit": rec["commit_id"]}
            visible = {"prompt": {"repo": rec["repo"], "commit": rec["commit_id"], "question": rec["question"]},
                       "workspace": {"kind": "repo_snapshot", "path": path, "writable": False}}
            hidden = {"reference": rec["answer"], "qa_type": rec["qa_type"], "cluster": rec["cluster"]}
            prepare.append({"kind": "git", "url": repo["url"], "commit": repo["commit"], "dest": path})
            flags.append(flag("native_id_synthesized", "SWE-QA-Pro rows have no ID field; native_id = repo@commit#question-hash; record_sha256 identifies the row.", "info"))
    elif src == "lca_cmg":
        rows, prov = load_records(src, "default/test")
        rec, _, err = _get(rows, sel)
        if rec:
            native = rec["hash"]
            mods = json.loads(rec["mods"]) if isinstance(rec["mods"], str) else rec["mods"]
            diff = "\n".join(f"diff --git a/{m.get('old_path') or m.get('new_path')} b/{m.get('new_path') or m.get('old_path')}\n"
                             f"({m.get('change_type')})\n{m.get('diff', '')}" for m in mods)
            repo = {"url": f"https://github.com/{rec['repo']}.git", "commit": rec["hash"]}
            visible = {"prompt": {"repo": rec["repo"], "diff": diff}, "workspace": {"kind": "none"}}
            hidden = {"reference": rec["message"], "license": rec.get("license")}
    elif src == "lca_modsum":
        rows, prov = load_records(src, "test")
        rec, _, err = _get(rows, sel)
        if rec:
            native = rec["path_to_docfile"]
            files = json.loads(rec["relevant_code_files"]) if isinstance(rec["relevant_code_files"], str) else rec["relevant_code_files"]
            strip = lambda p: p.split("/", 1)[1] if p.startswith(rec["repo"] + "/") else p
            visible = {"prompt": {"repo": rec["repo"], "docfile_name": rec["docfile_name"], "doc_type": rec["doc_type"],
                                  "intent": rec["intent"], "relevant_code_files": [strip(f) for f in files],
                                  "relevant_code_dir": strip(rec.get("relevant_code_dir") or "")},
                       "workspace": {"kind": "repo_snapshot", "path": f"modsum/{rec['repo']}", "writable": False,
                                     "exclude_paths": [strip(rec["path_to_docfile"])]}}
            hidden = {"reference": rec["target_text"], "path_to_docfile": rec["path_to_docfile"]}
            prepare.append({"kind": "modsum_zip", "repo": rec["repo"], "dest": f"modsum/{rec['repo']}",
                            "remove": [strip(rec["path_to_docfile"])]})
            ctx_chars = len(rec.get("relevant_code_context") or "")
            flags.append(flag("context_adaptation",
                              f"Benchmark ships the relevant code inline ({ctx_chars:,} chars, more than a 16,384-token window). "
                              "Adaptation: the model reads the relevant files incrementally with read-only tools instead "
                              "of receiving the whole context in one prompt. The target doc file is removed from the workspace.",
                              "warning"))
    elif src == "bigcodebench":
        rows, prov = load_records(src, "v0.1.4")
        rec, _, err = _get(rows, sel, "task_id")
        if rec:
            native = rec["task_id"]
            visible = {"prompt": {"instruct_prompt": rec["instruct_prompt"], "entry_point": rec["entry_point"]},
                       "workspace": {"kind": "none"}}
            hidden = {"test": rec["test"], "canonical_solution": rec["canonical_solution"], "libs": rec["libs"],
                      "code_prompt": rec["code_prompt"], "entry_point": rec["entry_point"], "image": "cbench-bcb:official"}
            flags.append(flag("stdlib_only", f"libs={rec['libs']}: standard library only; graded by the official BigCodeBench sanitize + untrusted_check (pinned commit) in cbench-bcb:official.", "info"))
    elif src == "safim":
        key = f"{sel['config']}/test"
        rows, prov = load_records(src, key)
        rec, _, err = _get(rows, sel)
        if rec:
            native = rec["task_id"]
            visible = {"prompt": {"prompt": rec["prompt"], "lang": rec["lang"]}, "workspace": {"kind": "none"}}
            tests = rec["unit_tests"] if not isinstance(rec["unit_tests"], str) else json.loads(rec["unit_tests"])
            hidden = {"eval_prompt": rec["eval_prompt"], "ground_truth": rec["ground_truth"], "unit_tests": tests,
                      "lang": rec["lang"], "problem_source": rec.get("problem_source")}
            if not tests:
                flags.append(flag("syntax_match_grading", "No unit tests: graded by SAFIM's official syntax_match against ground truth (as in evaluate.py).", "info"))
    elif src == "gitchameleon":
        rows, prov = load_records(src, "problems/train")
        sols, _ = load_records(src, "solutions/train")
        rec, _, err = _get(rows, sel)
        if rec:
            native = str(rec["example_id"])
            if native != str(sel["position"]):
                flags.append(flag("position_vs_example_id", f"Record at position {sel['position']} has example_id {native}; the manifest records both.", "info"))
            sol = next((s for s in sols if str(s["example_id"]) == native), None)
            test_path = hf_file(src, SOURCES[src]["hidden_test_pattern"].format(example_id=native))
            hidden_files[f"test_sample_{native}.py"] = test_path.read_text(encoding="utf-8")
            visible = {"prompt": {k: rec[k] for k in ("python_version", "library", "version", "problem", "starting_code",
                                                      "additional_dependencies")}, "workspace": {"kind": "none"}}
            hidden = {"example_id": native, "python_version": rec["python_version"], "library": rec["library"],
                      "version": rec["version"], "additional_dependencies": rec.get("additional_dependencies") or "",
                      "solution": sol["answer"] if sol else None, "visible_test": rec.get("test")}
            flags.append(flag("split_resolved", "GitChameleon 2.0 'problems' configuration has a single split named 'train' (no test split).", "info"))
    elif src == "mlcq":
        rows, prov = load_records(src, "csv")
        rec, _, err = _get(rows, sel)
        if rec:
            native = f"review:{rec['id']}/sample:{rec['sample_id']}"
            sevs = [r["severity"] for r in rows if r["sample_id"] == rec["sample_id"] and r["smell"] == rec["smell"]]
            gh = rec["repository"].replace("git@github.com:", "").removesuffix(".git")
            repo = {"url": f"https://github.com/{gh}.git", "commit": rec["commit_hash"]}
            code, fetch_err = _fetch_lines(gh, rec["commit_hash"], rec["path"], int(rec["start_line"]), int(rec["end_line"]))
            if fetch_err:
                flags.append(flag("source_inaccessible", fetch_err, "blocker"))
            visible = {"prompt": {"code": code or "", "code_type": rec["type"], "code_name": rec["code_name"],
                                  "repository": f"https://github.com/{gh}", "path": rec["path"].lstrip("/"),
                                  "start_line": int(rec["start_line"]), "end_line": int(rec["end_line"])},
                       "workspace": {"kind": "none"}}
            hidden = {"smell": rec["smell"], "severities": sevs, "row": rec}
            if all(s == "none" for s in sevs):
                flags.append(flag("label_all_none",
                                  f"All {len(sevs)} reviewer label(s) for this sample/smell are 'none'. A model that always "
                                  "answers 'no smell' passes; the four selected MLCQ rows are all 'none', so M01-M04 cannot "
                                  "separate a capable model from a trivial baseline.", "warning",
                                  "Consider replacing some rows with positives (see issues.md proposal)."))
            if len(sevs) == 1:
                flags.append(flag("single_reviewer", "Only one reviewer labelled this sample/smell.", "info"))
    elif src == "swe_prbench":
        rows, prov = load_records(src, "prs")
        rec, _, err = _get(rows, sel, "task_id")
        if rec:
            native = rec["task_id"]
            ann_path = hf_file(src, SOURCES[src]["annotation_pattern"].format(task_id=native))
            ann = json.loads(ann_path.read_text())
            subst = [c for c in ann["comments"] if c["comment_id"] in set(ann["substantive_comment_ids"])]
            repo = {"url": rec["repo_clone_url"], "commit": rec["base_commit"], "head_commit": rec["head_commit"]}
            visible = {"prompt": {"repo": rec["repo"], "pr_number": rec["pr_number"], "title": rec["title"],
                                  "description": rec["description"], "diff": rec["diff_patch"]},
                       "workspace": {"kind": "none"}}
            hidden = {"substantive_comments": subst, "requested_change_ids": [c["comment_id"] for c in ann["requested_changes"]],
                      "annotation_sha256": sha256_text(ann_path.read_text())}
            flags.append(flag("judge_adaptation", "Official scoring uses a GPT-5.2 judge; pilot uses location pre-match + blinded human confirmation (pending_manual until graded).", "warning"))
    elif src == "swe_polybench":
        rows, prov = load_records(src, "test")
        rec, _, err = _get(rows, sel)
        if rec:
            native = rec["instance_id"]
            owner, name = rec["repo"].split("/")
            path = f"{owner}__{name}@{rec['base_commit']}"
            repo = {"url": f"https://github.com/{rec['repo']}.git", "commit": rec["base_commit"]}
            visible = {"prompt": {"repo": rec["repo"], "language": rec["language"], "base_commit": rec["base_commit"],
                                  "problem_statement": rec["problem_statement"]},
                       "workspace": {"kind": "repo_snapshot", "path": path, "writable": True, "keep_git": True}}
            hidden = {"instance_id": native, "patch": rec["patch"], "test_patch": rec["test_patch"], "F2P": rec["F2P"],
                      "P2P": rec["P2P"], "test_command": rec["test_command"], "dataset_row": rec}
            prepare.append({"kind": "git", "url": repo["url"], "commit": repo["commit"], "dest": path})
            image = SOURCES[src]["image_pattern"].format(instance_id=native)
            prepare.append({"kind": "docker_image", "image": image})
            exists = _image_exists(image)
            if exists is False:
                flags.append(flag("prebuilt_image_missing",
                                  f"{image} is not published on GHCR; the harness must build it from the dataset Dockerfile "
                                  "(FROM polybench_<lang>_base) on the VM, which takes extra CPU time and disk.", "warning",
                                  "Build it during the weights download; if the build fails, propose a replacement instance."))
            flags.append(flag("x86_only_grader", "Grading needs the x86_64 SWE-PolyBench harness; verify on the Nebius VM.", "warning"))
            flags.append(flag("contamination_note", "SWE-PolyBench maintainers note (2026-11-24) that some submissions match reference patches; public-repo history may be in training data.", "info"))
    elif src == "swt_bench":
        rows, prov = load_records(src, "test")
        rec, _, err = _get(rows, sel)
        if rec:
            native = rec["instance_id"]
            repo = {"url": f"https://github.com/{rec['repo']}.git", "commit": rec["base_commit"]}
            visible = {"prompt": {"text": rec["text"]}, "workspace": {"kind": "none"}}
            hidden = {"instance_id": native, "dataset_name": SOURCES[src]["dataset"], "gold_test_patch": rec["patch"],
                      "code_fix_patch": rec["test_patch"], "FAIL_TO_PASS": rec["FAIL_TO_PASS"], "PASS_TO_PASS": rec["PASS_TO_PASS"]}
            flags.append(flag("x86_only_grader", "Grading needs the x86_64 SWT-bench harness (images built locally by the harness); verify on the Nebius VM.", "warning"))
            flags.append(flag("field_naming", "In SWT-bench datasets `patch` is the gold TEST patch and `test_patch` is the CODE fix (reverse of SWE-bench).", "info"))
    elif src == "bfcl":
        rows, prov = load_records(src, sel["config"])
        rec, _, err = _get(rows, sel)
        if rec:
            from bfcl_eval.utils import populate_test_cases_with_predefined_functions

            native = rec["id"]
            entry = populate_test_cases_with_predefined_functions([json.loads(json.dumps(rec))])[0]
            visible = {"prompt": {"id": native}, "bfcl_entry": entry, "workspace": {"kind": "none"}}
            hidden = {"ground_truth": prov["answers"][native]["ground_truth"]}
            prov = {k: v for k, v in prov.items() if k != "answers"}
    elif src == "repotransbench":
        rows, prov = load_records(src, "Python->Java")
        rec, _, err = _get(rows, sel)
        if rec:
            native = rec["project"]
            names = repotrans_project_names()
            ci = sorted(names, key=str.casefold)
            if ci[sel["position"]] != native:
                flags.append(flag("sort_order_ambiguity",
                                  f"Codepoint order (Python sorted / LC_ALL=C ls) gives {native!r} at position {sel['position']}; "
                                  f"case-insensitive alphabetical order gives {ci[sel['position']]!r}. Using codepoint order.",
                                  "decision", "Confirm codepoint order or switch to case-insensitive order before freezing."))
            visible = {"prompt": {"project": native, "source_language": "Python", "target_language": "Java"},
                       "workspace": {"kind": "repotrans", "path": f"repotrans/{native}", "writable": True},
                       "build": {"prefetch_command": "mvn -B -q -Dmaven.repo.local=/work/.m2 -f target/pom.xml dependency:go-offline",
                                 "command": "mvn -B -o -q -Dmaven.repo.local=/work/.m2 -f target/pom.xml test",
                                 "image": "maven:3.9-eclipse-temurin-17", "timeout_s": 600}}
            hidden = {"project": native}
            prepare.append({"kind": "repotrans", "project": native, "dest": f"repotrans/{native}"})
            flags.append(flag("no_reference_translation", "RepoTransBench has no reference Java translation, so the grader can only be verified negatively (an empty translation must fail).", "warning"))
            flags.append(flag("maven_network_step", "Maven dependency download needs network; it runs as a separate dependency-only container step, and the tests then run offline.", "info"))
    else:
        raise ValueError(src)

    meta = PROMPT_BUILDERS[sub]
    entry = {"pilot_id": sel["pilot_id"], "category": sel["category"], "subtask": sub, "mode": meta["mode"],
             "source": _source_block(sel, prov, native, rec), "repository": repo,
             "prompt_builder": meta["builder"], "grader": GRADER_FOR_SUBTASK[sub], "allowed_tools": meta["tools"],
             "support_status": "supported"}
    if rec is None:
        entry["support_status"] = "blocked"
        flags.append(flag("missing_record", err or "record not found", "blocker",
                          "Choose a replacement (see manifest/issues.md); not applied automatically."))
    return {"entry": entry, "visible": visible, "hidden": hidden, "hidden_files": hidden_files,
            "flags": flags, "prepare": prepare}


def _image_exists(image: str) -> bool | None:
    """True/False if `docker manifest inspect` can tell; None if docker is unavailable."""
    import shutil as _sh

    if not _sh.which("docker"):
        return None
    try:
        p = subprocess.run(["docker", "manifest", "inspect", image], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None
    if p.returncode == 0:
        return True
    return False if ("no such manifest" in p.stderr.lower() or "not found" in p.stderr.lower() or "denied" in p.stderr.lower()) else None


def _fetch_lines(gh: str, commit: str, path: str, start: int, end: int) -> tuple[str | None, str | None]:
    cache = DATA / "raw" / "mlcq_code" / gh.replace("/", "__") / commit / path.lstrip("/")
    if not cache.exists():
        url = f"https://raw.githubusercontent.com/{gh}/{commit}/{path.lstrip('/')}"
        cache.parent.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(["curl", "-sSfL", "-o", str(cache), url], capture_output=True, text=True)
        if p.returncode != 0:
            if cache.exists():
                cache.unlink()
            return None, f"could not fetch {url}: {p.stderr.strip()[:200]}"
    lines = cache.read_text(encoding="utf-8", errors="replace").splitlines()
    if end > len(lines):
        return None, f"file has {len(lines)} lines, selection needs {start}-{end}"
    return "\n".join(lines[start - 1:end]), None


def write_case_files(pid: str, built: dict) -> str:
    """Write visible/hidden files; returns input hash (sha256 of visible.json content)."""
    atomic_write_json(CASES / pid / "visible.json", built["visible"])
    hd = HIDDEN / pid
    atomic_write_json(hd / "hidden.json", built["hidden"])
    for rel, content in built["hidden_files"].items():
        (hd / "files").mkdir(parents=True, exist_ok=True)
        (hd / "files" / rel).write_text(content, encoding="utf-8")
    return sha256_obj(built["visible"])


# -- workspace preparation (network) ---------------------------------------------

def prepare_item(item: dict, log=print) -> dict:
    kind = item["kind"]
    if kind == "git":
        dest = REPOS / item["dest"]
        if (dest / ".git").exists():
            head = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
            if head == item["commit"]:
                return {"ok": True, "cached": True, "dest": str(dest)}
            shutil.rmtree(dest)
        dest.mkdir(parents=True, exist_ok=True)
        cmds = [["git", "init", "-q"], ["git", "remote", "add", "origin", item["url"]],
                ["git", "fetch", "-q", "--depth", "1", "origin", item["commit"]],
                ["git", "-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD"]]
        for c in cmds:
            p = subprocess.run(c, cwd=dest, capture_output=True, text=True)
            if p.returncode != 0:
                return {"ok": False, "dest": str(dest), "error": f"{' '.join(c)}: {p.stderr.strip()[:300]}"}
        subprocess.run(["git", "config", "user.email", "cbench@localhost"], cwd=dest)
        subprocess.run(["git", "config", "user.name", "cbench"], cwd=dest)
        return {"ok": True, "dest": str(dest)}
    if kind == "modsum_zip":
        import zipfile

        dest = REPOS / item["dest"]
        if dest.exists() and any(dest.iterdir()):
            return {"ok": True, "cached": True, "dest": str(dest)}
        z = hf_file("lca_modsum", SOURCES["lca_modsum"]["repo_archive"])
        with zipfile.ZipFile(z) as zf:
            members = [m for m in zf.namelist() if f"/{item['repo']}/" in f"/{m}" or m.startswith(item["repo"] + "/")]
            if not members:
                return {"ok": False, "error": f"{item['repo']} not found in clean_repo.zip"}
            prefix = members[0].split(item["repo"] + "/")[0] + item["repo"] + "/"
            for m in members:
                if m.endswith("/") or not m.startswith(prefix):
                    continue
                out = dest / m[len(prefix):]
                out.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(m) as src, open(out, "wb") as f:
                    shutil.copyfileobj(src, f)
        for rel in item.get("remove", []):
            p = dest / rel
            if p.exists():
                p.unlink()
        return {"ok": True, "dest": str(dest)}
    if kind == "repotrans":
        name = item["project"]
        dest = REPOS / item["dest"]
        if dest.exists():
            shutil.rmtree(dest)
        (dest / "source").mkdir(parents=True)
        (dest / "target").mkdir(parents=True)
        noise = ("htmlcov/", ".coverage", ".pytest_cache/", "__pycache__/")
        hidden_tests: dict[str, bytes] = {}
        with tarfile.open(repotrans_archive(), "r:gz") as tf:
            for m in tf:
                if not m.isfile():
                    continue
                parts = m.name.split("/")
                if parts[:2] == ["source_projects", "Python"] and len(parts) > 3 and parts[2] == name:
                    rel = "/".join(parts[3:])
                    if any(n in rel or rel.endswith(n.rstrip("/")) for n in noise):
                        continue
                    out = dest / "source" / rel
                elif parts[:3] == ["target_projects", "Python", "Java"] and len(parts) > 4 and parts[3] == name:
                    rel = "/".join(parts[4:])
                    if "/original/" in f"/{rel}":
                        hidden_tests[rel] = tf.extractfile(m).read()
                        continue
                    out = dest / "target" / rel
                else:
                    continue
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(tf.extractfile(m).read())
        return {"ok": True, "dest": str(dest), "hidden_tests": hidden_tests}
    if kind == "docker_image":
        return {"ok": True, "deferred": "pulled on the VM by `cbench prepare-images`", "image": item["image"]}
    return {"ok": False, "error": f"unknown prepare kind {kind}"}

