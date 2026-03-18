from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from psycopg.rows import dict_row

from ..core.db import get_conn


@dataclass(frozen=True)
class Quota:
    plan: str
    monthly_email_limit: int
    monthly_llm_token_limit: int


def _month_key(now: datetime) -> str:
    return f"{now.year:04d}-{now.month:02d}"


def ensure_defaults() -> None:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mailflow_apiquota (plan, monthly_email_limit, monthly_llm_token_limit, created_at)
                VALUES
                  ('FREE', 50, 50000, %s),
                  ('PRO', 1000, 400000, %s),
                  ('BUSINESS', 100000, 3000000, %s)
                ON CONFLICT (plan) DO NOTHING
                """,
                (now, now, now),
            )


def get_subscription_plan(user_key: str) -> str:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT plan, is_active FROM mailflow_subscription WHERE user_key=%s", (user_key,))
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    """
                    INSERT INTO mailflow_subscription (user_key, plan, is_active, created_at)
                    VALUES (%s, 'FREE', true, %s)
                    """,
                    (user_key, now),
                )
                return "FREE"
            plan, is_active = row
            if not is_active:
                return "FREE"
            return plan


def get_quota_for_plan(plan: str) -> Quota:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT plan, monthly_email_limit, monthly_llm_token_limit FROM mailflow_apiquota WHERE plan=%s",
                (plan,),
            )
            row: dict[str, Any] | None = cur.fetchone()
            if row is None:
                return Quota(plan=plan, monthly_email_limit=0, monthly_llm_token_limit=0)
            return Quota(
                plan=row["plan"],
                monthly_email_limit=int(row["monthly_email_limit"]),
                monthly_llm_token_limit=int(row["monthly_llm_token_limit"]),
            )


def get_monthly_usage(user_key: str, now: datetime) -> tuple[int, int]:
    start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                  COALESCE(SUM(CASE WHEN event_type='analysis' THEN 1 ELSE 0 END), 0) AS emails,
                  COALESCE(SUM(tokens_in + tokens_out), 0) AS tokens
                FROM mailflow_usagelog
                WHERE user_key=%s AND created_at >= %s
                """,
                (user_key, start),
            )
            emails, tokens = cur.fetchone()
            return int(emails), int(tokens)


def assert_within_quota(user_key: str, predicted_tokens: int) -> tuple[str, Quota, dict[str, int]]:
    ensure_defaults()
    now = datetime.now(timezone.utc)
    plan = get_subscription_plan(user_key)
    quota = get_quota_for_plan(plan)

    used_emails, used_tokens = get_monthly_usage(user_key, now)
    next_emails = used_emails + 1
    next_tokens = used_tokens + max(predicted_tokens, 0)

    if quota.monthly_email_limit > 0 and next_emails > quota.monthly_email_limit:
        raise PermissionError(f"월간 메일 한도 초과이다 plan={plan} limit={quota.monthly_email_limit}")
    if quota.monthly_llm_token_limit > 0 and next_tokens > quota.monthly_llm_token_limit:
        raise PermissionError(f"월간 토큰 한도 초과이다 plan={plan} limit={quota.monthly_llm_token_limit}")

    return plan, quota, {"used_emails": used_emails, "used_tokens": used_tokens, "month": _month_key(now)}


def log_usage(
    *,
    user_key: str,
    message_id: int | None,
    event_type: str,
    model_tier: str,
    tokens_in: int,
    tokens_out: int,
    cost_usd_micros: int,
) -> None:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mailflow_usagelog
                  (user_key, message_id, event_type, model_tier, tokens_in, tokens_out, cost_usd_micros, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (user_key, message_id, event_type, model_tier, tokens_in, tokens_out, cost_usd_micros, now),
            )

