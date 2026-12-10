"""Tiện ích dùng chung cho shim `frappe` (chỉ stdlib): _dict, ngày giờ, ép kiểu, JSON."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit


class _dict(dict):  # noqa: N801  (tên giữ như frappe._dict)
    """dict truy cập bằng thuộc tính; khoá thiếu trả None (giống frappe._dict)."""

    def __getattr__(self, key: str) -> Any:
        if key.startswith("__"):
            raise AttributeError(key)
        return self.get(key)

    def __setattr__(self, key: str, value: Any) -> None:
        self[key] = value

    def __delattr__(self, key: str) -> None:
        self.pop(key, None)

    def copy(self) -> _dict:
        return _dict(self)

    def __getstate__(self) -> dict[str, Any]:
        return dict(self)

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.update(state)


def cstr(v: Any) -> str:
    return "" if v is None else str(v)


def flt(v: Any, precision: int | None = None) -> float:
    try:
        out = float(v) if v not in (None, "") else 0.0
    except (TypeError, ValueError):
        out = 0.0
    return round(out, precision) if precision is not None else out


def cint(v: Any, default: int = 0) -> int:
    try:
        return int(float(v)) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def getdate(value: Any = None) -> dt.date:
    if value is None or value == "":
        return dt.date.today()
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = str(value).strip().replace("T", " ")
    return dt.date.fromisoformat(text[:10])


def get_datetime(value: Any = None) -> dt.datetime:
    if value is None or value == "":
        return dt.datetime.now()
    if isinstance(value, dt.datetime):
        return value
    if isinstance(value, dt.date):
        return dt.datetime(value.year, value.month, value.day)
    text = str(value).strip().replace("T", " ")
    if text.endswith("Z"):
        text = text[:-1]
    if len(text) <= 10:
        return dt.datetime.fromisoformat(text)
    return dt.datetime.fromisoformat(text)


def now_datetime() -> dt.datetime:
    return dt.datetime.now()


def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")


def nowdate() -> str:
    return dt.date.today().isoformat()


today = nowdate


def add_days(value: Any, days: int) -> dt.date:
    return getdate(value) + dt.timedelta(days=int(days))


def add_months(value: Any, months: int) -> dt.date:
    d = getdate(value)
    total = d.year * 12 + (d.month - 1) + int(months)
    year, month = divmod(total, 12)
    month += 1
    import calendar

    day = min(d.day, calendar.monthrange(year, month)[1])
    return dt.date(year, month, day)


def date_diff(a: Any, b: Any) -> int:
    return (getdate(a) - getdate(b)).days


def get_first_day(value: Any = None) -> dt.date:
    d = getdate(value)
    return d.replace(day=1)


def get_last_day(value: Any = None) -> dt.date:
    import calendar

    d = getdate(value)
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def sql_datetime(value: dt.datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S") + (
        f".{value.microsecond:06d}" if value.microsecond else ""
    )


def json_default(value: Any) -> Any:
    """Bộ tuần tự hoá JSON giống frappe.as_json: ngày giờ -> chuỗi, Decimal -> số."""
    if isinstance(value, dt.datetime):
        return sql_datetime(value)
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    if hasattr(value, "as_dict"):
        return value.as_dict()
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def as_json(value: Any, indent: int | None = None) -> str:
    return json.dumps(value, default=json_default, ensure_ascii=False, indent=indent)


def parse_json(value: Any) -> Any:
    """Như frappe.parse_json: chuỗi sai JSON ném ValueError; dict ngoài cùng thành _dict."""
    if isinstance(value, str):
        value = json.loads(value)
    if isinstance(value, dict):
        return _dict(value)
    return value


_CORS_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def cors_origin_allowed(origin: str) -> bool:
    """Chỉ origin http loopback khớp CHÍNH XÁC host (không startswith: `http://localhost.evil.com` bị loại)."""
    try:
        u = urlsplit(origin)
        u.port  # noqa: B018  # port sai -> ValueError
    except ValueError:
        return False
    return (
        u.scheme == "http"
        and u.hostname in _CORS_HOSTS
        and not u.username
        and not u.password
        and u.path in ("", "/")
        and not u.query
        and not u.fragment
        and origin.rstrip("/") == f"http://{u.netloc}"
    )
