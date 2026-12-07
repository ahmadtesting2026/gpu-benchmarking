# Pilot manifest issues and proposed replacements

Generated 2026-12-06T04:28:44.840+00:00 from `manifest/resolution_log.json`. Proposals are **not applied** until
recorded as approved in `manifest/decisions.yaml` and the manifest is re-frozen.

## U01 — repo_qa (swe_qa_pro, native id `qiboteam/qibo@2f98679c4a73#q90dbae5e4a`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 499, projected 26,691, devstral-small-2: prompt 498, projected 26,690).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## U02 — repo_qa (swe_qa_pro, native id `qiboteam/qibo@2f98679c4a73#q3111d31969`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 500, projected 26,692, devstral-small-2: prompt 499, projected 26,691).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## U03 — repo_qa (swe_qa_pro, native id `docker/docker-py@b2a18d7209f8#qcdeacab2da`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 485, projected 26,677, devstral-small-2: prompt 483, projected 26,675).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## U04 — repo_qa (swe_qa_pro, native id `pydata/xarray@82fd8320b1be#q0f539c43d5`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 503, projected 26,695, devstral-small-2: prompt 501, projected 26,693).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## U08 — module_summary (lca_modsum, native id `ynput__OpenPype/openpype/modules/ftrack/python2_vendor/ftrack-python-api/doc/example/review_session.rst`)
- **WARNING `context_adaptation`**: Benchmark ships the relevant code inline (89,420 chars, more than a 16,384-token window). Adaptation: the model reads the relevant files incrementally with read-only tools instead of receiving the whole context in one prompt. The target doc file is removed from the workspace.
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 476, projected 26,668, devstral-small-2: prompt 481, projected 26,673).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## U09 — module_summary (lca_modsum, native id `pytorch__vision/docs/source/transforms.rst`)
- **WARNING `context_adaptation`**: Benchmark ships the relevant code inline (69,399 chars, more than a 16,384-token window). Adaptation: the model reads the relevant files incrementally with read-only tools instead of receiving the whole context in one prompt. The target doc file is removed from the workspace.
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 472, projected 26,664, devstral-small-2: prompt 478, projected 26,670).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## U10 — module_summary (lca_modsum, native id `mitogen-hq__mitogen/docs/getting_started.rst`)
- **WARNING `context_adaptation`**: Benchmark ships the relevant code inline (243,142 chars, more than a 16,384-token window). Adaptation: the model reads the relevant files incrementally with read-only tools instead of receiving the whole context in one prompt. The target doc file is removed from the workspace.
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 466, projected 26,658, devstral-small-2: prompt 468, projected 26,660).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## M01 — code_smell (mlcq, native id `review:538/sample:5799022`)
- **WARNING `label_all_none`**: All 1 reviewer label(s) for this sample/smell are 'none'. A model that always answers 'no smell' passes; the four selected MLCQ rows are all 'none', so M01-M04 cannot separate a capable model from a trivial baseline.
  - Proposed action: Consider replacing some rows with positives (see issues.md proposal).

## M03 — code_smell (mlcq, native id `review:2081/sample:8579440`)
- **WARNING `label_all_none`**: All 1 reviewer label(s) for this sample/smell are 'none'. A model that always answers 'no smell' passes; the four selected MLCQ rows are all 'none', so M01-M04 cannot separate a capable model from a trivial baseline.
  - Proposed action: Consider replacing some rows with positives (see issues.md proposal).

## M05 — pr_review (swe_prbench, native id `dask__12221`)
- **WARNING `judge_adaptation`**: Official scoring uses a GPT-5.2 judge; pilot uses location pre-match + blinded human confirmation (pending_manual until graded).

## M06 — pr_review (swe_prbench, native id `prowler__9865`)
- **WARNING `judge_adaptation`**: Official scoring uses a GPT-5.2 judge; pilot uses location pre-match + blinded human confirmation (pending_manual until graded).

## M07 — issue_fix (swe_polybench, native id `google__gson-1904`)
- **WARNING `x86_only_grader`**: Grading needs the x86_64 SWE-PolyBench harness; verify on the Nebius VM.
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 760, projected 41,952, devstral-small-2: prompt 764, projected 41,956).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## M08 — issue_fix (swe_polybench, native id `sveltejs__svelte-467`)
- **WARNING `prebuilt_image_missing`**: ghcr.io/timesler/swe-polybench.eval.x86_64.sveltejs__svelte-467:v1.1 is not published on GHCR; the harness must build it from the dataset Dockerfile (FROM polybench_<lang>_base) on the VM, which takes extra CPU time and disk.
  - Proposed action: Build it during the weights download; if the build fails, propose a replacement instance.
- **WARNING `x86_only_grader`**: Grading needs the x86_64 SWE-PolyBench harness; verify on the Nebius VM.
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 977, projected 42,169, devstral-small-2: prompt 1,009, projected 42,201).
  - Proposed action: Review whether the limit is adequate; report context_limit outcomes.

## M09 — test_generation (swt_bench, native id `astropy__astropy-14309`)
- **WARNING `x86_only_grader`**: Grading needs the x86_64 SWT-bench harness (images built locally by the harness); verify on the Nebius VM.

## M10 — test_generation (swt_bench, native id `django__django-12050`)
- **WARNING `x86_only_grader`**: Grading needs the x86_64 SWT-bench harness (images built locally by the harness); verify on the Nebius VM.
- **WARNING `context_risk`**: Context check vs 40,960 tokens (qwen3.5-9b: prompt 35,191, projected 43,383, devstral-small-2: prompt 34,701, projected 42,893).
  - Proposed action: The SWT-bench bm25_27k prompt alone exceeds 16,384 tokens (and 32,768 for M10 once output is reserved). Proposal: set context_tokens=40960 for this case for every model (both models support far more; the vLLM server max_model_len is 40960). Alternative: swap in the same instance from a shorter-retrieval SWT-bench variant.

## A01 — bfcl_multi_turn (bfcl, native id `multi_turn_base_3`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 3,625, projected 16,617, devstral-small-2: prompt 3,628, projected 16,620).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A02 — bfcl_multi_turn (bfcl, native id `multi_turn_base_27`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 5,441, projected 18,433, devstral-small-2: prompt 5,450, projected 18,442).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A03 — bfcl_multi_turn (bfcl, native id `multi_turn_base_81`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 7,897, projected 20,889, devstral-small-2: prompt 7,987, projected 20,979).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A04 — bfcl_multi_turn (bfcl, native id `multi_turn_miss_param_6`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 3,630, projected 16,622, devstral-small-2: prompt 3,635, projected 16,627).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A05 — bfcl_multi_turn (bfcl, native id `multi_turn_miss_param_42`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 6,496, projected 19,488, devstral-small-2: prompt 6,492, projected 19,484).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A06 — bfcl_multi_turn (bfcl, native id `multi_turn_miss_func_8`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 6,128, projected 19,120, devstral-small-2: prompt 6,158, projected 19,150).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A07 — bfcl_multi_turn (bfcl, native id `multi_turn_miss_func_57`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 7,664, projected 20,656, devstral-small-2: prompt 7,743, projected 20,735).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A08 — bfcl_multi_turn (bfcl, native id `multi_turn_long_context_13`)
- **WARNING `context_risk`**: Context check vs 16,384 tokens (qwen3.5-9b: prompt 6,468, projected 19,460, devstral-small-2: prompt 6,500, projected 19,492).
  - Proposed action: Long-context BFCL scenarios return large tool outputs. Proposal: keep 16,384 and report any context_limit stop as a measured outcome, or raise to 32768 for A08 only.

## A09 — repo_translation (repotransbench, native id `7ossam81_EvoloPy`)
- **WARNING `no_reference_translation`**: RepoTransBench has no reference Java translation, so the grader can only be verified negatively (an empty translation must fail).
- **WARNING `context_risk`**: Context check vs 32,768 tokens (qwen3.5-9b: prompt 727, projected 86,919, devstral-small-2: prompt 727, projected 86,919).
  - Proposed action: A whole-repository translation agent loop will accumulate file contents and edits well past 16,384 tokens. Proposal: context_tokens=32768 for A09-A10 for every model. Otherwise context exhaustion will be the expected outcome, reported as context_limit.

## A10 — repo_translation (repotransbench, native id `AndrewRPorter_yahoo-historical`)
- **DECISION `sort_order_ambiguity`**: Codepoint order (Python sorted / LC_ALL=C ls) gives 'AndrewRPorter_yahoo-historical' at position 1; case-insensitive alphabetical order gives 'aadhithya_rajiniPP'. Using codepoint order.
  - Proposed action: Confirm codepoint order or switch to case-insensitive order before freezing.
- **WARNING `no_reference_translation`**: RepoTransBench has no reference Java translation, so the grader can only be verified negatively (an empty translation must fail).
- **WARNING `context_risk`**: Context check vs 32,768 tokens (qwen3.5-9b: prompt 727, projected 86,919, devstral-small-2: prompt 727, projected 86,919).
  - Proposed action: A whole-repository translation agent loop will accumulate file contents and edits well past 16,384 tokens. Proposal: context_tokens=32768 for A09-A10 for every model. Otherwise context exhaustion will be the expected outcome, reported as context_limit.

---

## Proposed replacements (not applied)

| Pilot ID | Problem | Proposal | Status |
|---|---|---|---|
| U07 | `default/test` position 203 does not exist (163 rows). The `labels` config has 858 rows, but it holds message-quality labels, not generation inputs. | default/test row 40 (`apache/libcloud` `b9747bc0…`), chosen by the deterministic rule 203 mod 163. Any unused row 0–162 except 5 and 71 works. | awaiting decision |
| M01–M04 | All four rows are `none`. A constant "no smell" answer scores 4/4, so the category result would not measure smell detection. | Keep M01 and M03 (`none`). Replace M02 with row 375 (data class, labels `minor, minor`) and M04 with row 4878 (feature envy, labels `minor, none, minor` → median `minor`). | awaiting decision |
| A10 | "Alphabetical" order is ambiguous. Codepoint order gives `AndrewRPorter_yahoo-historical`; case-insensitive order gives `aadhithya_rajiniPP`. A09 = `7ossam81_EvoloPy` under both. | Keep codepoint order (Python `sorted`, `LC_ALL=C ls`). | awaiting decision |
| M08 | No prebuilt GHCR image `swe-polybench.eval.x86_64.sveltejs__svelte-467:v1.1`. | Build from the dataset Dockerfile on the VM during the weights download. If that fails, propose the next JavaScript instance after row 193 that has a prebuilt image. | verify on VM |

## Proposed adaptations (not applied)

| Pilot IDs | Adaptation | Why |
|---|---|---|
| U08–U10 | Read-only tool exploration of the module instead of the dataset's inline `relevant_code_context` (70K–243K characters). | Inline context cannot fit in 16,384 tokens; truncating it would silently drop code. |
| M05–M06 | Location pre-match plus blinded human confirmation instead of the GPT-5.2 judge. | No paid judge in the pilot. |
| M09–M10 | `context_tokens: 40960` (server `max_model_len` 40960). | The prompt alone is ~28.6K (M09) and ~35.2K (M10) tokens, which is more than 32K plus output. |
| A09–A10 | `context_tokens: 32768`. | Whole-repo translation history exceeds 16K. |
| All agent cases | Wrap-up call: when the remaining window or turns run low, one final call without tools asks for the answer. | Uniform for all models and logged as `wrap_up`, so a long investigation still ends in a gradable answer. No context is removed. |

