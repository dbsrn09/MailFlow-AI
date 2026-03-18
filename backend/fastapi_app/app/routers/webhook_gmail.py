from __future__ import annotations

import base64
import json
import os
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from ..core.celery import get_celery
from ..core.redis import get_redis
from ..services.pubsub_security import verify_request

router = APIRouter(prefix="/webhooks/gmail", tags=["webhooks"])


@router.post("/push")
def gmail_pubsub_push(
    payload: dict[str, Any],
    authorization: str | None = Header(default=None),
    x_webhook_token: str | None = Header(default=None),
) -> dict[str, Any]:
    verify_request(authorization=authorization, x_webhook_token=x_webhook_token)

    message = payload.get("message") or {}
    data_b64 = message.get("data") or ""
    if not data_b64:
        raise HTTPException(status_code=400, detail="pubsub message.data가 비어있다")

    try:
        decoded = base64.b64decode(data_b64).decode("utf-8")
        data = json.loads(decoded)
    except Exception:
        raise HTTPException(status_code=400, detail="pubsub data 디코딩 실패이다")

    google_email = str(data.get("emailAddress") or "")
    history_id_raw = data.get("historyId")
    history_id = int(history_id_raw) if history_id_raw is not None else 0
    user_key = str(data.get("userKey") or google_email)

    if not google_email:
        raise HTTPException(status_code=400, detail="emailAddress가 필요하다")

    r = get_redis()
    lock_key = f"lock:gmail:webhook:{google_email}"
    if not r.set(lock_key, "1", nx=True, ex=10):
        return {"status": "busy"}

    try:
        if history_id <= 0:
            raise HTTPException(status_code=400, detail="historyId가 필요하다")
        celery = get_celery()
        async_result = celery.send_task(
            "mailflow.sync_from_history",
            kwargs={"user_key": user_key, "google_email": google_email, "history_id": history_id},
            queue="default",
        )
        return {"status": "queued", "task_id": async_result.id, "history_id": history_id}
    finally:
        r.delete(lock_key)

