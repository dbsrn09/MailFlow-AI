from __future__ import annotations

from datetime import datetime, timezone

from psycopg.rows import dict_row

from ..core.db import get_conn


def get_last_history_id(google_email: str) -> int:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT last_history_id FROM mailflow_gmailsyncstate WHERE google_email=%s",
                (google_email,),
            )
            row = cur.fetchone()
            return int(row["last_history_id"]) if row else 0


def set_last_history_id(google_email: str, history_id: int) -> None:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mailflow_gmailsyncstate (google_email, last_history_id, updated_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (google_email) DO UPDATE SET last_history_id=EXCLUDED.last_history_id, updated_at=EXCLUDED.updated_at
                """,
                (google_email, int(history_id), now),
            )

