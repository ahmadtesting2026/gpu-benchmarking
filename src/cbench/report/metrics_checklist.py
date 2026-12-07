"""The metrics checklist (the user's list, verbatim names). Every name must have its own row in the metrics catalog;
tests/test_metrics_catalog.py fails if one is missing."""

CHECKLIST: list[tuple[str, list[str]]] = [
    ("1. Model quality and task success", [
        "Cases assigned", "Cases attempted", "Cases passed", "Cases failed", "Pass rate", "Pass rate by category",
        "First-valid-attempt pass rate", "Test pass rate", "Rubric score", "Correctness score", "Completeness score",
        "Unsupported claims", "Regression failures", "Quality improvement"]),
    ("2. Code generation", [
        "Functional correctness", "Unit tests passed", "Unit tests failed", "Test coverage", "Syntax errors", "Runtime errors",
        "Compilation/build success", "API correctness", "Dependency correctness", "Patch success rate", "Patch validity",
        "Requirements coverage"]),
    ("3. Understanding and communication", [
        "Factual accuracy", "Required facts coverage", "Summary completeness", "Hallucination rate", "Technical correctness",
        "Context understanding", "Commit message accuracy", "Documentation quality", "Instruction adherence",
        "Human evaluation score"]),
    ("4. Quality and maintenance", [
        "Bug identification accuracy", "Bug detection precision", "Bug detection recall", "Code smell detection",
        "Severity classification accuracy", "Issue identification recall", "Issue location accuracy", "Fix success rate",
        "Regression test pass rate", "Maintainability score", "False positive rate"]),
    ("5. Agentic programming and tool use", [
        "Task completion rate", "Tool call count", "Successful tool calls", "Failed tool calls", "Tool call accuracy",
        "Argument accuracy", "Invalid tool calls", "Multi-turn success rate", "Agent turns", "Task recovery rate",
        "Agent loop failures", "File edits", "Build attempts", "Test execution count", "Final state correctness"]),
    ("6. Speed and latency", [
        "Time to first token (TTFT)", "Request latency", "Median latency (p50)", "p95 latency", "p99 latency",
        "Average latency", "Maximum latency", "Model generation time", "Task wall-clock time", "Category completion time",
        "Total benchmark runtime", "Queue delay", "Tool execution time", "Test/build execution time", "Startup time",
        "Endpoint readiness time", "Warm restart time"]),
    ("7. Token usage and throughput", [
        "Input tokens", "Output tokens", "Reasoning tokens", "Total tokens", "Tokens per second",
        "Average input tokens per task", "Average output tokens per task", "Maximum context usage", "Context utilization",
        "Model calls per task", "Tokens per successful task", "Tokens per category"]),
    ("8. GPU and infrastructure", [
        "GPU utilization", "GPU memory utilization", "Peak GPU memory", "GPU temperature", "GPU power consumption",
        "GPU utilization over time", "KV-cache utilization", "KV-cache memory", "Prefix-cache hits", "Prefix-cache queries",
        "GPU count", "GPU-hours", "Disk usage", "System RAM usage", "CPU utilization"]),
    ("9. Reliability and failure", [
        "Model failure rate", "Infrastructure failure rate", "Timeout rate", "Malformed response rate",
        "Invalid tool call rate", "Retry count", "Interrupted cases", "Resume success rate", "Duplicate scoring count",
        "Unsupported task count", "Budget cutoff count", "Endpoint availability", "Smoke test success"]),
    ("10. Hosting and infrastructure cost", [
        "GPU hourly rate", "GPU allocation time", "GPU-hours", "GPU hosting cost", "VM startup cost", "Idle cost",
        "Model loading cost", "Storage cost", "Dataset transfer cost", "Separate test-host cost", "API/judge cost",
        "Retry cost", "Gross infrastructure cost", "Credits applied", "Net cash spend", "Cost per successful task"]),
    ("11. Benchmark execution and operations", [
        "Run ID", "Model revision", "Dataset revision", "Configuration version", "GPU type", "Precision", "Concurrency",
        "Case execution order", "Benchmark start time", "Benchmark completion time", "Total elapsed time", "Scored cases",
        "Pending manual grades", "Manifest verification", "Grader verification status"]),
]
TOTAL = sum(len(v) for _, v in CHECKLIST)
