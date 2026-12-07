"""GitChameleon 2.0 grader: hidden unit tests under the pinned library version.

Reference procedure: the GitChameleon 2.0 harness writes the solution to sample_<id>.py and
runs hidden_tests/test_sample_<id>.py in an environment with python_version, library==version
and additional_dependencies. Adaptation: the environment is a per-case Docker image built by
`cbench prepare-images` (network allowed only while building); tests run with no network.
"""
from __future__ import annotations

import re
import time

from . import FAIL, INFRA, PASS, GradeContext, GradeResult, extract_code, strip_reasoning

NAME = "gitchameleon_v1"


def image_name(h: dict) -> str:
    return f"cbench-gc-{h['example_id']}:{h['library']}-{h['version']}".lower()


def dockerfile(h: dict) -> str:
    deps = " ".join([f"{h['library']}=={h['version']}"] + (h.get("additional_dependencies") or "").split() + ["pytest==8.3.5"])
    return (f"FROM python:{h['python_version']}-slim\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends build-essential libspatialindex-dev libgeos-dev libgdal-dev gdal-bin gfortran libopenblas-dev && rm -rf /var/lib/apt/lists/*\n"
            f"RUN pip install --no-cache-dir {deps} && pip freeze > /pip-freeze.txt\n")


def grade(ctx: GradeContext) -> GradeResult:
    t0 = time.monotonic()
    h = ctx.hidden
    code = extract_code(strip_reasoning(ctx.attempt.get("final_text", "")))
    d = ctx.grading_dir
    (d / "tests").mkdir(parents=True, exist_ok=True)
    (d / f"sample_{h['example_id']}.py").write_text(code + "\n", encoding="utf-8")
    test_src = (ctx.hidden_path / "files" / f"test_sample_{h['example_id']}.py").read_text(encoding="utf-8")
    (d / "tests" / f"test_sample_{h['example_id']}.py").write_text(test_src, encoding="utf-8")
    image = ctx.settings.get("gitchameleon_images", {}).get(str(h["example_id"])) or image_name(h)
    r = ctx.sandbox.run(f"python -m pytest -q -p no:cacheprovider tests/test_sample_{h['example_id']}.py 2>&1",
                        d, timeout_s=300, image=image)
    out = r.stdout + r.stderr
    if r.returncode == 125 or "Unable to find image" in out:
        return GradeResult(INFRA, NAME, reason=f"grading image {image} unavailable (run cbench prepare-images)",
                           detail={"log": out[-2000:]})
    m_pass = re.search(r"(\d+) passed", out)
    m_fail = re.search(r"(\d+) failed", out)
    m_err = re.search(r"(\d+) errors?", out)
    passed = int(m_pass.group(1)) if m_pass else 0
    total = passed + (int(m_fail.group(1)) if m_fail else 0) + (int(m_err.group(1)) if m_err else 0)
    ok = r.returncode == 0 and passed > 0 and not r.timed_out
    return GradeResult(PASS if ok else FAIL, NAME, score=(passed / total) if total else 0.0, tests_passed=passed,
                       tests_total=total or None, reason="hidden tests passed" if ok else "hidden tests failed",
                       detail={"log_tail": out[-4000:], "image": image}, duration_s=time.monotonic() - t0)
