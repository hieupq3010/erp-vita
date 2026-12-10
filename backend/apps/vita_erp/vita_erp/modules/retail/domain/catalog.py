"""Trình soạn khuyến mại + bảng giá niêm yết: kiểm hợp lệ và pha hiệu lực (hàm thuần)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any, cast

from vita_erp.modules.retail.domain.promo_stack import MODES
from vita_erp.vita_core.errors import VitaError

ZERO = Decimal(0)
HUNDRED = Decimal(100)
RUNNING, UPCOMING, EXPIRED, OFF = "RUNNING", "UPCOMING", "EXPIRED", "OFF"
PHASES = (RUNNING, UPCOMING, EXPIRED, OFF)
MAX_TIERS = 12


class CatalogError(VitaError):
    code = "ERR_CATALOG_INVALID"
    http_status = 422


def phase(enabled: bool, valid_from: date | None, valid_to: date | None, today: date) -> str:
    if not enabled:
        return OFF
    if valid_to and today > valid_to:
        return EXPIRED
    if valid_from and today < valid_from:
        return UPCOMING
    return RUNNING


def _pct(v: Any, label: str, lo: Decimal = ZERO, hi: Decimal = HUNDRED) -> Decimal:
    try:
        d = Decimal(str(v))
    except Exception as e:
        raise CatalogError(f"{label} must be a number") from e
    if not d.is_finite() or not lo <= d <= hi:
        raise CatalogError(f"{label} must be within {lo}..{hi}")
    return d


def validate_tiers(raw: Any) -> tuple[list[str] | None, list[dict[str, str]]]:
    """Bậc tích luỹ -> (SKU áp dụng hoặc None = mọi SKU, bậc). `min_bags` >= 0 tăng ngặt, tối đa 12 bậc."""
    data: Any = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or [])
    items: list[str] | None = None
    if isinstance(data, dict):  # dạng {"items": [...], "tiers": [...]}
        wrapper = cast("dict[str, Any]", data)
        items = [str(x) for x in cast("list[Any]", wrapper.get("items") or [])] or None
        data = cast("list[Any]", wrapper.get("tiers") or [])
    if not isinstance(data, list) or len(cast("list[Any]", data)) > MAX_TIERS:
        raise CatalogError(f"tiers must be a list of at most {MAX_TIERS}")
    out: list[dict[str, str]] = []
    last = Decimal(-1)
    for t in cast("list[Any]", data):
        tier = cast("dict[str, Any]", t or {})
        name = str(tier.get("name", "")).strip()
        mb = _pct(tier.get("min_bags"), "min_bags", ZERO, Decimal(10**9))
        if not name:
            raise CatalogError("tier name required")
        if mb <= last:
            raise CatalogError("tier min_bags must be strictly increasing")
        last = mb
        out.append({"name": name, "min_bags": format(mb.normalize(), "f")})
    return items, out


def tiers_json(items: list[str] | None, tiers: list[dict[str, str]]) -> str:
    if not tiers and not items:
        return ""
    body: Any = {"items": items, "tiers": tiers} if items else tiers
    return json.dumps(body, ensure_ascii=False)


def validate_promotion(f: dict[str, Any]) -> dict[str, Any]:
    """Giá trị số trả về dạng chuỗi Decimal (Frappe ép kiểu khi lưu): domain không dùng float."""
    title = str(f.get("title", "")).strip()
    if len(title) < 2 or len(title) > 140:
        raise CatalogError("title must be 2..140 characters")
    percent = _pct(f.get("percent", 0), "percent")
    mode = str(f.get("stacking_mode") or "COMPOUNDING")
    if mode not in MODES:
        raise CatalogError("unknown stacking_mode")
    cap = _pct(f.get("max_discount_cap", 50), "max_discount_cap")
    try:
        prio = int(f.get("priority", 10))
    except (TypeError, ValueError) as e:
        raise CatalogError("priority must be an integer") from e
    if not 0 <= prio <= 1000:
        raise CatalogError("priority must be within 0..1000")
    vf = _d(f.get("valid_from"))
    vt = _d(f.get("valid_to"))
    if vf and vt and vt < vf:
        raise CatalogError("valid_to before valid_from")
    items, tiers = validate_tiers(f.get("accumulation_tiers_json", f.get("tiers")))
    return {
        "title": title, "percent": str(percent), "stacking_mode": mode, "max_discount_cap": str(cap),
        "priority": prio, "valid_from": vf, "valid_to": vt,
        "accumulation_tiers_json": tiers_json(items, tiers),
    }  # fmt: skip


def _d(v: Any) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError as e:
        raise CatalogError("invalid date") from e


def validate_price(price: Any) -> Decimal:
    p = _pct(price, "price", ZERO, Decimal(10**10))
    if p != p.to_integral_value():
        raise CatalogError("price must be a whole VND amount")
    if p <= 0:
        raise CatalogError("price must be positive")
    return p
