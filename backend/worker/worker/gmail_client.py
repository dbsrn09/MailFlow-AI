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

from .db import get_conn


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


def _get_refresh_token_by_google_email(google_email: str) -> str:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT refresh_token_encrypted FROM mailflow_googlecredential WHERE google_email=%s",
                (google_email,),
            )
            row = cur.fetchone()
            if not row:
                raise PermissionError("credential이 존재하지 않는다")
            return _decrypt(str(row["refresh_token_encrypted"]))


def _get_access_token(google_email: str) -> str:
    refresh_token = _get_refresh_token_by_google_email(google_email)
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


def fetch_message(*, google_email: str, provider_message_id: str) -> GmailMessage:
    token = _get_access_token(google_email)
    r = requests.get(
        f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{provider_message_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"format": "full"},
        timeout=20,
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


def list_recent_message_ids(
    *,
    google_email: str,
    days: int = 7,
    max_total: int = 500,
    q_extra: str = "",
    label_ids: list[str] | None = None,
) -> list[str]:
    token = _get_access_token(google_email)
    page_token: str | None = None
    out: list[str] = []
    q = f"newer_than:{int(days)}d"
    if q_extra:
        q = f"{q} {q_extra}".strip()

    while True:
        params: dict[str, Any] = {"q": q, "maxResults": 100}
        if label_ids:
            params["labelIds"] = label_ids
        if page_token:
            params["pageToken"] = page_token

        r = requests.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=20,
        )
        if not r.ok:
            raise RuntimeError(f"gmail messages.list 실패이다 status={r.status_code}")
        data = r.json() or {}
        for m in data.get("messages") or []:
            mid = m.get("id")
            if mid:
                out.append(str(mid))
                if len(out) >= max_total:
                    return out

        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return out


def history_list_message_ids(*, google_email: str, start_history_id: int, max_total: int = 500) -> tuple[list[str], int]:
    token = _get_access_token(google_email)
    page_token: str | None = None
    out: set[str] = set()
    latest_history_id = start_history_id

    while True:
        params: dict[str, Any] = {"startHistoryId": str(start_history_id), "historyTypes": "messageAdded", "maxResults": 100}
        if page_token:
            params["pageToken"] = page_token
        r = requests.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/history",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=20,
        )
        if r.status_code == 404:
            raise FileNotFoundError("history_expired")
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


def start_watch(*, google_email: str, topic_name: str) -> tuple[int, int]:
    token = _get_access_token(google_email)
    r = requests.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/watch",
        headers={"Authorization": f"Bearer {token}"},
        json={"topicName": topic_name, "labelIds": ["INBOX"]},
        timeout=20,
    )
    if not r.ok:
        raise RuntimeError(f"gmail watch 실패이다 status={r.status_code}")
    data = r.json() or {}
    history_id = int(data.get("historyId") or 0)
    expiration = int(data.get("expiration") or 0)
    return history_id, expiration

