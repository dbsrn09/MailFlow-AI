from __future__ import annotations

from datetime import datetime, timezone

from psycopg.rows import dict_row

from .db import get_conn


def ensure_watch_state_table() -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS mailflow_gmailwatchstate (
                  id bigserial PRIMARY KEY,
                  google_email varchar(254) UNIQUE NOT NULL,
                  expiration_ms bigint NOT NULL DEFAULT 0,
                  last_watch_history_id bigint NOT NULL DEFAULT 0,
                  updated_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )


def get_watch_state(google_email: str) -> tuple[int, int]:
    ensure_watch_state_table()
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT expiration_ms, last_watch_history_id FROM mailflow_gmailwatchstate WHERE google_email=%s",
                (google_email,),
            )
            row = cur.fetchone()
            if not row:
                return 0, 0
            return int(row["expiration_ms"]), int(row["last_watch_history_id"])


def set_watch_state(google_email: str, expiration_ms: int, last_watch_history_id: int) -> None:
    ensure_watch_state_table()
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mailflow_gmailwatchstate (google_email, expiration_ms, last_watch_history_id, updated_at)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (google_email)
                DO UPDATE SET expiration_ms=EXCLUDED.expiration_ms, last_watch_history_id=EXCLUDED.last_watch_history_id, updated_at=EXCLUDED.updated_at
                """,
                (google_email, int(expiration_ms), int(last_watch_history_id), now),
            )

