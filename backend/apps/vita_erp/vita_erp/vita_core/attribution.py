"""Quy tắc thuần cho nhãn giữ chỗ (`reserved_for`) và số lượng đầu vào của API giữ chỗ.

`reserved_for` là khoá liên kết giữ chỗ với chứng từ (tên Sales Order/Báo giá, hoặc email người
giữ khi không gắn chứng từ). Nó phải có giá trị, ngắn và chỉ gồm ký tự an toàn để không bị dùng làm
nhãn tuỳ ý (dò chứng từ người khác, chèn ký tự điều khiển vào log/audit).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from .errors import InvalidArgumentError

MAX_RESERVED_FOR = 140  # bằng độ dài tên tối đa của Frappe
_RESERVED_FOR_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_:/.#@+-]*")


def clean_reserved_for(value: Any) -> str:
    """Nhãn giữ chỗ hợp lệ: không rỗng, <= 140 ký tự, bắt đầu bằng chữ/số, chỉ `A-Za-z0-9_:/.#@+-`.

    Không tự sửa (không cắt, không đổi): nhãn sai bị từ chối để người gọi biết mà nhập lại.
    """
    text = str(value if value is not None else "").strip()
    if not text:
        raise InvalidArgumentError("reserved_for is required")
    if len(text) > MAX_RESERVED_FOR or not _RESERVED_FOR_OK.fullmatch(text):
        raise InvalidArgumentError("reserved_for has an invalid format")
    return text


def parse_qty(value: Any) -> Decimal:
    """Số lượng dương hữu hạn; NaN/Infinity/chuỗi rác/<= 0 -> InvalidArgumentError (400)."""
    try:
        qty = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as e:
        raise InvalidArgumentError("qty is not a number") from e
    if not qty.is_finite() or qty <= 0:
        raise InvalidArgumentError("qty must be a positive finite number")
    return qty
