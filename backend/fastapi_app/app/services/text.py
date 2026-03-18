import re


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_text(raw_body: str) -> str:
    if not raw_body:
        return ""
    txt = _TAG_RE.sub(" ", raw_body)
    txt = txt.replace("\u00a0", " ")
    txt = _WS_RE.sub(" ", txt).strip()
    return txt


def looks_like_business_email(subject: str, body: str) -> bool:
    s = (subject or "").lower()
    b = (body or "").lower()

    noise = ["newsletter", "unsubscribe", "광고", "프로모션", "marketing", "no-reply", "noreply", "do-not-reply"]
    if any(k in s or k in b for k in noise):
        return False

    business_hints = ["오류", "에러", "error", "장애", "긴급", "주문", "order", "견적", "invoice", "납기", "점검", "유지보수"]
    return any(k in s or k in b for k in business_hints)

