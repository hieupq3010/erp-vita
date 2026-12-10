"""Phân tích đầu ra LLM cho "AI Đọc PDF Thầu" và "AI Bóc tách Công văn": chỉ nhận trường hợp lệ, không crash.

Đầu ra của LLM là dữ liệu không tin cậy: số lượng đi qua Decimal, ngày kiểm ISO, trường lạ bị bỏ.
Người dùng luôn xem lại rồi mới áp dụng; không có ghi tự động.
"""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, cast

_JSON_BLOCK = re.compile(r"\{.*\}", re.S)
MAX_ITEMS = 200
MAX_TEXT = 200


def _load(text: str) -> dict[str, Any]:
    m = _JSON_BLOCK.search(text or "")
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return {}
    return cast(dict[str, Any], data) if isinstance(data, dict) else {}


def _str(v: Any) -> str:
    return v.strip()[:MAX_TEXT] if isinstance(v, str) else ""


def _date(v: Any) -> str:
    if not isinstance(v, str):
        return ""
    try:
        return date.fromisoformat(v.strip()[:10]).isoformat()
    except ValueError:
        return ""


def _qty(v: Any) -> str | None:
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        return None
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except InvalidOperation:
        return None
    return str(d) if d.is_finite() and d > 0 else None


def _items(raw: Any, keys: tuple[str, ...]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return out
    for entry in cast(list[Any], raw)[:MAX_ITEMS]:
        if not isinstance(entry, dict):
            continue
        r = cast(dict[str, Any], entry)
        q = _qty(r.get("qty"))
        name = _str(r.get("item")) or _str(r.get("name"))
        if q is None or not name:
            continue
        row = {"item": name, "qty": q}
        for k in keys:
            v = r.get(k)
            row[k] = _str(v) if k != "unit_price" else (_qty(v) or "")
        out.append(row)
    return out


def parse_contract(text: str) -> dict[str, Any]:
    """Điều khoản hợp đồng thầu: số HĐ, thời hạn, chuẩn hạn dùng, danh mục hàng trúng thầu."""
    d = _load(text)
    months = _qty(d.get("min_shelf_life_months"))
    ratio = _qty(d.get("min_shelf_life_ratio"))
    return {
        "contract_no": _str(d.get("contract_no")),
        "bid_decision_no": _str(d.get("bid_decision_no")),
        "start_date": _date(d.get("start_date")),
        "end_date": _date(d.get("end_date")),
        "min_shelf_life_months": months or "",
        "min_shelf_life_ratio": ratio if ratio is not None and Decimal(ratio) <= 1 else "",
        "delivery_sla_days": _qty(d.get("delivery_sla_days")) or "",
        "items": _items(d.get("items"), ("unit_price",)),
    }


def parse_dispatch(text: str) -> dict[str, Any]:
    """Công văn gọi hàng: số công văn, ngày giao, danh sách mặt hàng + số lượng."""
    d = _load(text)
    return {
        "doc_ref": _str(d.get("doc_ref")),
        "delivery_date": _date(d.get("delivery_date")),
        "items": _items(d.get("items"), ()),
    }
