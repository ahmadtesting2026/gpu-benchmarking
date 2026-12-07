# Pilot readiness

Generated 2026-12-07T03:26:18.800+00:00. Manifest `manifest/pilot_manifest.frozen.json` — **final** (`bc53fa0eb682`), 0 open items.

The four columns are separate kinds of evidence. A mock test is not a real run, and a resolved dataset is not a verified grader.

- Mock-tested with the real grader: 22/40 (other cases: pipeline only)
- Dataset resolved: 40/40
- Reference grader verified: 26/40
- Real GPU run: **40/40**

## Per case

| ID | Category | Dataset | Grader | Mock-tested | Dataset resolved | Reference grader verified | Real GPU run |
|---|---|---|---|---|---|---|---|
| U01 | Understanding & Communication | swe_qa_pro | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: fail_model, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pending_manual |
| U02 | Understanding & Communication | swe_qa_pro | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pending_manual |
| U03 | Understanding & Communication | swe_qa_pro | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: pass, qwen3.5-9b: fail_model, qwen3.5-9b: pass, qwen3.5-9b: pending_manual |
| U04 | Understanding & Communication | swe_qa_pro | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pending_manual |
| U05 | Understanding & Communication | lca_cmg | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pending_manual |
| U06 | Understanding & Communication | lca_cmg | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pending_manual |
| U07 | Understanding & Communication | lca_cmg | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pending_manual |
| U08 | Understanding & Communication | lca_modsum | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: pending_manual |
| U09 | Understanding & Communication | lca_modsum | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: context_limit, qwen3.5-9b: context_limit, qwen3.5-9b: context_limit, qwen3.5-9b: context_limit |
| U10 | Understanding & Communication | lca_modsum | rubric_v1 | yes (grader rubric_v1 on synthetic input) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: context_limit, qwen3.5-9b: context_limit, qwen3.5-9b: fail_model, qwen3.5-9b: pending_manual |
| G01 | Code Generation | bigcodebench | bigcodebench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pass |
| G02 | Code Generation | bigcodebench | bigcodebench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| G03 | Code Generation | bigcodebench | bigcodebench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass, qwen3.5-9b: pass |
| G04 | Code Generation | safim | safim_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| G05 | Code Generation | safim | safim_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| G06 | Code Generation | safim | safim_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| G07 | Code Generation | safim | safim_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| G08 | Code Generation | safim | safim_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass |
| G09 | Code Generation | gitchameleon | gitchameleon_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| G10 | Code Generation | gitchameleon | gitchameleon_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| M01 | Quality & Maintenance | mlcq | mlcq_v1 | yes (grader mlcq_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: fail_model, qwen3.5-9b: pass |
| M02 | Quality & Maintenance | mlcq | mlcq_v1 | yes (grader mlcq_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass |
| M03 | Quality & Maintenance | mlcq | mlcq_v1 | yes (grader mlcq_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass |
| M04 | Quality & Maintenance | mlcq | mlcq_v1 | yes (grader mlcq_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| M05 | Quality & Maintenance | swe_prbench | prbench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| M06 | Quality & Maintenance | swe_prbench | prbench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | automatic part only — final grade is human [arm64] | devstral-small-2: pass, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| M07 | Quality & Maintenance | swe_polybench | polybench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [x86_64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| M08 | Quality & Maintenance | swe_polybench | polybench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [x86_64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| M09 | Quality & Maintenance | swt_bench | swtbench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [x86_64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| M10 | Quality & Maintenance | swt_bench | swtbench_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | yes [x86_64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| A01 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| A02 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: pass, qwen3.5-9b: pass |
| A03 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: pass |
| A04 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| A05 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass |
| A06 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |
| A07 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: pass, qwen3.5-9b: pass, qwen3.5-9b: pass |
| A08 | Agentic Programming | bfcl | bfcl_v1 | yes (grader bfcl_v1 on synthetic input) | yes | yes [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: pass |
| A09 | Agentic Programming | repotransbench | repotrans_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | partial — negative check only (no reference exists) [arm64] | devstral-small-2: fail_model, qwen3.5-9b: context_limit, qwen3.5-9b: fail_model |
| A10 | Agentic Programming | repotransbench | repotrans_v1 | pipeline only (runner/agent/store on synthetic case; this grader not in the mock set) | yes | partial — negative check only (no reference exists) [arm64] | devstral-small-2: fail_model, qwen3.5-9b: fail_model, qwen3.5-9b: fail_model |

## Blockers and decisions (by pilot ID)

- **A10** [decision] `sort_order_ambiguity`: Codepoint order (Python sorted / LC_ALL=C ls) gives 'AndrewRPorter_yahoo-historical' at position 1; case-insensitive alphabetical order gives 'aadhithya_rajiniPP'. Using codepoint order. — proposed: Confirm codepoint order or switch to case-insensitive order before freezing.

Open freeze items:


## Disk estimate (VM boot disk)

| Item | GB | Basis |
|---|---|---|
| weights Qwen3.5-9B | 19.3 | HF file sizes at pinned revision |
| weights Devstral Small 2 (24B Instruct 2512) | 25.8 | HF file sizes at pinned revision |
| vLLM image (v0.34.0, amd64) | 20.0 | assumption: CUDA vLLM images are 8-10 GB compressed, ~20 GB on disk (registry manifest not readable from the Mac) |
| grader images: gcc, maven, BigCodeBench, 2x GitChameleon, python | 8.0 | measured on the Mac (arm64 sizes: 1.9+0.8+0.8+2.0+2.0+0.4 GB); x86 similar |
| SWE-PolyBench (2) + SWT-bench (2): base/env/instance images and build cache | 25.0 | assumption: local builds, 4-8 GB each plus shared layers; the most uncertain line |
| main Python env incl. torch + CUDA libs (bfcl-eval -> sentence-transformers -> torch) | 8.0 | assumption: Mac env is 1.2 GB but Linux locks add torch 2.15 + ~15 nvidia-* packages |
| harness venvs (SWE-PolyBench, swt-bench) + checkouts + pip/uv cache | 8.0 | assumption |
| datasets + repos (re-downloaded on VM) | 1.7 | measured on the Mac (du data/hf_cache, raw, repos) |
| Maven repo, results, workspaces, telemetry | 5.0 | assumption |
| OS image + Docker/NVIDIA stack | 25.0 | assumption for the Ubuntu 24.04 NVIDIA GPU image |
| Docker layer extraction / pull temporary space | 10.0 | assumption |

Total ≈ **155.8 GB**; recommended disk **250 GiB**. Recommended size keeps ≥40% headroom (Docker layer extraction needs temporary space).

## Qwen launch (after the runbook's pre-flight steps; GPU stays stopped until you start it)

```
[Mac] ssh -L 8000:127.0.0.1:8000 ubuntu@<VM_IP>          # tunnel for monitoring only
[VM]  cd ~/gpu-benchmarking && tmux new -s pilot
[VM]  ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml --check     # prints the docker command, verifies digest
[VM]  ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml             # starts vLLM on 127.0.0.1:8000
[VM]  .venv/bin/cbench smoke --model qwen3.5-9b
[VM]  ops/scripts/run_pilot.sh qwen3.5-9b                                 # scored run, resumable
```

Full sequence: `ops/RUNBOOK.md`.
