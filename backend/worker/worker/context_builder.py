from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row

from .db import get_conn
from .embeddings import embed, embedding_dim, vector_literal
from .vector_store import search_similar


@dataclass(frozen=True)
class ContextBundle:
    state: list[dict[str, Any]]
    vector_hits: list[dict[str, Any]]


class ContextBuilder:
    def __init__(self, *, user_key: str, from_email: str, industry: str, intent: str, query_text: str) -> None:
        self.user_key = user_key
        self.from_email = from_email
        self.industry = industry
        self.intent = intent
        self.query_text = query_text

    def fetch_state_summaries(self, limit: int = 3) -> list[dict[str, Any]]:
        with get_conn() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT entity_type, entity_key, summary, updated_at
                    FROM mailflow_finalstatesummary
                    WHERE user_key=%s
                    ORDER BY updated_at DESC
                    LIMIT %s
                    """,
                    (self.user_key, limit),
                )
                return [dict(r) for r in cur.fetchall()]

    def vector_search_stub(self, limit: int = 3) -> list[dict[str, Any]]:
        _, vec = embed(self.query_text)
        hits = search_similar(
            user_key=self.user_key,
            query_embedding_literal=vector_literal(vec),
            top_k=limit,
            dim=embedding_dim(),
        )
        for h in hits:
            h.pop("text", None)
        return hits

    def build(self) -> ContextBundle:
        state = self.fetch_state_summaries(limit=3)
        vector_hits = self.vector_search_stub(limit=3)
        return ContextBundle(state=state, vector_hits=vector_hits)

