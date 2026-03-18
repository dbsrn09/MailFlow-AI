import os
from datetime import datetime, timezone

import redis

from .analysis_engine import insert_analysis, log_usage, run_analysis
from .celery_app import celery_app
from .ingest import fetch_and_upsert_email_message_from_gmail
from .gmail_client import history_list_message_ids, list_recent_message_ids, start_watch
from .profile_filters import load_filter_config_by_google_email, should_ignore
from .sync_state import get_last_history_id, list_connected_google_emails, set_last_history_id
from .watch_state import get_watch_state, set_watch_state


@celery_app.task(name="mailflow.noop")
def noop() -> dict:
    return {"status": "ok"}


@celery_app.task(name="mailflow.analyze_email")
def analyze_email(*, user_key: str, message_id: int, cache_key: str, predicted_tokens: int = 0) -> dict:
    return run_analysis(user_key=user_key, message_id=message_id, cache_key=cache_key)


@celery_app.task(name="mailflow.ingest_and_analyze_gmail")
def ingest_and_analyze_gmail(*, user_key: str, google_email: str, provider_message_id: str, cache_key: str) -> dict:
    message_id, msg = fetch_and_upsert_email_message_from_gmail(provider_message_id=provider_message_id, google_email=google_email)
    cfg = load_filter_config_by_google_email(google_email)
    ignore, reason = should_ignore(cfg=cfg, from_email=msg.from_email, subject=msg.subject, body=msg.raw_body)
    if ignore:
        analysis_id = insert_analysis(
            message_id=message_id,
            industry="",
            intent="",
            confidence=0.0,
            status="IGNORED",
            extracted_data={"reason": reason, "source": "smart_filter"},
            validation_errors=[],
            model_name="filter",
            prompt_version="v0",
        )
        log_usage(
            user_key=user_key,
            message_id=message_id,
            event_type="ignored",
            model_tier="none",
            tokens_in=0,
            tokens_out=0,
            cost_usd_micros=0,
        )
        return {"status": "ignored", "analysis_id": analysis_id, "reason": reason, "message_id": message_id}

    return run_analysis(user_key=user_key, message_id=message_id, cache_key=cache_key)


def _redis() -> redis.Redis:
    url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    return redis.Redis.from_url(url, decode_responses=True)


@celery_app.task(name="mailflow.ensure_gmail_watch")
def ensure_gmail_watch(*, google_email: str, renew_if_within_hours: int = 36) -> dict:
    topic = os.environ.get("GMAIL_PUBSUB_TOPIC", "")
    if not topic:
        return {"status": "skipped", "reason": "GMAIL_PUBSUB_TOPIC 미설정이다"}

    expiration_ms, last_watch_history_id = get_watch_state(google_email)
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    threshold_ms = renew_if_within_hours * 3600 * 1000

    if expiration_ms > 0 and expiration_ms - now_ms > threshold_ms:
        return {"status": "ok", "renewed": False, "expiration_ms": expiration_ms}

    history_id, expiration = start_watch(google_email=google_email, topic_name=topic)
    set_watch_state(google_email, expiration_ms=expiration, last_watch_history_id=history_id)
    if history_id > 0:
        set_last_history_id(google_email, history_id)
    return {"status": "ok", "renewed": True, "expiration_ms": expiration, "history_id": history_id}


@celery_app.task(name="mailflow.full_sync_recent_days")
def full_sync_recent_days(*, user_key: str, google_email: str, days: int = 7) -> dict:
    cfg = load_filter_config_by_google_email(google_email)
    mids = list_recent_message_ids(
        google_email=google_email,
        days=days,
        max_total=1000,
        q_extra=cfg.gmail_fullsync_query,
        label_ids=cfg.gmail_fullsync_label_ids or None,
    )
    r = _redis()
    enqueued = 0
    duplicates = 0
    for mid in mids:
        idem_key = f"idem:gmail:{google_email}:{mid}"
        if not r.set(idem_key, "1", nx=True, ex=24 * 3600):
            duplicates += 1
            continue
        celery_app.send_task(
            "mailflow.ingest_and_analyze_gmail",
            kwargs={"user_key": user_key, "google_email": google_email, "provider_message_id": mid, "cache_key": f"gmail:{google_email}:{mid}"},
            queue="bulk",
        )
        enqueued += 1
    return {"status": "ok", "found": len(mids), "enqueued": enqueued, "duplicates": duplicates}


@celery_app.task(name="mailflow.sync_from_history")
def sync_from_history(*, user_key: str, google_email: str, history_id: int) -> dict:
    last = get_last_history_id(google_email)
    if last <= 0:
        set_last_history_id(google_email, history_id)
        return {"status": "initialized", "last_history_id": history_id}
    if history_id <= last:
        return {"status": "noop", "last_history_id": last, "history_id": history_id}

    try:
        mids, latest = history_list_message_ids(google_email=google_email, start_history_id=last, max_total=1000)
    except FileNotFoundError:
        ensure_gmail_watch(google_email=google_email)
        full_sync_recent_days(user_key=user_key, google_email=google_email, days=7)
        set_last_history_id(google_email, history_id)
        return {"status": "recovered_full_sync", "history_id": history_id, "previous_last": last}

    r = _redis()
    enqueued = 0
    duplicates = 0
    for mid in mids:
        idem_key = f"idem:gmail:{google_email}:{mid}"
        if not r.set(idem_key, "1", nx=True, ex=6 * 3600):
            duplicates += 1
            continue
        celery_app.send_task(
            "mailflow.ingest_and_analyze_gmail",
            kwargs={"user_key": user_key, "google_email": google_email, "provider_message_id": mid, "cache_key": f"gmail:{google_email}:{mid}"},
            queue="bulk" if len(mids) > 50 else "default",
        )
        enqueued += 1

    set_last_history_id(google_email, max(history_id, latest))
    ensure_gmail_watch(google_email=google_email)
    return {"status": "ok", "found": len(mids), "enqueued": enqueued, "duplicates": duplicates, "last_history_id": max(history_id, latest)}


@celery_app.task(name="mailflow.init_gmail_account")
def init_gmail_account(*, user_key: str, google_email: str) -> dict:
    ensure_gmail_watch(google_email=google_email)
    return full_sync_recent_days(user_key=user_key, google_email=google_email, days=7)


@celery_app.task(name="mailflow.renew_all_watches")
def renew_all_watches() -> dict:
    emails = list_connected_google_emails(limit=5000)
    renewed = 0
    for e in emails:
        res = ensure_gmail_watch(google_email=e)
        if res.get("renewed"):
            renewed += 1
    return {"status": "ok", "accounts": len(emails), "renewed": renewed}

@celery_app.task(name="mailflow.analyze_urgent")
def analyze_urgent(message_id: int) -> dict:
    return {"status": "queued", "priority": "urgent", "message_id": message_id}


@celery_app.task(name="mailflow.analyze_default")
def analyze_default(message_id: int) -> dict:
    return {"status": "queued", "priority": "default", "message_id": message_id}


@celery_app.task(name="mailflow.backfill")
def backfill(user_key: str) -> dict:
    return {"status": "queued", "priority": "bulk", "user_key": user_key}

