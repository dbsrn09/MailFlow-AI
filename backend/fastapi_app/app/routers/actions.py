from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError
from typing_extensions import Literal

from ..services.action_executor import ActionExecutor
from ..services.analysis_storage import append_action_result, get_analysis
from ..services.google_gmail import get_google_email_for_user_key

router = APIRouter(prefix="/v1", tags=["actions"])


class SendReplyPayload(BaseModel):
    to: str = Field(min_length=1)
    subject: str = Field(default="")
    body: str = Field(default="")


class ScheduleMeetingPayload(BaseModel):
    title: str = Field(min_length=1)
    start_iso: str = Field(min_length=1)
    end_iso: str = Field(min_length=1)
    description: str = Field(default="")
    evidence: str = Field(default="")


class ActionItem(BaseModel):
    type: Literal["send_reply", "schedule_meeting", "other"]
    title: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    evidence: str = Field(default="")


class ExecuteActionRequest(BaseModel):
    user_key: str = Field(min_length=1, max_length=128)
    action_index: int = Field(ge=0, le=2)
    approve: bool = False


def _parse_iso(s: str) -> datetime:
    ss = (s or "").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(ss)
    except Exception:
        raise HTTPException(status_code=400, detail="ISO-8601 파싱 실패이다")
    if dt.tzinfo is None:
        raise HTTPException(status_code=400, detail="타임존 오프셋이 필요하다")
    return dt


def _validate_schedule_safety(start: datetime, end: datetime) -> None:
    kst = timezone(timedelta(hours=9))
    now = datetime.now(kst)
    start_kst = start.astimezone(kst)
    end_kst = end.astimezone(kst)
    if end_kst <= start_kst:
        raise HTTPException(status_code=400, detail="end가 start보다 빠르다")
    if start_kst < now:
        raise HTTPException(status_code=400, detail="시작 시간이 과거이다")
    if start_kst > now + timedelta(days=365):
        raise HTTPException(status_code=400, detail="시작 시간이 비정상적으로 멀다")

    holidays = {x.strip() for x in (os.environ.get("HOLIDAYS_KST", "") or "").split(",") if x.strip()}
    d = start_kst.date()
    if d.weekday() >= 5:
        raise HTTPException(status_code=400, detail="주말이다")
    if d.isoformat() in holidays:
        raise HTTPException(status_code=400, detail="휴무일이다")


@router.post("/analyses/{analysis_id}/actions/execute")
def execute_action(analysis_id: int, req: ExecuteActionRequest) -> dict[str, Any]:
    if not req.approve:
        raise HTTPException(status_code=400, detail="approve=true가 필요하다")

    try:
        analysis = get_analysis(analysis_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    extracted = dict(analysis.get("extracted_data") or {})
    action_items = list(extracted.get("action_items") or [])
    if req.action_index >= len(action_items):
        raise HTTPException(status_code=400, detail="action_index가 유효하지 않다")

    try:
        item = ActionItem.model_validate(action_items[req.action_index] or {})
    except ValidationError:
        raise HTTPException(status_code=400, detail="action schema 불일치이다")

    try:
        google_email = get_google_email_for_user_key(req.user_key)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    executor = ActionExecutor(google_email=google_email)

    result: dict[str, Any]
    try:
        if item.type == "send_reply":
            p = SendReplyPayload.model_validate(
                {
                    "to": item.payload.get("to") or analysis.get("from_email") or "",
                    "subject": item.payload.get("subject") or analysis.get("subject") or "",
                    "body": item.payload.get("body") or extracted.get("summary") or "",
                }
            )
            result = executor.send_reply(to=p.to, subject=p.subject, body=p.body, thread_id=str(analysis.get("thread_id") or ""))
        elif item.type == "schedule_meeting":
            p = ScheduleMeetingPayload.model_validate(
                {
                    "title": item.payload.get("title") or analysis.get("subject") or "Meeting",
                    "start_iso": item.payload.get("start_iso") or "",
                    "end_iso": item.payload.get("end_iso") or "",
                    "description": item.payload.get("description") or "",
                    "evidence": item.evidence or "",
                }
            )
            start = _parse_iso(p.start_iso)
            end = _parse_iso(p.end_iso)
            _validate_schedule_safety(start, end)
            result = executor.add_calendar_event(title=p.title, start_iso=p.start_iso, end_iso=p.end_iso, description=p.description)
        else:
            raise HTTPException(status_code=400, detail="지원하지 않는 action type이다")
    except HTTPException:
        raise
    except Exception as e:
        append_action_result(
            analysis_id,
            {"status": "failed", "action_index": req.action_index, "type": item.type, "error": str(e)},
        )
        raise HTTPException(status_code=500, detail="action 실행 실패이다")

    append_action_result(
        analysis_id,
        {"status": "ok", "action_index": req.action_index, "type": item.type, "result": result},
    )
    return {"status": "ok", "result": result}

