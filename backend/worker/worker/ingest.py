from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from psycopg.rows import dict_row

from .db import get_conn
from .gmail_client import GmailMessage, fetch_message


def fetch_and_upsert_email_message_from_gmail(*, provider_message_id: str, google_email: str) -> tuple[int, GmailMessage]:
    msg = fetch_message(google_email=google_email, provider_message_id=provider_message_id)
    now = datetime.now(timezone.utc)

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT id FROM mailflow_emailmessage WHERE provider_message_id=%s", (provider_message_id,))
            row = cur.fetchone()
            if row is not None:
                return int(row["id"]), msg

            cur.execute(
                """
                INSERT INTO mailflow_emailmessage
                  (provider, provider_message_id, thread_id, from_email, to_emails, cc_emails, subject, sent_at, raw_headers, raw_body, created_at)
                VALUES
                  (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    "gmail",
                    msg.provider_message_id,
                    msg.thread_id,
                    msg.from_email,
                    msg.to_emails,
                    msg.cc_emails,
                    msg.subject,
                    msg.sent_at,
                    msg.raw_headers,
                    msg.raw_body,
                    now,
                ),
            )
            new_id = cur.fetchone()
            return int(new_id["id"]), msg

