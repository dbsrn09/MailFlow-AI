from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row

from .db import get_conn


@dataclass(frozen=True)
class FilterConfig:
    gmail_fullsync_query: str
    gmail_fullsync_label_ids: list[str]
    whitelist_sender_domains: list[str]
    blacklist_keywords: list[str]


def _split_csv(v: str) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def load_filter_config_by_google_email(google_email: str) -> FilterConfig:
    defaults_query = os.environ.get(
        "SMART_FILTER_DEFAULT_QUERY",
        "category:primary -category:promotions -category:social",
    )
    defaults_labels = _split_csv(os.environ.get("SMART_FILTER_LABEL_IDS", ""))
    defaults_whitelist = _split_csv(os.environ.get("SMART_FILTER_WHITELIST_DOMAINS", ""))
    defaults_blacklist = _split_csv(os.environ.get("SMART_FILTER_BLACKLIST_KEYWORDS", ""))

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT up.gmail_fullsync_query, up.gmail_fullsync_label_ids, up.whitelist_sender_domains, up.blacklist_keywords
                FROM mailflow_googlecredential gc
                LEFT JOIN mailflow_userprofile up ON up.user_id = gc.user_id
                WHERE gc.google_email=%s
                """,
                (google_email,),
            )
            row: dict[str, Any] | None = cur.fetchone()
            if not row:
                return FilterConfig(
                    gmail_fullsync_query=defaults_query,
                    gmail_fullsync_label_ids=defaults_labels,
                    whitelist_sender_domains=defaults_whitelist,
                    blacklist_keywords=defaults_blacklist,
                )

            q = str(row.get("gmail_fullsync_query") or "").strip() or defaults_query
            label_ids = list(row.get("gmail_fullsync_label_ids") or []) or defaults_labels
            whitelist = list(row.get("whitelist_sender_domains") or []) or defaults_whitelist
            blacklist = list(row.get("blacklist_keywords") or []) or defaults_blacklist

            return FilterConfig(
                gmail_fullsync_query=q,
                gmail_fullsync_label_ids=[str(x) for x in label_ids if str(x).strip()],
                whitelist_sender_domains=[str(x).lower().strip() for x in whitelist if str(x).strip()],
                blacklist_keywords=[str(x).lower().strip() for x in blacklist if str(x).strip()],
            )


def _extract_domain(from_email: str) -> str:
    s = (from_email or "").strip()
    if "<" in s and ">" in s:
        s = s.split("<", 1)[1].split(">", 1)[0].strip()
    if "@" not in s:
        return ""
    return s.split("@", 1)[1].lower().strip()


def should_ignore(*, cfg: FilterConfig, from_email: str, subject: str, body: str) -> tuple[bool, str]:
    domain = _extract_domain(from_email)
    if cfg.whitelist_sender_domains:
        ok = any(domain == d or domain.endswith("." + d) for d in cfg.whitelist_sender_domains)
        if not ok:
            return True, "sender_domain_not_whitelisted"

    txt = f"{subject or ''}\n{body or ''}".lower()
    for kw in cfg.blacklist_keywords:
        if kw and kw in txt:
            return True, f"blacklisted_keyword:{kw}"

    return False, ""

