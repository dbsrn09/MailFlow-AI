from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from psycopg.rows import dict_row

from ..core.db import get_conn


def get_analysis(analysis_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                  a.id,
                  a.message_id,
                  a.status,
                  a.extracted_data,
                  a.action_results,
                  m.provider_message_id,
                  m.thread_id,
                  m.subject,
                  m.from_email
                FROM mailflow_emailanalysis a
                JOIN mailflow_emailmessage m ON m.id = a.message_id
                WHERE a.id=%s
                """,
                (analysis_id,),
            )
            row = cur.fetchone()
            if not row:
                raise ValueError("analysis가 존재하지 않는다")
            return dict(row)


def append_action_result(analysis_id: int, item: dict[str, Any]) -> None:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT action_results FROM mailflow_emailanalysis WHERE id=%s", (analysis_id,))
            row = cur.fetchone()
            current = list(row[0] or []) if row else []
            current.append({**item, "created_at": now.isoformat()})
            cur.execute("UPDATE mailflow_emailanalysis SET action_results=%s WHERE id=%s", (current, analysis_id))

