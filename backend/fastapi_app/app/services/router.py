from __future__ import annotations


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

