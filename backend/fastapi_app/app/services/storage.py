from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from psycopg.rows import dict_row

from ..core.db import get_conn


def upsert_email_message(
    *,
    provider: str,
    provider_message_id: str,
    thread_id: str,
    from_email: str,
    to_emails: list[str],
    cc_emails: list[str],
    subject: str,
    sent_at: datetime | None,
    raw_headers: dict[str, Any],
    raw_body: str,
) -> int:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id FROM mailflow_emailmessage WHERE provider_message_id=%s",
                (provider_message_id,),
            )
            row = cur.fetchone()
            if row is not None:
                return int(row["id"])

            cur.execute(
                """
                INSERT INTO mailflow_emailmessage
                  (provider, provider_message_id, thread_id, from_email, to_emails, cc_emails, subject, sent_at, raw_headers, raw_body, created_at)
                VALUES
                  (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    provider,
                    provider_message_id,
                    thread_id,
                    from_email,
                    to_emails,
                    cc_emails,
                    subject,
                    sent_at,
                    raw_headers,
                    raw_body,
                    now,
                ),
            )
            new_id = cur.fetchone()
            return int(new_id["id"])


def insert_email_analysis(
    *,
    message_id: int,
    industry: str,
    intent: str,
    confidence: float,
    status: str,
    extracted_data: dict[str, Any],
    validation_errors: list[dict[str, str]],
    model_name: str,
    prompt_version: str,
) -> int:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO mailflow_emailanalysis
                  (message_id, industry, intent, confidence, extracted_data, validation_errors, status, model_name, prompt_version, created_at)
                VALUES
                  (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    message_id,
                    industry,
                    intent,
                    confidence,
                    extracted_data,
                    validation_errors,
                    status,
                    model_name,
                    prompt_version,
                    now,
                ),
            )
            row = cur.fetchone()
            return int(row["id"])

