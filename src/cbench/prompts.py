"""Prompt builders. Each receives ONLY the model-visible part of a case.

The builders and their version strings are recorded in the frozen manifest so any
change to a prompt is visible as a manifest change. Prompts are identical for every
model; model-specific settings (sampling, reasoning) live in configs/models/*.yaml.
"""
from __future__ import annotations

import json

PROMPT_BUILDERS: dict[str, dict] = {
    # subtask: {builder version, mode, tools}
    "repo_qa": {"builder": "repo_qa_v1", "mode": "readonly_agent", "tools": ["list_dir", "read_file", "search"]},
    "commit_message": {"builder": "commit_message_v1", "mode": "single", "tools": []},
    "module_summary": {"builder": "module_summary_v1", "mode": "readonly_agent", "tools": ["list_dir", "read_file", "search"]},
    "bigcodebench_instruct": {"builder": "bcb_instruct_v1", "mode": "single", "tools": []},
    "safim_block": {"builder": "safim_v1", "mode": "single", "tools": []},
    "safim_control": {"builder": "safim_v1", "mode": "single", "tools": []},
    "safim_api": {"builder": "safim_v1", "mode": "single", "tools": []},
    "gitchameleon": {"builder": "gitchameleon_v1", "mode": "single", "tools": []},
    "code_smell": {"builder": "code_smell_v1", "mode": "single", "tools": []},
    "pr_review": {"builder": "pr_review_v1", "mode": "single", "tools": []},
    "issue_fix": {"builder": "issue_fix_v1", "mode": "edit_agent",
                  "tools": ["list_dir", "read_file", "search", "write_file", "replace_in_file"]},
    "test_generation": {"builder": "swt_zsp_v1", "mode": "single", "tools": []},
    "bfcl_multi_turn": {"builder": "bfcl_fc_v1", "mode": "bfcl", "tools": ["<bfcl function docs>"]},
    "repo_translation": {"builder": "repo_translation_v1", "mode": "translate_agent",
                         "tools": ["list_dir", "read_file", "search", "write_file", "replace_in_file", "run_build"]},
    # synthetic fixture-only subtasks (tests / mock runs)
    "fixture_python": {"builder": "fixture_python_v1", "mode": "single", "tools": []},
    "fixture_agent": {"builder": "fixture_agent_v1", "mode": "edit_agent",
                      "tools": ["list_dir", "read_file", "write_file"]},
}

AGENT_SYSTEM = (
    "You are a careful software engineer working in a sandboxed workspace. Use the provided tools "
    "to inspect files before making claims. Tool outputs may be paged; request more when needed. "
    "When you are done, reply with your final answer as plain text and do not call any more tools."
)


def build_messages(subtask: str, v: dict) -> list[dict]:
    p = v["prompt"]
    if subtask == "repo_qa":
        return [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": (
                f"The workspace contains the repository `{p['repo']}` checked out at commit {p['commit']}.\n\n"
                f"Question: {p['question']}\n\n"
                "Investigate the code with the tools, then answer. Name the specific files, classes and "
                "functions involved, explain how they interact, and do not state anything you have not "
                "verified in the code.")},
        ]
    if subtask == "commit_message":
        return [{"role": "user", "content": (
            f"Write a git commit message for the following change to the repository `{p['repo']}`. "
            "Use a concise subject line (imperative mood, at most 72 characters), then a blank line and a "
            "short body explaining what changed and why. Output only the commit message.\n\n"
            f"```diff\n{p['diff']}\n```")}]
    if subtask == "module_summary":
        files = "\n".join(f"- {f}" for f in p["relevant_code_files"])
        return [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": (
                f"The workspace contains the repository `{p['repo']}`. Write the documentation file "
                f"`{p['docfile_name']}` (type: {p['doc_type']}). Its intent: \"{p['intent']}\".\n\n"
                f"The most relevant code is in:\n{files}\n"
                + (f"Relevant directory: {p['relevant_code_dir']}\n" if p.get("relevant_code_dir") else "")
                + "\nRead the code with the tools, then reply with the complete documentation text "
                  "(reStructuredText or Markdown). Describe only behaviour you have verified in the code.")},
        ]
    if subtask == "bigcodebench_instruct":
        # Same wrapper as BigCodeBench's chat-model instruct split.
        return [{"role": "user", "content": (
            "Please provide a self-contained Python script that solves the following problem in a "
            f"markdown code block:\n```\n{p['instruct_prompt'].strip()}\n```")}]
    if subtask.startswith("safim"):
        return [{"role": "user", "content": (
            f"{p['prompt'].rstrip()}\n\n"
            "Replace the `/* TODO: Your code here */` placeholder (or `# TODO: Your code here`). "
            "Output ONLY the code that goes in place of the placeholder, inside a single markdown code "
            "block, without repeating the surrounding code.")}]
    if subtask == "gitchameleon":
        deps = f" Additional installed packages: {p['additional_dependencies']}." if p.get("additional_dependencies") else ""
        return [{"role": "user", "content": (
            f"Environment: Python {p['python_version']} with {p['library']}=={p['version']} installed.{deps}\n"
            f"Task: {p['problem'].strip()}\n\n"
            "Complete the following code so it works with exactly this library version. Return the complete "
            f"code (including the given imports and signature) in one python code block.\n```python\n{p['starting_code']}\n```")}]
    if subtask == "code_smell":
        return [{"role": "user", "content": (
            f"Review this Java {p['code_type']} `{p['code_name']}` from {p['repository']} "
            f"(lines {p['start_line']}-{p['end_line']} of {p['path']}).\n\n"
            f"```java\n{p['code']}\n```\n\n"
            "For each of these code smells — blob, data class, feature envy, long method — rate the severity "
            "as one of none, minor, major, critical. Only rate smells that apply to this kind of code "
            "(blob and data class apply to classes; feature envy and long method apply to methods); mark "
            "the others as n/a. Reply with a JSON object only, e.g. "
            '{"blob": "none", "data class": "minor", "feature envy": "n/a", "long method": "n/a"}, '
            "followed by nothing else.")}]
    if subtask == "pr_review":
        return [{"role": "user", "content": (
            f"You are reviewing pull request #{p['pr_number']} in `{p['repo']}`: \"{p['title']}\".\n\n"
            f"PR description:\n{p['description']}\n\n"
            f"Diff:\n```diff\n{p['diff']}\n```\n\n"
            "Write the review comments a senior reviewer would leave: concrete problems, required changes, "
            "risky behaviour or scope concerns. Reply with a JSON array only; each item has keys "
            '"file", "line" (integer or null) and "comment". If nothing needs changing, reply [].')}]
    if subtask == "issue_fix":
        return [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": (
                f"The workspace contains `{p['repo']}` ({p['language']}) at commit {p['base_commit']}.\n"
                "Resolve the following issue by editing the source code. Do not modify or add tests. "
                "When finished, reply with a short summary of your change.\n\n"
                f"<issue>\n{p['problem_statement']}\n</issue>")},
        ]
    if subtask == "test_generation":
        # SWT-bench zero-shot-plus prompt text, verbatim from the dataset `text` field.
        return [{"role": "user", "content": p["text"]}]
    if subtask == "repo_translation":
        return [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": (
                f"Translate the {p['source_language']} project in `source/` into an equivalent {p['target_language']} "
                f"project in `target/`. The target already contains public JUnit 5 tests under `target/src/test/java` "
                "and `target/project_structure.txt`. Create `target/pom.xml` (Maven, Java 17, JUnit Jupiter) and the "
                "main sources under `target/src/main/java` so that the project builds and the tests pass. Hidden tests "
                "with the same package layout will also be run. Use `run_build` to compile and run the public tests. "
                "Do not edit the provided tests. Reply with a short summary when done.")},
        ]
    if subtask == "fixture_python":
        return [{"role": "user", "content": f"{p['task']}\nReturn the code in one python code block."}]
    if subtask == "fixture_agent":
        return [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": p["task"]},
        ]
    raise KeyError(f"no prompt builder for subtask {subtask}")


def prompt_preview(subtask: str, v: dict) -> str:
    return json.dumps(build_messages(subtask, v), ensure_ascii=False)
