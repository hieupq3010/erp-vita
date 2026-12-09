"""Câu SQL khoá hàng (thuần): luôn `ORDER BY name` + `FOR UPDATE` để thứ tự khoá cố định.

Hai giao dịch cùng khoá một tập dòng theo cùng thứ tự thì không thể chờ vòng tròn (deadlock).
Quy ước dùng: khoá TRƯỚC, đọc tồn/đã giữ SAU, trong cùng giao dịch.
"""

from __future__ import annotations

import re

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DOCTYPE = re.compile(r"[A-Za-z][A-Za-z0-9 _-]*")


def lock_rows_sql(doctype: str, where_column: str) -> str:
    """`select name from tab<doctype> where <col> = %s order by name for update`.

    Tên DocType/cột kiểm bằng regex (không nhận từ người dùng, chỉ chặn lỗi gõ nhầm làm hỏng SQL).
    """
    if not _DOCTYPE.fullmatch(doctype) or not _IDENT.fullmatch(where_column):
        raise ValueError("invalid doctype or column for lock query")
    return f"select name from `tab{doctype}` where `{where_column}` = %s order by name for update"  # noqa: S608


LOCK_BATCHES_OF_ITEM = lock_rows_sql("Batch", "item")
LOCK_RESERVATIONS_OF_DOC = lock_rows_sql("Vita Stock Reservation", "reserved_for")
