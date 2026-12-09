"""Chuyển VitaError/ValueError thành lỗi HTTP có mã chuẩn (Frappe không chạy local)."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import VitaError


class VitaApiError(frappe.ValidationError):  # type: ignore[misc]
    http_status_code = 400


def _raise(status: int, text: str) -> None:
    frappe.local.response["http_status_code"] = status
    err = VitaApiError(text)
    err.http_status_code = status
    raise err


def map_errors(fn: Callable[..., Any]) -> Callable[..., Any]:
    """VitaError -> HTTP theo `http_status` kèm mã; ValueError -> 400 ERR_INVALID_INPUT."""

    @functools.wraps(fn)
    def wrapper(*a: Any, **kw: Any) -> Any:
        try:
            return fn(*a, **kw)
        except VitaError as e:
            _raise(e.http_status, f"{e.code}: {e}")
        except ValueError as e:
            _raise(400, f"ERR_INVALID_INPUT: {e}")

    return wrapper
