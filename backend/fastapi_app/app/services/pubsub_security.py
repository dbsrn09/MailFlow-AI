from __future__ import annotations

import os

from fastapi import Header, HTTPException
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token


def verify_request(
    *,
    authorization: str | None,
    x_webhook_token: str | None,
) -> None:
    shared = os.environ.get("PUBSUB_SHARED_SECRET", "")
    if shared:
        if not x_webhook_token or x_webhook_token != shared:
            raise HTTPException(status_code=401, detail="webhook token 불일치이다")
        return

    aud = os.environ.get("GOOGLE_PUBSUB_OIDC_AUDIENCE", "")
    if not aud:
        return

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authorization Bearer 토큰이 필요하다")

    token = authorization.split(" ", 1)[1].strip()
    try:
        id_token.verify_oauth2_token(token, google_requests.Request(), audience=aud)
    except Exception:
        raise HTTPException(status_code=401, detail="OIDC 토큰 검증 실패이다")

