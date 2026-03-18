from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from ..core.db import get_conn


def make_cache_key(*parts: str) -> str:
    raw = "|".join([p.strip().lower() for p in parts if p is not None])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def get_cache(cache_key: str) -> dict[str, Any] | None:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT result, expires_at
                FROM mailflow_llmcache
                WHERE cache_key=%s
                """,
                (cache_key,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            expires_at = row["expires_at"]
            if expires_at is not None and expires_at <= now:
                return None
            return dict(row["result"])


def set_cache(cache_key: str, result: dict[str, Any], ttl_seconds: int = 86400) -> None:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=ttl_seconds)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mailflow_llmcache (cache_key, result, created_at, expires_at)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (cache_key) DO UPDATE SET result=EXCLUDED.result, expires_at=EXCLUDED.expires_at
                """,
                (cache_key, result, now, expires_at),
            )

