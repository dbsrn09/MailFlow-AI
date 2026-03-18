from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ValidationErrorItem:
    field: str
    code: str
    message: str


_EQUIP_RE = re.compile(r"\b([A-Z]{1,3}-\d{2,5})\b")
_YIELD_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%")
_ERR_RE = re.compile(r"\b(E\d{3,6}|ERR-\d{3,6})\b", re.IGNORECASE)


def validate_extracted(industry: str, intent: str, extracted: dict[str, Any]) -> list[dict[str, str]]:
    errors: list[ValidationErrorItem] = []

    if industry == "semiconductor":
        y = extracted.get("yield")
        if y is not None:
            try:
                yf = float(y)
                if yf < 0 or yf > 100:
                    errors.append(ValidationErrorItem("yield", "range", "수율이 0~100 범위를 벗어났다"))
            except Exception:
                errors.append(ValidationErrorItem("yield", "type", "수율이 숫자가 아니다"))

        equip = extracted.get("equipment_id", "")
        if equip and not _EQUIP_RE.search(str(equip)):
            errors.append(ValidationErrorItem("equipment_id", "format", "설비 번호 형식이 예상과 다르다"))

        code = extracted.get("error_code", "")
        if code and not _ERR_RE.search(str(code)):
            errors.append(ValidationErrorItem("error_code", "format", "에러 코드 형식이 예상과 다르다"))

    if industry == "maintenance":
        code = extracted.get("error_code", "")
        if code and not _ERR_RE.search(str(code)):
            errors.append(ValidationErrorItem("error_code", "format", "에러 코드 형식이 예상과 다르다"))

    return [{"field": e.field, "code": e.code, "message": e.message} for e in errors]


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

