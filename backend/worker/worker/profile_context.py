from __future__ import annotations

from dataclasses import dataclass

from psycopg.rows import dict_row

from .db import get_conn


@dataclass(frozen=True)
class ProfileHint:
    business_domain: str


def load_profile_hint_by_user_key(user_key: str) -> ProfileHint:
    if not user_key:
        return ProfileHint(business_domain="")

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT up.business_domain
                FROM auth_user u
                LEFT JOIN mailflow_userprofile up ON up.user_id = u.id
                WHERE u.username=%s
                """,
                (user_key,),
            )
            row = cur.fetchone()
            if not row:
                return ProfileHint(business_domain="")
            return ProfileHint(business_domain=str(row.get("business_domain") or ""))

