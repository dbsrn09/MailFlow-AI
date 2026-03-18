from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..core.celery import get_celery
from ..services import billing, cache, storage, text

router = APIRouter(prefix="/v1", tags=["analysis"])


class AnalyzeRequest(BaseModel):
    user_key: str = Field(min_length=1, max_length=128)
    provider_message_id: str = Field(min_length=1, max_length=255)
    provider: str = Field(default="gmail", max_length=64)
    thread_id: str = Field(default="", max_length=255)
    from_email: str = Field(default="")
    to_emails: list[str] = Field(default_factory=list)
    cc_emails: list[str] = Field(default_factory=list)
    subject: str = Field(default="")
    sent_at: datetime | None = None
    raw_headers: dict[str, Any] = Field(default_factory=dict)
    raw_body: str = Field(default="")


class AnalyzeResponse(BaseModel):
    message_id: int
    analysis_id: int | None
    task_id: str | None = None
    queued: bool = False
    industry: str = ""
    intent: str = ""
    confidence: float = 0.0
    status: str = ""
    extracted_data: dict[str, Any] = Field(default_factory=dict)
    validation_errors: list[dict[str, str]] = Field(default_factory=list)
    billing: dict[str, Any]
    cache_hit: bool
    dropped: bool = False


def _estimate_tokens(text_in: str) -> int:
    return max(1, len(text_in) // 4)


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    clean = text.clean_text(req.raw_body)
    if not text.looks_like_business_email(req.subject, clean):
        message_id = storage.upsert_email_message(
            provider=req.provider,
            provider_message_id=req.provider_message_id,
            thread_id=req.thread_id,
            from_email=req.from_email,
            to_emails=req.to_emails,
            cc_emails=req.cc_emails,
            subject=req.subject,
            sent_at=req.sent_at,
            raw_headers=req.raw_headers,
            raw_body=req.raw_body,
        )
        billing.log_usage(
            user_key=req.user_key,
            message_id=message_id,
            event_type="dropped",
            model_tier="none",
            tokens_in=0,
            tokens_out=0,
            cost_usd_micros=0,
        )
        return AnalyzeResponse(
            message_id=message_id,
            analysis_id=None,
            task_id=None,
            queued=False,
            industry="",
            intent="",
            confidence=0.0,
            status="DROPPED",
            extracted_data={},
            validation_errors=[],
            billing={"plan": "FREE", "quota": {}, "usage": {}},
            cache_hit=False,
            dropped=True,
        )

    predicted_tokens = _estimate_tokens(clean[:4000])
    try:
        plan, quota, usage = billing.assert_within_quota(req.user_key, predicted_tokens=predicted_tokens)
    except PermissionError as e:
        raise HTTPException(status_code=402, detail=str(e))

    message_id = storage.upsert_email_message(
        provider=req.provider,
        provider_message_id=req.provider_message_id,
        thread_id=req.thread_id,
        from_email=req.from_email,
        to_emails=req.to_emails,
        cc_emails=req.cc_emails,
        subject=req.subject,
        sent_at=req.sent_at,
        raw_headers=req.raw_headers,
        raw_body=req.raw_body,
    )

    cache_key = cache.make_cache_key(req.from_email, req.subject, clean[:512])
    celery = get_celery()

    is_urgent = any(k in (req.subject or "").lower() for k in ["긴급", "urgent", "장애", "라인스톱", "line stop", "sev1", "sev-1"])
    task_name = "mailflow.analyze_email"
    queue = "urgent" if is_urgent else "default"
    async_result = celery.send_task(
        task_name,
        kwargs={
            "user_key": req.user_key,
            "message_id": message_id,
            "cache_key": cache_key,
            "predicted_tokens": predicted_tokens,
        },
        queue=queue,
    )

    billing.log_usage(
        user_key=req.user_key,
        message_id=message_id,
        event_type="queued",
        model_tier="none",
        tokens_in=0,
        tokens_out=0,
        cost_usd_micros=0,
    )

    return AnalyzeResponse(
        message_id=message_id,
        analysis_id=None,
        task_id=str(async_result.id),
        queued=True,
        billing={"plan": plan, "quota": quota.__dict__, "usage": usage},
        cache_hit=False,
    )

