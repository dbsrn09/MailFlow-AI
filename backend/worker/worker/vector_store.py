from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from psycopg.rows import dict_row

from .db import get_conn


def ensure_vector_store(dim: int) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS mailflow_emailembedding (
                  id bigserial PRIMARY KEY,
                  user_key varchar(128) NOT NULL,
                  message_id bigint NOT NULL,
                  provider_message_id varchar(255) NOT NULL,
                  text text NOT NULL,
                  embedding vector({int(dim)}) NOT NULL,
                  created_at timestamptz NOT NULL DEFAULT now(),
                  UNIQUE (user_key, message_id)
                )
                """
            )
            cur.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS mailflow_emailembedding_user_provider_uidx ON mailflow_emailembedding (user_key, provider_message_id)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS mailflow_emailembedding_user_key_idx ON mailflow_emailembedding (user_key)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS mailflow_emailembedding_embedding_ivfflat_idx ON mailflow_emailembedding USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
            )


def upsert_embedding(
    *,
    user_key: str,
    message_id: int,
    provider_message_id: str,
    text: str,
    embedding_literal: str,
    dim: int,
) -> None:
    ensure_vector_store(dim=dim)
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mailflow_emailembedding (user_key, message_id, provider_message_id, text, embedding, created_at)
                VALUES (%s,%s,%s,%s,%s::vector,%s)
                ON CONFLICT (user_key, message_id)
                DO UPDATE SET text=EXCLUDED.text, embedding=EXCLUDED.embedding, created_at=EXCLUDED.created_at
                """,
                (user_key, message_id, provider_message_id, text, embedding_literal, now),
            )


def search_similar(*, user_key: str, query_embedding_literal: str, top_k: int = 3, dim: int = 1536) -> list[dict[str, Any]]:
    ensure_vector_store(dim=dim)
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT provider_message_id, message_id, text, (embedding <=> %s::vector) AS distance
                FROM mailflow_emailembedding
                WHERE user_key=%s
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (query_embedding_literal, user_key, query_embedding_literal, top_k),
            )
            return [dict(r) for r in cur.fetchall()]

