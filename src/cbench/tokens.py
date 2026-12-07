"""Token counting with each model's pinned tokenizer (tokenizers library, no model weights).

Counts are a close upper-bound estimate of the chat-templated prompt: message contents and
tool schemas are tokenised, plus a fixed per-message overhead for template tokens. The
check-context command reports the method used next to every number.
"""
from __future__ import annotations

import json
from functools import lru_cache

PER_MESSAGE_OVERHEAD = 8


@lru_cache(maxsize=4)
def load_tokenizer(hf_repo: str, revision: str, cache_dir: str | None = None):
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    path = hf_hub_download(hf_repo, "tokenizer.json", revision=revision, cache_dir=cache_dir)
    return Tokenizer.from_file(path)


def count_messages(tok, messages: list[dict], tools: list[dict] | None = None) -> int:
    n = 0
    for m in messages:
        content = m.get("content") or ""
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        n += len(tok.encode(content).ids) + PER_MESSAGE_OVERHEAD
        if m.get("tool_calls"):
            n += len(tok.encode(json.dumps(m["tool_calls"], ensure_ascii=False)).ids)
    if tools:
        n += len(tok.encode(json.dumps(tools, ensure_ascii=False)).ids)
    return n


def counter_for(model_cfg: dict, cache_dir: str | None = None):
    """Return count(messages, tools) using the model tokenizer, or None if unavailable offline."""
    t = model_cfg.get("tokenizer") or {}
    try:
        tok = load_tokenizer(t["hf_repo"], t["revision"], cache_dir)
    except Exception:
        return None
    return lambda messages, tools=None: count_messages(tok, messages, tools)
