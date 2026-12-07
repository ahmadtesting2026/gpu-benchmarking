"""Configuration loading (run config + model config + CLI overrides)."""
from __future__ import annotations

import os
from pathlib import Path

from .util import REPO_ROOT, deep_merge, load_yaml


def load_run_config(path: str | Path | None = None, extra: str | Path | None = None, overrides: dict | None = None) -> dict:
    cfg = load_yaml(path or REPO_ROOT / "configs" / "run.default.yaml")
    for x in ([extra] if isinstance(extra, (str, Path)) else (extra or [])):
        cfg = deep_merge(cfg, load_yaml(x))
    if overrides:
        cfg = deep_merge(cfg, {k: v for k, v in overrides.items() if v is not None})
    return cfg


def load_model_config(path_or_id: str | Path) -> dict:
    p = Path(path_or_id)
    if not p.exists():
        p = REPO_ROOT / "configs" / "models" / f"{path_or_id}.yaml"
    m = load_yaml(p)
    m["_config_path"] = str(p)
    return m


def sampling_params(model: dict) -> tuple[dict, dict]:
    """Returns (top-level OpenAI params, extra_body) for requests."""
    s = dict(model.get("sampling") or {})
    extra = dict(s.pop("extra", {}) or {})
    extra.update((model.get("reasoning") or {}).get("request_extra") or {})
    return s, extra


def api_key(cfg: dict) -> str:
    env = (cfg.get("endpoint") or {}).get("api_key_env")
    return os.environ.get(env, "EMPTY") if env else "EMPTY"
