"""Pinned public sources for the pilot and record loaders.

Every source is pinned to an immutable revision (HF dataset commit, Zenodo record version,
release asset SHA-256, or PyPI wheel version). Loaders return records in original
published order, so zero-based positions refer to that order.
"""
from __future__ import annotations

import csv
import gzip
import json
import subprocess
from functools import lru_cache
from pathlib import Path

from ..util import REPO_ROOT, sha256_file

DATA = REPO_ROOT / "data"
HF_CACHE = DATA / "hf_cache"

SOURCES: dict[str, dict] = {
    "swe_qa_pro": {
        "dataset": "TIGER-Lab/SWE-QA-Pro-Bench", "kind": "hf", "revision": "596892dac60b6f500f01a7dc2becb9f66593b7b7",
        "files": {"test": "data/test.jsonl"}, "format": "jsonl",
        "url": "https://huggingface.co/datasets/TIGER-Lab/SWE-QA-Pro-Bench"},
    "lca_cmg": {
        "dataset": "JetBrains-Research/lca-commit-message-generation", "kind": "hf",
        "revision": "7079c26e313f8376249f2b0368bef9830494f055",
        "files": {"default/test": "commitchronicle-py-long/test-00000-of-00001-c91b0bca349ab4a3.parquet"},
        "format": "parquet", "url": "https://huggingface.co/datasets/JetBrains-Research/lca-commit-message-generation"},
    "lca_modsum": {
        "dataset": "JetBrains-Research/lca-module-summarization", "kind": "hf",
        "revision": "ac7ce1539f66c369817f524c1e19194f0873d706",
        "files": {"test": "data/test-00000-of-00001-da45e3587e8b999a.parquet"}, "format": "parquet",
        "repo_archive": "clean_repo.zip", "repo_archive_bytes": 588233774,
        "url": "https://huggingface.co/datasets/JetBrains-Research/lca-module-summarization"},
    "bigcodebench": {
        "dataset": "bigcode/bigcodebench", "kind": "hf", "revision": "b74c0d0bf70d2c0bc459be537895cca163007f1a",
        "files": {"v0.1.4": "data/v0.1.4-00000-of-00001.parquet"}, "format": "parquet",
        "url": "https://huggingface.co/datasets/bigcode/bigcodebench",
        "evaluator": "bigcode-project/bigcodebench@09dd993f46c3fbf3a799465bb96d524edcb0b199 (untrusted_check procedure)"},
    "safim": {
        "dataset": "gonglinyuan/safim", "kind": "hf", "revision": "be132cc15372e90b6f03a608e77f2d940e384edb",
        "files": {"block_v2/test": "block_completion_v2.jsonl.gz", "control_fixed/test": "control_completion_fixed.jsonl.gz",
                  "api/test": "api_completion.jsonl.gz"}, "format": "jsonl.gz",
        "url": "https://huggingface.co/datasets/gonglinyuan/safim",
        "evaluator": "gonglinyuan/safim@95432865d458d86458cfaff05fc8e6893dd20ff1 evaluate.py"},
    "gitchameleon": {
        "dataset": "cabbage972/GitChameleon-2.0", "kind": "hf", "revision": "799a6a33e572a07a8985914e7251f5dea54b0ac4",
        "files": {"problems/train": "dataset.jsonl", "solutions/train": "ground_truth_solutions.jsonl"}, "format": "jsonl",
        "hidden_test_pattern": "hidden_tests/test_sample_{example_id}.py",
        "url": "https://huggingface.co/datasets/cabbage972/GitChameleon-2.0"},
    "mlcq": {
        "dataset": "MLCQ: Industry-relevant code smell data set (Zenodo)", "kind": "zenodo", "record": "3666840",
        "version": "1.1", "doi": "10.5281/zenodo.3666840", "file": "MLCQCodeSmellSamples.csv",
        "md5": "9019beae88089838d2d13dc12e69241b",
        "download": "https://zenodo.org/api/records/3666840/files/MLCQCodeSmellSamples.csv/content",
        "url": "https://zenodo.org/records/3666840"},
    "swe_prbench": {
        "dataset": "foundry-ai/swe-prbench", "kind": "hf", "revision": "b87f5797aef3ed2c3153bb1304ea4d801d36ba6e",
        "files": {"prs": "dataset/prs.jsonl"}, "format": "jsonl",
        "annotation_pattern": "dataset/annotations/{task_id}_human.json",
        "url": "https://huggingface.co/datasets/foundry-ai/swe-prbench"},
    "swe_polybench": {
        "dataset": "AmazonScience/SWE-PolyBench", "kind": "hf", "revision": "d56445f9940eae4e9d2974ec66820c2f1d7754e6",
        "files": {"test": "test.csv"}, "format": "csv", "url": "https://huggingface.co/datasets/AmazonScience/SWE-PolyBench",
        "evaluator": "amazon-science/SWE-PolyBench@87ffc60c120693683954d5cb45406b260c33de11",
        "image_pattern": "ghcr.io/timesler/swe-polybench.eval.x86_64.{instance_id}:v1.1"},
    "swt_bench": {
        "dataset": "eth-sri/SWT-bench_Verified_bm25_27k_zsp", "kind": "hf",
        "revision": "70675e4c5e43093a3e5e60cf6128f9757471ab40",
        "files": {"test": "data/test-00000-of-00001.parquet"}, "format": "parquet",
        "url": "https://huggingface.co/datasets/eth-sri/SWT-bench_Verified_bm25_27k_zsp",
        "evaluator": "logic-star-ai/swt-bench@be12d4c8e7a5315a6bd60b0cad72736e96a4af3e"},
    "bfcl": {
        "dataset": "BFCL v4 multi-turn (bundled in bfcl-eval wheel)", "kind": "pypi", "package": "bfcl-eval",
        "version": "2026.3.23", "url": "https://github.com/ShishirPatil/gorilla/tree/main/berkeley-function-call-leaderboard",
        "evaluator": "bfcl-eval==2026.3.23 multi_turn_checker (same wheel as the data)"},
    "repotransbench": {
        "dataset": "RepoTransBench v1.0 release (projects.tar.gz)", "kind": "release",
        "download": "https://github.com/DeepSoftwareAnalytics/RepoTransBench/releases/download/v1.0/projects.tar.gz",
        "sha256": "b0d1e0e2e8d1d49fd693e0119068f2fd69e978fe6bf362c3d0a97dc794e25675", "bytes": 393013151,
        "tag_commit": "7c096b0c89699266144953bfbf3770cc7ca2fc61",
        "url": "https://github.com/DeepSoftwareAnalytics/RepoTransBench/releases/tag/v1.0"},
}


def hf_file(source: str, path: str) -> Path:
    from huggingface_hub import hf_hub_download

    s = SOURCES[source]
    return Path(hf_hub_download(s["dataset"], path, repo_type="dataset", revision=s["revision"], cache_dir=str(HF_CACHE)))


def _read(path: Path, fmt: str) -> list[dict]:
    if fmt == "jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if fmt == "jsonl.gz":
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    if fmt == "parquet":
        import pyarrow.parquet as pq

        return pq.read_table(path).to_pylist()
    if fmt == "csv":
        csv.field_size_limit(10**9)
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    raise ValueError(fmt)


@lru_cache(maxsize=32)
def load_records(source: str, key: str) -> tuple[list[dict], dict]:
    """Return (records in published order, provenance)."""
    s = SOURCES[source]
    if s["kind"] == "hf":
        path = hf_file(source, s["files"][key])
        return _read(path, s["format"]), {"file": s["files"][key], "file_sha256": sha256_file(path)}
    if source == "mlcq":
        path = DATA / "raw" / "mlcq" / s["file"]
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["curl", "-sSfL", "-o", str(path), s["download"]], check=True)
        md5 = _md5(path)
        if md5 != s["md5"]:
            raise ValueError(f"MLCQ CSV md5 {md5} != pinned {s['md5']}")
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f, delimiter=";")), {"file": s["file"], "md5": md5, "file_sha256": sha256_file(path)}
    if source == "bfcl":
        import bfcl_eval

        base = Path(bfcl_eval.__file__).parent / "data"
        q = base / f"BFCL_v4_{key}.json"
        a = base / "possible_answer" / f"BFCL_v4_{key}.json"
        rows = _read(q, "jsonl")
        return rows, {"file": q.name, "file_sha256": sha256_file(q), "answers_file_sha256": sha256_file(a),
                      "answers": {r["id"]: r for r in _read(a, "jsonl")}}
    if source == "repotransbench":
        names = repotrans_project_names()
        return [{"project": n} for n in names], {"file": "projects.tar.gz", "listing": "target_projects/Python/Java/*",
                                                 "sort": "Python sorted() on directory names (codepoint order)"}
    raise ValueError(source)


def _md5(path: Path) -> str:
    import hashlib

    h = hashlib.md5()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def repotrans_archive() -> Path:
    s = SOURCES["repotransbench"]
    p = DATA / "raw" / "repotrans" / "projects.tar.gz"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["curl", "-sSfL", "-o", str(p), s["download"]], check=True)
    digest = sha256_file(p)
    if digest != s["sha256"]:
        raise ValueError(f"RepoTransBench archive sha256 {digest} != pinned {s['sha256']}")
    return p


@lru_cache(maxsize=1)
def repotrans_project_names() -> list[str]:
    import tarfile

    names = set()
    with tarfile.open(repotrans_archive(), "r:gz") as tf:
        for m in tf:
            parts = m.name.split("/")
            if len(parts) >= 4 and parts[0] == "target_projects" and parts[1] == "Python" and parts[2] == "Java" and parts[3]:
                names.add(parts[3])
    return sorted(names)
