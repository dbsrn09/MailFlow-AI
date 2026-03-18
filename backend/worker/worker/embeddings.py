from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Any

import requests


def embedding_dim() -> int:
    try:
        return int(os.environ.get("EMBEDDING_DIM", "1536"))
    except Exception:
        return 1536


def _mock_embedding(text: str) -> list[float]:
    dim = embedding_dim()
    h = hashlib.sha256((text or "").encode("utf-8")).digest()
    out: list[float] = []
    i = 0
    while len(out) < dim:
        b = h[i % len(h)]
        out.append(((b / 255.0) * 2.0) - 1.0)
        i += 1
    return out


def embed(text: str) -> tuple[str, list[float]]:
    provider = (os.environ.get("EMBEDDING_PROVIDER", "mock") or "mock").lower().strip()
    if provider == "mock":
        return "mock-embed", _mock_embedding(text)

    if provider == "openai":
        api_key = os.environ.get("OPENAI_API_KEY", "")
        model = os.environ.get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY가 설정되지 않았다")
        r = requests.post(
            "https://api.openai.com/v1/embeddings",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "input": text[:8000]},
            timeout=45,
        )
        if not r.ok:
            raise RuntimeError(f"openai embedding 호출 실패이다 status={r.status_code}")
        data: dict[str, Any] = r.json() or {}
        emb = (((data.get("data") or [])[0]) or {}).get("embedding") or []
        return model, [float(x) for x in emb]

    raise RuntimeError(f"지원하지 않는 EMBEDDING_PROVIDER이다 provider={provider}")


def vector_literal(vec: list[float]) -> str:
    return "[" + ",".join([f"{float(x):.6f}" for x in vec]) + "]"

