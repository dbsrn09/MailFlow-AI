from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

import requests


@dataclass(frozen=True)
class LLMResult:
    model_name: str
    prompt_version: str
    output: dict[str, Any]


def _mock_result(output: dict[str, Any]) -> LLMResult:
    return LLMResult(model_name="mock-universal", prompt_version="v1", output=output)


def generate_universal(prompt: str) -> LLMResult:
    provider = os.environ.get("LLM_PROVIDER", "mock").lower().strip()
    if provider == "mock":
        raise RuntimeError("mock provider는 analysis_engine에서 직접 구성한다")

    if provider == "openai":
        api_key = os.environ.get("OPENAI_API_KEY", "")
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY가 설정되지 않았다")

        r = requests.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "input": prompt,
                "text": {"format": {"type": "json_object"}},
            },
            timeout=45,
        )
        if not r.ok:
            raise RuntimeError(f"openai 호출 실패이다 status={r.status_code}")
        data = r.json() or {}
        text = ""
        for item in data.get("output") or []:
            for c in item.get("content") or []:
                if c.get("type") == "output_text":
                    text += c.get("text") or ""
        if not text:
            raise RuntimeError("openai 응답 본문이 비어있다")
        try:
            parsed = json.loads(text)
        except Exception:
            raise RuntimeError("openai 응답 JSON 파싱 실패이다")
        return LLMResult(model_name=model, prompt_version="v1", output=parsed)

    raise RuntimeError(f"지원하지 않는 LLM_PROVIDER이다 provider={provider}")

