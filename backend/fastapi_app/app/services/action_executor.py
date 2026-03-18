from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

import requests

from .google_gmail import get_access_token_for_google_email


class ActionExecutor:
    def __init__(self, *, google_email: str) -> None:
        self.google_email = google_email

    def _token(self) -> str:
        return get_access_token_for_google_email(self.google_email)

    def send_reply(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        thread_id: str = "",
    ) -> dict[str, Any]:
        msg = EmailMessage()
        msg["To"] = to
        msg["From"] = self.google_email
        msg["Subject"] = subject
        msg.set_content(body or "")
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

        payload: dict[str, Any] = {"raw": raw}
        if thread_id:
            payload["threadId"] = thread_id

        r = requests.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={"Authorization": f"Bearer {self._token()}"},
            json=payload,
            timeout=20,
        )
        if not r.ok:
            raise RuntimeError(f"gmail send 실패이다 status={r.status_code}")
        return r.json() or {}

    def add_calendar_event(
        self,
        *,
        title: str,
        start_iso: str,
        end_iso: str,
        description: str = "",
    ) -> dict[str, Any]:
        token = self._token()
        event = {
            "summary": title,
            "description": description,
            "start": {"dateTime": start_iso},
            "end": {"dateTime": end_iso},
        }
        r = requests.post(
            "https://www.googleapis.com/calendar/v3/calendars/primary/events",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            data=json.dumps(event),
            timeout=20,
        )
        if not r.ok:
            raise RuntimeError(f"calendar events.insert 실패이다 status={r.status_code}")
        return r.json() or {}

