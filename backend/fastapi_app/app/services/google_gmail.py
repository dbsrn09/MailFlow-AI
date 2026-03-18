from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests
from cryptography.fernet import Fernet
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from psycopg.rows import dict_row

from ..core.db import get_conn


@dataclass(frozen=True)
class GmailMessage:
    provider_message_id: str
    thread_id: str
    from_email: str
    to_emails: list[str]
    cc_emails: list[str]
    subject: str
    sent_at: datetime | None
    raw_headers: dict[str, Any]
    raw_body: str


def _fernet() -> Fernet:
    key = os.environ.get("TOKEN_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY가 설정되지 않았다")
    return Fernet(key.encode("utf-8"))


def _decrypt(token_encrypted: str) -> str:
    return _fernet().decrypt(token_encrypted.encode("utf-8")).decode("utf-8")


def _get_user_credential_by_google_email(google_email: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT id, google_email, scopes, refresh_token_encrypted
                FROM mailflow_googlecredential
                WHERE google_email=%s
                """,
                (google_email,),
            )
            row = cur.fetchone()
            return dict(row) if row else None


def get_google_email_for_user_key(user_key: str) -> str:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT gc.google_email
                FROM auth_user u
                JOIN mailflow_googlecredential gc ON gc.user_id = u.id
                WHERE u.username=%s
                """,
                (user_key,),
            )
            row = cur.fetchone()
            if not row:
                raise PermissionError("user_key에 해당하는 google credential이 존재하지 않는다")
            return str(row["google_email"])


def get_access_token_for_google_email(google_email: str) -> str:
    cred = _get_user_credential_by_google_email(google_email)
    if not cred:
        raise PermissionError("해당 google_email의 credential이 존재하지 않는다")

    refresh_token = _decrypt(str(cred["refresh_token_encrypted"]))
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise RuntimeError("GOOGLE_OAUTH_CLIENT_ID/SECRET가 설정되지 않았다")

    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=[
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.send",
        ],
    )
    credentials.refresh(GoogleAuthRequest())
    if not credentials.token:
        raise RuntimeError("access token 발급 실패이다")
    return str(credentials.token)


def _headers_map(headers: list[dict[str, str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for h in headers or []:
        name = (h.get("name") or "").strip()
        value = h.get("value") or ""
        if name:
            out[name] = value
    return out


def _parse_rfc2822_date(s: str) -> datetime | None:
    if not s:
        return None
    try:
        from email.utils import parsedate_to_datetime

        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _decode_body(part: dict[str, Any]) -> str:
    body = (part.get("body") or {}).get("data") or ""
    if not body:
        return ""
    try:
        raw = base64.urlsafe_b64decode(body.encode("utf-8"))
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return ""


def _extract_best_body(payload: dict[str, Any]) -> str:
    def walk(p: dict[str, Any]) -> list[dict[str, Any]]:
        parts = (p.get("parts") or []) if isinstance(p, dict) else []
        out = []
        for x in parts:
            out.append(x)
            out.extend(walk(x))
        return out

    all_parts = [payload] + walk(payload)
    for mime in ["text/plain", "text/html"]:
        for p in all_parts:
            if (p.get("mimeType") or "") == mime:
                txt = _decode_body(p)
                if txt:
                    return txt
    return _decode_body(payload)


def fetch_gmail_message(*, google_email: str, provider_message_id: str) -> GmailMessage:
    token = get_access_token_for_google_email(google_email)
    r = requests.get(
        f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{provider_message_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"format": "full"},
        timeout=15,
    )
    if not r.ok:
        raise RuntimeError(f"gmail message fetch 실패이다 status={r.status_code}")

    msg = r.json()
    thread_id = str(msg.get("threadId") or "")
    payload = msg.get("payload") or {}
    headers = _headers_map(payload.get("headers") or [])

    subject = headers.get("Subject", "")
    from_email = headers.get("From", "")
    to_emails = [x.strip() for x in (headers.get("To", "") or "").split(",") if x.strip()]
    cc_emails = [x.strip() for x in (headers.get("Cc", "") or "").split(",") if x.strip()]
    sent_at = _parse_rfc2822_date(headers.get("Date", ""))
    raw_body = _extract_best_body(payload)

    return GmailMessage(
        provider_message_id=provider_message_id,
        thread_id=thread_id,
        from_email=from_email,
        to_emails=to_emails,
        cc_emails=cc_emails,
        subject=subject,
        sent_at=sent_at,
        raw_headers=headers,
        raw_body=raw_body,
    )


def list_history_message_ids(*, google_email: str, start_history_id: int, max_total: int = 500) -> tuple[list[str], int]:
    token = get_access_token_for_google_email(google_email)
    page_token: str | None = None
    out: set[str] = set()
    latest_history_id = start_history_id

    while True:
        params: dict[str, Any] = {
            "startHistoryId": str(start_history_id),
            "historyTypes": "messageAdded",
            "maxResults": 100,
        }
        if page_token:
            params["pageToken"] = page_token

        r = requests.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/history",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=15,
        )
        if r.status_code == 404:
            raise RuntimeError("startHistoryId가 너무 오래되어 히스토리가 만료되었다. watch 재등록 및 초기 동기화가 필요하다")
        if not r.ok:
            raise RuntimeError(f"gmail history.list 실패이다 status={r.status_code}")

        data = r.json() or {}
        if data.get("historyId"):
            try:
                latest_history_id = max(latest_history_id, int(data["historyId"]))
            except Exception:
                pass

        for h in data.get("history") or []:
            for m in h.get("messagesAdded") or []:
                msg = m.get("message") or {}
                mid = msg.get("id")
                if mid:
                    out.add(str(mid))
                if len(out) >= max_total:
                    return sorted(out), latest_history_id

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return sorted(out), latest_history_id

