# Grading

One scored attempt per case. A grader sees the model's final output or workspace plus `data/hidden/<id>/`. The model never sees anything under `data/hidden/`.

| Cases | Grader | Pass rule | Verified how |
|---|---|---|---|
| U01–U10 | `rubric_v1` | Blinded human review against `rubrics/U*.yaml`. Score = weighted required items − 0.1 × unsupported claims (max 3 claims counted). Pass if score ≥ threshold (0.6, fixed before scoring). A keyword pre-score is reported as PROVISIONAL until the human grade is recorded. | Reference pre-scores high and an empty answer scores 0 (`auto_part_verified`). The final grade is human. |
| G01–G03 | `bigcodebench_v1` | Official BigCodeBench `sanitize` then `untrusted_check` (pinned commit), run with `--network none`. | Canonical solution passes; `raise NotImplementedError` fails |
| G04–G08 | `safim_v1` | SAFIM `evaluate.py` logic. Execution cases: ExecEval via the official `exec_utils` when available, else compile and run against the unit tests (`gcc:13`). API case: syntax match (verbatim port). | Ground truth passes on the execution path; an empty or wrong body fails |
| G09–G10 | `gitchameleon_v1` | The problem's pytest passes in a per-problem image pinned to library==version | Reference solution passes; a stub fails |
| M01–M04 | `mlcq_v1` | Smell-presence agreement. Pass if the answer says the smell is present when the aggregated label (lower median of reviewer severities) is minor or higher, and says absent when the label is none. | Label passes; the opposite label fails |
| M05–M06 | `prbench_v1` | Human confirms which annotated reviewer issues the model's comments identify (blinded packet). A ±10-line location pre-match pre-fills candidates. Pass if at least one annotated issue is confirmed; recall is reported. Adaptation: the official scorer is an LLM judge, and no paid judge is used. | The human comments themselves pre-match 100%; an empty review fails |
| M07–M08 | `polybench_v1` | Official SWE-PolyBench harness: FAIL_TO_PASS and PASS_TO_PASS tests on the model's diff | Gold patch resolves; no change fails (x86 VM) |
| M09–M10 | `swtbench_v1` | Official SWT-bench harness on the generated test patch (`--patch_types custom`) | Gold tests resolve; "no tests" fails (x86 VM) |
| A01–A08 | `bfcl_v1` | Official bfcl-eval `multi_turn_checker` (state and execution-response match per turn) | Ground-truth calls pass; empty turns fail |
| A09–A10 | `repotrans_v1` | Model edits a Java skeleton. The hidden original tests are added, then `mvn -o test` must pass with no network. Dependencies are fetched in a separate step that runs no model code. | No reference translation exists, so only the negative check runs (the untouched skeleton fails) |

Statuses: `pass`, `fail_model`, `timeout`, `context_limit`, `unsupported` (counts as a failure), `infra_failure` (not the model's fault; cost kept), `pending_manual`, `budget_cutoff`, `not_run`.
