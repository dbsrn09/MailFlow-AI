from __future__ import annotations

import os
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from .db import get_conn
from .context_builder import ContextBuilder
from .profile_context import load_profile_hint_by_user_key
from .llm_client import generate_universal
from .embeddings import embed, embedding_dim, vector_literal
from .vector_store import upsert_embedding


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_EQUIP_RE = re.compile(r"\b([A-Z]{1,3}-\d{2,5})\b")
_YIELD_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%")
_ERR_RE = re.compile(r"\b(E\d{3,6}|ERR-\d{3,6})\b", re.IGNORECASE)


def clean_text(raw_body: str) -> str:
    if not raw_body:
        return ""
    txt = _TAG_RE.sub(" ", raw_body)
    txt = txt.replace("\u00a0", " ")
    return _WS_RE.sub(" ", txt).strip()


def route_industry_intent(subject: str, body: str) -> tuple[str, str]:
    s = (subject or "").lower()
    b = (body or "").lower()
    text = f"{s} {b}"

    if any(k in text for k in ["yield", "수율", "lot", "wafer", "fab", "설비", "라인"]):
        if any(k in text for k in ["error", "오류", "에러", "alarm", "알람", "fail", "불량"]):
            return "semiconductor", "incident"
        return "semiconductor", "report"

    if any(k in text for k in ["점검", "유지보수", "장애", "장비", "cmms"]):
        return "maintenance", "request"

    if any(k in text for k in ["order", "주문", "배송", "반품", "환불", "sku"]):
        return "commerce", "order"

    return "general", "info"


def heuristic_extract(industry: str, clean_body: str) -> dict[str, Any]:
    body = clean_body or ""
    out: dict[str, Any] = {}

    equip = _EQUIP_RE.search(body)
    if equip:
        out["equipment_id"] = equip.group(1)

    y = _YIELD_RE.search(body)
    if y:
        out["yield"] = float(y.group(1))

    err = _ERR_RE.search(body)
    if err:
        out["error_code"] = err.group(1).upper()

    return out


def validate_extracted(industry: str, intent: str, extracted: dict[str, Any]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []

    if industry == "semiconductor":
        y = extracted.get("yield")
        if y is not None:
            try:
                yf = float(y)
                if yf < 0 or yf > 100:
                    errors.append({"field": "yield", "code": "range", "message": "수율이 0~100 범위를 벗어났다"})
            except Exception:
                errors.append({"field": "yield", "code": "type", "message": "수율이 숫자가 아니다"})

        equip = extracted.get("equipment_id", "")
        if equip and not _EQUIP_RE.search(str(equip)):
            errors.append({"field": "equipment_id", "code": "format", "message": "설비 번호 형식이 예상과 다르다"})

        code = extracted.get("error_code", "")
        if code and not _ERR_RE.search(str(code)):
            errors.append({"field": "error_code", "code": "format", "message": "에러 코드 형식이 예상과 다르다"})

    if industry == "maintenance":
        code = extracted.get("error_code", "")
        if code and not _ERR_RE.search(str(code)):
            errors.append({"field": "error_code", "code": "format", "message": "에러 코드 형식이 예상과 다르다"})

    return errors


def _validate_evidence(*, clean_body: str, entities: list[dict[str, Any]]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    body = clean_body or ""
    for e in entities or []:
        key = str(e.get("key") or "").strip()
        evidence = str(e.get("evidence") or "").strip()
        if not key:
            errors.append({"field": "entities", "code": "schema", "message": "entity key가 비어있다"})
            continue
        if not evidence:
            errors.append({"field": key, "code": "evidence_missing", "message": "근거가 비어있다"})
            continue
        if evidence not in body:
            errors.append({"field": key, "code": "evidence_not_found", "message": "근거가 본문에 존재하지 않는다"})
    return errors


def _validate_action_items(*, clean_body: str, action_items: list[dict[str, Any]]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    body = clean_body or ""
    now_kst = datetime.now(timezone(timedelta(hours=9)))

    holidays = {x.strip() for x in (os.environ.get("HOLIDAYS_KST", "") or "").split(",") if x.strip()}

    for idx, item in enumerate(action_items or []):
        t = str(item.get("type") or "").strip()
        payload = dict(item.get("payload") or {})
        evidence = str(item.get("evidence") or "").strip()

        if not evidence:
            errors.append({"field": f"action_items[{idx}]", "code": "evidence_missing", "message": "액션 근거가 비어있다"})
        elif evidence not in body:
            errors.append({"field": f"action_items[{idx}]", "code": "evidence_not_found", "message": "액션 근거가 본문에 존재하지 않는다"})

        if t == "schedule_meeting":
            start_iso = str(payload.get("start_iso") or "")
            end_iso = str(payload.get("end_iso") or "")
            if not start_iso or not end_iso:
                errors.append({"field": f"action_items[{idx}].payload", "code": "schema", "message": "start_iso/end_iso가 필요하다"})
                continue
            try:
                start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
                end = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
            except Exception:
                errors.append({"field": f"action_items[{idx}].payload", "code": "format", "message": "ISO-8601 파싱 실패이다"})
                continue
            if start.tzinfo is None or end.tzinfo is None:
                errors.append({"field": f"action_items[{idx}].payload", "code": "timezone", "message": "타임존 오프셋이 필요하다"})
                continue

            start_kst = start.astimezone(timezone(timedelta(hours=9)))
            end_kst = end.astimezone(timezone(timedelta(hours=9)))
            if end_kst <= start_kst:
                errors.append({"field": f"action_items[{idx}].payload", "code": "range", "message": "end가 start보다 빠르다"})
            if start_kst < now_kst:
                errors.append({"field": f"action_items[{idx}].payload", "code": "past", "message": "시작 시간이 과거이다"})
            if start_kst > now_kst + timedelta(days=365):
                errors.append({"field": f"action_items[{idx}].payload", "code": "future", "message": "시작 시간이 비정상적으로 멀다"})

            d = start_kst.date()
            if d.weekday() >= 5:
                errors.append({"field": f"action_items[{idx}].payload", "code": "holiday", "message": "주말이다"})
            if d.isoformat() in holidays:
                errors.append({"field": f"action_items[{idx}].payload", "code": "holiday", "message": "휴무일이다"})

    return errors


def _universal_prompt(*, subject: str, from_email: str, clean_body: str, profile_domain: str, context: dict[str, Any]) -> str:
    now_kst = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    return f"""
너는 비정형 이메일을 정형화된 비즈니스 액션으로 바꾸는 미들웨어의 분석 엔진이다.
도메인을 하드코딩하지 말고, 입력 맥락을 기반으로 Industry와 Intent를 스스로 만든다.
반드시 JSON만 출력한다. 추가 텍스트는 금지이다.

## 입력
- Current_Time: {now_kst} (KST)
- From: {from_email}
- Subject: {subject}
- User profile hint (선택 힌트이다): {profile_domain}
- Context.state (SQL 최종 요약 우선이다): {json.dumps(context.get("state", []), ensure_ascii=False)}
- Context.vector_hits (의미 기반 히트이다): {json.dumps(context.get("vector_hits", []), ensure_ascii=False)}
- Body(clean text):
{clean_body[:8000]}

## 출력 JSON 스키마
{{
  "industry": "string",
  "intent": "string",
  "summary": "string",
  "insight": "string",
  "confidence": 0.0,
  "entities": [
    {{"key":"string","value": "string|number|boolean|null","evidence":"본문의 짧은 인용문"}}
  ],
  "action_items": [
    {{"type":"send_reply|schedule_meeting|other","title":"string","payload":{{}},"confidence":0.0,"evidence":"본문의 짧은 인용문"}}
  ]
}}

## 규칙
- entities는 핵심 5개 내외로 제한한다.
- evidence는 반드시 본문에서 그대로 복사한 짧은 구절이다.
- 숫자는 가능하면 number로 준다.
- confidence는 0~1 범위이다.
- action_items는 3개를 생성한다. 실제 실행이 가능한 형태로 payload를 구성한다.
- schedule_meeting payload는 반드시 start_iso/end_iso를 RFC3339(예: 2026-03-19T15:00:00+09:00)로 포함한다.
""".strip()


def _mock_universal(*, subject: str, from_email: str, clean_body: str, context: dict[str, Any]) -> dict[str, Any]:
    industry, intent = route_industry_intent(subject, clean_body)
    extracted = heuristic_extract(industry, clean_body)
    entities: list[dict[str, Any]] = []

    for k, v in extracted.items():
        evidence = ""
        if k == "yield":
            m = _YIELD_RE.search(clean_body)
            evidence = m.group(0) if m else ""
        if k == "equipment_id":
            m = _EQUIP_RE.search(clean_body)
            evidence = m.group(1) if m else ""
        if k == "error_code":
            m = _ERR_RE.search(clean_body)
            evidence = m.group(1) if m else ""
        entities.append({"key": k, "value": v, "evidence": evidence})

    summary = (clean_body[:180] + "...") if len(clean_body) > 180 else clean_body
    insight = "상태 요약을 우선 참조해 연계 가능성을 평가한다"
    action_items = [
        {"type": "send_reply", "title": "답장 초안 작성", "payload": {"to": from_email, "subject": subject, "body": ""}, "confidence": 0.6, "evidence": subject[:40]},
        {"type": "other", "title": "티켓 생성(권고)", "payload": {"priority": "high" if intent in ["incident", "request"] else "normal"}, "confidence": 0.6, "evidence": subject[:40]},
        {
            "type": "schedule_meeting",
            "title": "후속 일정 등록",
            "payload": {"title": subject, "start_iso": "", "end_iso": ""},
            "confidence": 0.5,
            "evidence": "내일",
        },
    ]

    confidence = 0.55 + (0.1 if extracted else 0.0)
    return {
        "industry": industry,
        "intent": intent,
        "summary": summary,
        "insight": insight,
        "confidence": min(confidence, 0.85),
        "entities": entities[:5],
        "action_items": action_items[:3],
        "_context": context,
    }


def make_cache_key(*parts: str) -> str:
    raw = "|".join([p.strip().lower() for p in parts if p is not None])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def get_cache(cache_key: str) -> dict[str, Any] | None:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT result, expires_at FROM mailflow_llmcache WHERE cache_key=%s", (cache_key,))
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


def insert_analysis(
    *,
    message_id: int,
    industry: str,
    intent: str,
    confidence: float,
    status: str,
    extracted_data: dict[str, Any],
    validation_errors: list[dict[str, str]],
    model_name: str,
    prompt_version: str,
) -> int:
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO mailflow_emailanalysis
                  (message_id, industry, intent, confidence, extracted_data, validation_errors, status, model_name, prompt_version, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (message_id, industry, intent, confidence, extracted_data, validation_errors, status, model_name, prompt_version, now),
            )
            row = cur.fetchone()
            return int(row["id"])


def fetch_message(message_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id, provider_message_id, subject, from_email, raw_body FROM mailflow_emailmessage WHERE id=%s",
                (message_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise ValueError("message가 존재하지 않는다")
            return dict(row)


def run_analysis(*, user_key: str, message_id: int, cache_key: str) -> dict[str, Any]:
    msg = fetch_message(message_id)
    clean = clean_text(str(msg.get("raw_body", "")))
    subject = str(msg.get("subject", ""))
    from_email = str(msg.get("from_email", ""))
    provider_message_id = str(msg.get("provider_message_id", ""))

    if provider_message_id:
        model, vec = embed(f"{subject}\n{clean}")
        upsert_embedding(
            user_key=user_key,
            message_id=message_id,
            provider_message_id=provider_message_id,
            text=(clean[:2000] if clean else subject) or "",
            embedding_literal=vector_literal(vec),
            dim=embedding_dim(),
        )

    cached = get_cache(cache_key)
    if cached is not None:
        analysis_id = insert_analysis(
            message_id=message_id,
            industry=str(cached.get("industry", "")),
            intent=str(cached.get("intent", "")),
            confidence=float(cached.get("confidence", 0.0)),
            status=str(cached.get("status", "PENDING_REVIEW")),
            extracted_data=dict(cached.get("extracted_data", {})),
            validation_errors=list(cached.get("validation_errors", [])),
            model_name=str(cached.get("model_name", "cache")),
            prompt_version=str(cached.get("prompt_version", "cache")),
        )
        log_usage(
            user_key=user_key,
            message_id=message_id,
            event_type="analysis_cache_hit",
            model_tier="none",
            tokens_in=0,
            tokens_out=0,
            cost_usd_micros=0,
        )
        return {"analysis_id": analysis_id, "cache_hit": True}

    profile = load_profile_hint_by_user_key(user_key)

    coarse_industry, coarse_intent = route_industry_intent(subject, clean)
    context_bundle = ContextBuilder(
        user_key=user_key,
        from_email=from_email,
        industry=coarse_industry,
        intent=coarse_intent,
        query_text=f"{subject}\n{clean}",
    ).build()
    context = {"state": context_bundle.state, "vector_hits": context_bundle.vector_hits}

    provider = (os.environ.get("LLM_PROVIDER", "mock") or "mock").lower().strip()
    if provider == "mock":
        out = _mock_universal(subject=subject, from_email=from_email, clean_body=clean, context=context)
        model_name = "mock-universal"
        prompt_version = "v1"
    else:
        prompt = _universal_prompt(
            subject=subject,
            from_email=from_email,
            clean_body=clean,
            profile_domain=profile.business_domain,
            context=context,
        )
        res = generate_universal(prompt)
        out = res.output
        out["_context"] = context
        model_name = res.model_name
        prompt_version = res.prompt_version

    industry = str(out.get("industry") or "")
    intent = str(out.get("intent") or "")
    entities = list(out.get("entities") or [])
    extracted = {str(e.get("key")): e.get("value") for e in entities if e.get("key")}

    validation_errors: list[dict[str, str]] = []
    validation_errors.extend(_validate_evidence(clean_body=clean, entities=entities))
    validation_errors.extend(validate_extracted(industry, intent, extracted))
    action_items = list(out.get("action_items") or [])[:3]
    validation_errors.extend(_validate_action_items(clean_body=clean, action_items=action_items))

    confidence_raw = out.get("confidence")
    try:
        confidence = float(confidence_raw) if confidence_raw is not None else 0.0
    except Exception:
        confidence = 0.0
    if confidence <= 0:
        confidence = 0.5
    confidence = min(max(confidence, 0.0), 0.99)

    status = "CONFIRMED" if confidence >= 0.8 and not validation_errors else "PENDING_REVIEW"

    extracted_data = {
        "summary": out.get("summary", ""),
        "insight": out.get("insight", ""),
        "entities": entities[:5],
        "action_items": action_items,
        "_context": context,
    }

    analysis_id = insert_analysis(
        message_id=message_id,
        industry=industry,
        intent=intent,
        confidence=confidence,
        status=status,
        extracted_data=extracted_data,
        validation_errors=validation_errors,
        model_name=model_name,
        prompt_version=prompt_version,
    )

    log_usage(
        user_key=user_key,
        message_id=message_id,
        event_type="analysis",
        model_tier="universal",
        tokens_in=0,
        tokens_out=64,
        cost_usd_micros=0,
    )

    set_cache(
        cache_key,
        {
            "industry": industry,
            "intent": intent,
            "confidence": confidence,
            "status": status,
            "extracted_data": extracted_data,
            "validation_errors": validation_errors,
            "model_name": model_name,
            "prompt_version": prompt_version,
        },
        ttl_seconds=86400,
    )

    return {"analysis_id": analysis_id, "cache_hit": False, "industry": industry, "intent": intent, "status": status}

