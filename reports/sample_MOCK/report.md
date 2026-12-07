> **MOCK DATA — produced by the mock endpoint on synthetic fixtures. NOT measured model performance.**

# MOCK endpoint (scripted) — pilot report

Run `mock-pilot` · model revision `mock` · manifest `MOCK-fixtures-40` (mock) · generated 2026-12-06T05:16:28.105+00:00

## Headline

- **Passed 18 of 40 assigned cases** on the first valid attempt (10 still pending manual grading — counted as not passed until graded).
- Allocated time for this model: **0.01 h**, GPU-hours 0.01.
- Gross resource value **$0.01**, credits applied $0.01, net cash **$0.00**.
- Cost per successful task: gross **$0.00**, net $0.00.

> Rates still marked placeholder: gpu, boot_disk, transfer, quote_checked_at. Dollar figures are estimates until the live quote / bill is entered.

## Results by category

| Category | Assigned | Passed | Model fail | Timeout | Context limit | Unsupported | Infra | Pending | Not run |
|---|---|---|---|---|---|---|---|---|---|
| Understanding & Communication | 10 | **0** | 0 | 0 | 0 | 0 | 0 | 10 | 0 |
| Code Generation | 10 | **6** | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| Quality & Maintenance | 10 | **5** | 4 | 0 | 0 | 1 | 0 | 0 | 0 |
| Agentic Programming | 10 | **7** | 2 | 0 | 0 | 0 | 1 | 0 | 0 |
| **Total** | 40 | **18** | 10 | 0 | 0 | 1 | 1 | 10 | 0 |

Unsupported cases count as unsuccessful. Infrastructure failures keep their full cost.

## Cost by category

| Category | Direct (case time) | Shared overhead | Total | Passes | Cost per success |
|---|---|---|---|---|---|
| Agentic Programming | $0.00 | $0.00 | $0.00 | 7 | $0.00 |
| Code Generation | $0.01 | $0.00 | $0.01 | 6 | $0.00 |
| Quality & Maintenance | $0.00 | $0.00 | $0.00 | 5 | $0.00 |
| Understanding & Communication | $0.00 | $0.00 | $0.00 | 0 | undefined |

Overhead rule: overhead allocated to categories by share of case wall time. Model share of the session: model-specific hours to the model; shared hours split by model-hour share.
Session lines (USD): gpu 0.01, storage 0.00, test_host 0.00, transfer 0.00, api_judge 0.00; basis: estimated from timeline x configured rates; disk hours basis: assumed = VM allocation start.

## Where the time went

| Component | Hours |
|---|---|
| Model responses (sum of request latency) | 0.000 |
| Agent tools | 0.000 |
| Builds / test runs inside agent loops | 0.000 |
| Grading (tests, harnesses) | 0.007 |
| Runner overhead inside cases | 0.000 |
| Failed / retried attempts | 0.000 |
| Startup: VM allocated → endpoint ready | 0.000 |
| Smoke tests | 0.000 |
| Marked idle | 0.000 |
| **Unattributed** (allocated time not covered above) | 0.000 |
| **Allocated to this model** | 0.007 |

## Speed

- Time to first token: median 0.01 s, p95 0.01 s (n=109 calls)
- Request latency: median 0.01 s, p95 0.01 s (n=112)
- Generation throughput: median 40,000.0 tokens/s (n=76)
- p95 values come from small samples (10 cases per category); see the slowest cases below.

| Category | Median case wall (s) | p95 (s) | n |
|---|---|---|---|
| Understanding & Communication | 0.0 | 0.0 | 10 |
| Code Generation | 0.2 | 20.1 | 10 |
| Quality & Maintenance | 0.1 | 0.3 | 10 |
| Agentic Programming | 0.1 | 0.2 | 10 |

### Slowest cases

- **G10** 20.1 s (fail_model): 1 model calls (0.0 s); 8 output tokens; grading 20.1 s; ended by final_answer; grader: timeout
- **G01** 1.8 s (pass): 1 model calls (0.0 s); 11 output tokens; grading 1.8 s; ended by final_answer; grader: hidden tests passed
- **M07** 0.3 s (pass): 4 model calls (0.0 s); 24 output tokens; 3 tool calls (0.0 s tools, 0.0 s build/test); grading 0.2 s; ended by final_answer; grader: hidden tests passed
- **M08** 0.3 s (fail_model): 4 model calls (0.0 s); 21 output tokens; 3 tool calls (0.0 s tools, 0.0 s build/test); grading 0.2 s; ended by final_answer; grader: hidden tests failed
- **M06** 0.2 s (pass): 4 model calls (0.0 s); 24 output tokens; 3 tool calls (0.0 s tools, 0.0 s build/test); grading 0.2 s; ended by final_answer; grader: hidden tests passed

### Most expensive cases (direct GPU time)

- **G10** $0.00 (fail_model): 1 model calls (0.0 s); 8 output tokens; grading 20.1 s; ended by final_answer; grader: timeout
- **G01** $0.00 (pass): 1 model calls (0.0 s); 11 output tokens; grading 1.8 s; ended by final_answer; grader: hidden tests passed
- **M07** $0.00 (pass): 4 model calls (0.0 s); 24 output tokens; 3 tool calls (0.0 s tools, 0.0 s build/test); grading 0.2 s; ended by final_answer; grader: hidden tests passed
- **M08** $0.00 (fail_model): 4 model calls (0.0 s); 21 output tokens; 3 tool calls (0.0 s tools, 0.0 s build/test); grading 0.2 s; ended by final_answer; grader: hidden tests failed
- **A09** $0.00 (pass): 4 model calls (0.0 s); 27 output tokens; 3 tool calls (0.0 s tools, 0.0 s build/test); grading 0.2 s; ended by wrap_up_turns; grader: hidden tests passed

## Examples from the logs

**Wrong answers / reasoning errors:** 
- {'pilot_id': 'A06', 'why': 'multi_turn:instance_state_mismatch', 'answer_excerpt': ''}
- {'pilot_id': 'A08', 'why': 'multi_turn:instance_state_mismatch', 'answer_excerpt': ''}
- {'pilot_id': 'G07', 'why': 'hidden tests failed', 'answer_excerpt': '```python def add(a, b):     return a - b ```'}
- {'pilot_id': 'G08', 'why': 'hidden tests failed', 'answer_excerpt': '```python def add(a, b):     return a - b ```'}

**Invalid tool use:** none observed.

**Timeouts, context limits and loops:** 
- {'pilot_id': 'M10', 'termination': 'loop_detected', 'status': 'fail_model'}

**Test failures:** 
- {'pilot_id': 'G07', 'tests': '0/1', 'why': 'hidden tests failed'}
- {'pilot_id': 'G08', 'tests': '0/1', 'why': 'hidden tests failed'}
- {'pilot_id': 'G09', 'tests': '0/1', 'why': 'hidden tests failed'}
- {'pilot_id': 'G10', 'tests': '0/1', 'why': 'timeout'}

**Successful recovery:** none observed.

## Usage

- Model calls 110, agent turns 110, tool calls 69 (errors 0, invalid 0), file edits 5, builds/test runs 0.
- Tokens: input {'partial_sum': 28874, 'cases_reporting': 38}, output {'partial_sum': 1077, 'cases_reporting': 38}, reasoning unavailable (no reasoning output observed), cached prompt unavailable.
- Responses cut at the output limit: 0. Infrastructure retries: 3.

## Model loading and storage

| Phase | Hours | GPU cost |
|---|---|---|
| Weights download | n/a | unavailable |
| vLLM start to endpoint ready (image start, weight load, KV-cache allocation, graph capture) | 0.000 | $0.00 |
| Smoke tests | 0.000 | $0.00 |
| Grader verification | n/a | unavailable |

Storage usage: unavailable (no storage snapshots recorded (cbench storage-snapshot)).

## GPU and caching

- GPU: unavailable — no GPU samples recorded
- Prefix cache: hit rate 0.3333 (hits 9625.0, queries 28874.0).
- Telemetry status: [{'gpu_telemetry': 'unavailable', 'reason': 'nvidia-smi not found on this host'}, {'vllm_metrics': 'sampling', 'interval_s': 1, 'missing_metrics': ['queue_time_sum', 'queue_time_count', 'ttft_sum', 'ttft_count', 'gen_tokens', 'prompt_tokens']}]

## Projection: this model on the 432-case main benchmark

Measured per-case wall time (all attempts) by category × main-benchmark case counts, concurrency 1, plus idle fraction and one startup. Disk is charged for the same hours.

| Category | Cases | Scaled hours (low / base / high) |
|---|---|---|
| Understanding & Communication | 150 | 0.0 / 0.0 / 0.0 |
| Code Generation | 154 | 0.0 / 0.1 / 0.5 |
| Quality & Maintenance | 98 | 0.0 / 0.0 / 0.0 |
| Agentic Programming | 30 | 0.0 / 0.0 / 0.0 |

Total including startup/idle overhead once: **0.3 / 0.5 / 1.3 h**, cost **$0.22 / $0.43 / $1.09** at $0.79/GPU-hour, concurrency 1.

- Workload source: MOCK (not measured) (run mock-pilot).
- Pilot has 10 cases per category; per-case means carry wide uncertainty, bracketed as low/base/high.
- Main-benchmark dataset breakdown is unknown, so each category scales by the pilot's category mix.
- 66 fresh cases have no pilot proxy beyond their category mean.
- Agentic: translation share low/base/high = 0.0/0.2/0.5 (assumption).
- Startup 0.4 h and idle fraction 0.08 (base) are assumptions.
- GPU rate 0.79/h is a PLACEHOLDER until the live Nebius quote is entered.

## Budget

- Pilot target $20.00; gross spent so far $0.01; **remaining $19.99** (credits balance before the pilot $25.00).
- Devstral forecast: run `cbench forecast-devstral` (saved with a timestamp before any Devstral launch).

## Pending manual grades (provisional automatic scores)

10 cases need a human grade. Automatic keyword/location pre-scores, PROVISIONAL and not counted as passes above: **7/10 would pass**. Overall pass count including these provisional results: 25/40 (provisional).

| Case | Kind | Provisional score | Provisional pass |
|---|---|---|---|
| U01 | rubric (keywords, rubric approved) | 1.0 | yes |
| U02 | rubric (keywords, rubric approved) | 1.0 | yes |
| U03 | rubric (keywords, rubric approved) | 0.0 | no |
| U04 | rubric (keywords, rubric approved) | 1.0 | yes |
| U05 | rubric (keywords, rubric approved) | 1.0 | yes |
| U06 | rubric (keywords, rubric approved) | 0.0 | no |
| U07 | rubric (keywords, rubric approved) | 1.0 | yes |
| U08 | rubric (keywords, rubric approved) | 1.0 | yes |
| U09 | rubric (keywords, rubric approved) | 0.0 | no |
| U10 | rubric (keywords, rubric approved) | 1.0 | yes |

Confirm with `cbench grade-manual --run-dir <run> --list` (blinded packets, no GPU needed), then regenerate this report.

