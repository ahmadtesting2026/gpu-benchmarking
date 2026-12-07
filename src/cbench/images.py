"""Pull/build the grader images (network allowed only here, before scoring).

Run on the Mac for the arm64-compatible graders and on the VM (x86_64) for everything.
"""
from __future__ import annotations

import platform
import subprocess
import tempfile
from pathlib import Path

from .util import load_json

BASE_IMAGES = ["python:3.12-slim", "python:3.10-slim", "gcc:13", "maven:3.9-eclipse-temurin-17"]


BCB_IMAGE = "cbench-bcb:official"
BCB_DOCKERFILE = "\n".join([
    "FROM python:3.10-slim",
    "RUN apt-get update && apt-get install -y --no-install-recommends unzip zip && rm -rf /var/lib/apt/lists/*",
    "RUN pip install --no-cache-dir numpy==1.26.4 pqdm==0.2.0 tqdm==4.70.1 tree-sitter==0.26.1 tree-sitter-python==0.25.0 "
    "termcolor==3.3.0 appdirs==1.4.4 wget==3.2 datasets==5.2.0 requests==2.34.2 tempdir==0.7.1 matplotlib==3.10.7",
    ""])


def _run(cmd: list[str], log, cwd=None, timeout=3600) -> bool:
    log("$ " + " ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=timeout)
    if p.returncode != 0:
        log("   ! " + (p.stderr or p.stdout).strip()[-600:])
    return p.returncode == 0


def prepare(cfg: dict, include_x86: bool | None = None, log=print) -> dict:
    from .graders.gitchameleon import dockerfile, image_name
    from .runner import load_manifest

    if include_x86 is None:
        include_x86 = platform.machine().lower() in ("x86_64", "amd64")
    status = {}
    for img in BASE_IMAGES:
        status[img] = _run(["docker", "pull", "-q", img], log)
    # BigCodeBench's official evaluation image ships CLI tools some tasks shell out to (e.g. unzip).
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "Dockerfile").write_text(BCB_DOCKERFILE)
        status[BCB_IMAGE] = _run(["docker", "build", "-q", "-t", BCB_IMAGE, d], log, timeout=1800)
    manifest = load_manifest(cfg["manifest"])
    for c in manifest["cases"]:
        if c.get("support_status") == "blocked":
            continue
        pid = c["pilot_id"]
        if c.get("grader") == "gitchameleon_v1":
            h = load_json(Path(cfg["hidden_dir"]) / pid / "hidden.json")
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "Dockerfile").write_text(dockerfile(h))
                status[image_name(h)] = _run(["docker", "build", "-q", "-t", image_name(h), d], log, timeout=3600)
        if c.get("grader") == "polybench_v1" and include_x86:
            h = load_json(Path(cfg["hidden_dir"]) / pid / "hidden.json")
            img = f"ghcr.io/timesler/swe-polybench.eval.x86_64.{h['instance_id']}:v1.1"
            ok = _run(["docker", "pull", "-q", img], log)
            status[img] = ok if ok else "not published: harness builds it from the dataset Dockerfile"
    _record_provenance(status)
    return status


def _record_provenance(status: dict) -> None:
    """Image IDs/digests and installed packages for every image used in grading, so the grading
    environment of a run can be reproduced or at least compared (reports/image_provenance.json)."""
    import subprocess

    from .util import REPO_ROOT, atomic_write_json, now_iso

    prov = {"generated_at": now_iso(), "host_machine": platform.machine(), "images": {}}
    for img, ok in status.items():
        if ok is not True:
            prov["images"][img] = {"available": False, "status": ok}
            continue
        q = subprocess.run(["docker", "image", "inspect", img, "--format", "{{.Id}} {{join .RepoDigests \",\"}}"],
                           capture_output=True, text=True)
        iid, _, digests = q.stdout.strip().partition(" ")
        rec = {"available": True, "image_id": iid, "repo_digests": [x for x in digests.split(",") if x]}
        if img.startswith("cbench-gc-"):
            f = subprocess.run(["docker", "run", "--rm", "--network", "none", img, "cat", "/pip-freeze.txt"],
                               capture_output=True, text=True)
            rec["pip_freeze"] = f.stdout.split() if f.returncode == 0 else None
        prov["images"][img] = rec
    atomic_write_json(REPO_ROOT / "reports" / "image_provenance.json", prov)
