# Adaptations from the official procedures

Each adaptation applies identically to every model.

| Where | Official | Pilot | Why |
|---|---|---|---|
| SWE-PRBench (M05–M06) | LLM-judge scorer | Location pre-match + blinded human confirmation | No paid judge; keeps judge material away from any model |
| U01–U10 | Free-form or reference-similarity scoring | Fixed rubrics, blinded human review | Free-text answers; rubrics fixed before scoring (currently **draft**) |
| U08–U10 (module summary) | Long inline context (70K–243K chars) | Read-only workspace tools (list/read/search) | Does not fit 16K tokens; no silent truncation |
| BigCodeBench | Official `sanitize` + `untrusted_check` (default limits, calibrated) | **Same official functions** from the pinned checkout (09dd993), run in `cbench-bcb:official` (python:3.10-slim + the modules' dependencies, pinned) with `--network none` | Image is not the full official evaluate image (which installs ~100 libraries and a mutable repo HEAD); the three pilot tasks use only the standard library |
| SAFIM (G04–G08) | `evaluate.py` + ExecEval service | `syntax_match` ported verbatim (test checks equivalence against the pinned official function). Execution cases: official `exec_utils.run_test` against ExecEval **if** you build it on the VM (`ops/scripts/execeval.sh`); otherwise our own g++ -std=c++17 compile-and-run in `gcc:13` | ExecEval is an x86-only multi-GB image whose Dockerfile pulls the latest JDK (not reproducible) |
| GitChameleon | Per-problem venvs | Per-problem Docker image, library==version pinned, transitive dependencies as pip resolves them (frozen list in reports/image_provenance.json); libgdal-dev added so fiona builds where no wheel exists | Isolation, `--network none` |
| SWT-bench M09/M10 | bm25_27k zero-shot-plus prompt | Same prompt; context limit **proposed** 40,960 for all models | ~28.6K / ~35.2K tokens exceed 16,384 (pending your approval) |
| RepoTransBench A09/A10 | `mvn clean test` with network | Dependency fetch step (no model code), then `mvn -o test` with no network; context proposed 32,768 | Sandboxing; agent history growth |
| Agent loops | — | One final no-tool "wrap-up" call when the turn or context limit is nearly used; loop detection (3 identical calls) | Uniform termination; recorded per case |
| MLCQ M01–M04 | Severity labels | Smell-presence agreement on the aggregated label | Binary rule documented; replacement of all-"none" rows proposed |

## Klavis Multi-step SWE chains (AG-31, AG-32)

- **Source and pin:** https://github.com/Klavis-AI/Multi-step-SWE at commit 346719bbb9eb9afaf16ac1eda038cff87ca9f343; tasks `react-classes-to-19` (8 steps) and `turso-engine-multiversion` (15 steps). Their instructions, agent environment images, per-step verifier images and `test.sh`, time caps and workspace artifact rules are used unchanged.
- **What is ours:** the agent side. Klavis runs Harbor with agents such as Claude Code; we drive the model with our own loop (`src/cbench/chain/`) and tools (bash, read, write, replace, list, search) executed in the task container with `docker exec`. One persistent container per task; a fresh conversation per step; the workspace carries over (snapshot of `/app` with the task's exclude rules); every step is run and scored even after a failure. A step passes when its reward is exactly 1.0; the chain passes when every step does.
- **Limits:** per step, the task's agent time cap (7,200 s AG-31, 10,800 s AG-32), 250 turns, 120,000 context tokens, 16,384 output tokens per call. No history compaction. AG-32's agent container has no network (its task.toml allows only the inference endpoint, which the host-side loop uses).
- **Harness check:** before a run, `ops/scripts/chain_gold.sh` applies the task's reference solution to steps 1, 4 and 8 and an untouched baseline through our verifier path (expected 1.0 / 1.0 / 1.0 / <1.0). Passed on 2026-12-06.
- **Comparability:** results are not comparable with the Klavis leaderboard (different agent harness); the verifier is theirs.

### AG-32 reference check is cumulative and partial
AG-32's reference solutions are incremental git patches, so a step can only be checked after the earlier steps are applied. `cbench chain-gold --cumulative` applies solutions 1 to N in order in one container. The check that passed covered steps 1 to 3 (an untouched baseline scored 0.0). My first attempt (steps 1, 8, 15, non-cumulative) failed because of the wrong assumption and was not repeated for steps 4 to 15. Reports now read the checked steps from `reports/chain_gold_<ID>/chain_gold.json` instead of hard-coded text.

