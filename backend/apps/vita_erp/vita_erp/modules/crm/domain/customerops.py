"""Vận hành khách hàng (thuần): nhóm động, quyền sở hữu, đề nghị cập nhật dữ liệu nhạy cảm."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import cast

from vita_erp.vita_core.errors import InvalidArgumentError

from .party import canonical_phone, tax_key

MAX_RULES = 8
EXPIRING_DAYS = 7
IDLE_CARE_DAYS = 30
DEFAULT_OWNERSHIP_DAYS = 90

TEXT_OPS = ("eq", "neq", "contains")
NUM_OPS = ("eq", "neq", "gt", "gte", "lt", "lte")
# trường -> kiểu (T: chữ, N: số, B: có/không)
SEGMENT_FIELDS: Mapping[str, str] = {
    "customer_group": "T", "customer_type": "T", "territory": "T", "owner_user": "T",
    "has_tax_id": "B", "open_deals": "N", "won_amount": "N", "customer_age_days": "N",
    "idle_days": "N", "owned": "B",
}  # fmt: skip
FIELD_LABEL: Mapping[str, str] = {
    "customer_group": "Nhóm khách", "customer_type": "Loại khách", "territory": "Khu vực",
    "owner_user": "Người sở hữu", "has_tax_id": "Có mã số thuế", "open_deals": "Số deal đang mở",
    "won_amount": "Doanh số đã thắng", "customer_age_days": "Tuổi khách (ngày)",
    "idle_days": "Ngày chưa có hoạt động", "owned": "Đang có người sở hữu",
}  # fmt: skip


@dataclass(frozen=True)
class Rule:
    field: str
    op: str
    value: str | Decimal | bool


def _one_rule(item: object) -> Rule:
    if not isinstance(item, Mapping):
        raise InvalidArgumentError("Điều kiện không hợp lệ")
    row = cast("Mapping[str, object]", item)
    field, op, val = str(row.get("field", "")), str(row.get("op", "")), row.get("value")
    kind = SEGMENT_FIELDS.get(field)
    if kind is None:
        raise InvalidArgumentError(f"Trường không hỗ trợ: {field}")
    if kind == "B":
        if op != "eq":
            raise InvalidArgumentError("Trường có/không chỉ so sánh bằng")
        return Rule(field, op, str(val).lower() in ("1", "true", "yes", "có"))
    if kind == "N":
        if op not in NUM_OPS:
            raise InvalidArgumentError(f"Phép so sánh không hợp lệ: {op}")
        try:
            num = Decimal(str(val))
        except (InvalidOperation, ValueError):
            raise InvalidArgumentError(
                f"Giá trị số không hợp lệ cho {FIELD_LABEL[field]}"
            ) from None
        if not num.is_finite():
            raise InvalidArgumentError("Giá trị số không hợp lệ")
        return Rule(field, op, num)
    if op not in TEXT_OPS:
        raise InvalidArgumentError(f"Phép so sánh không hợp lệ: {op}")
    text = str(val or "").strip()
    if not text or len(text) > 100:
        raise InvalidArgumentError(f"Giá trị cho {FIELD_LABEL[field]} phải từ 1 đến 100 ký tự")
    return Rule(field, op, text)


def validate_rules(raw: object) -> tuple[Rule, ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise InvalidArgumentError("Điều kiện nhóm phải là danh sách")
    items = cast("Sequence[object]", raw)
    if not items:
        raise InvalidArgumentError("Nhóm cần ít nhất một điều kiện")
    if len(items) > MAX_RULES:
        raise InvalidArgumentError(f"Tối đa {MAX_RULES} điều kiện")
    return tuple(_one_rule(item) for item in items)


def _cmp(op: str, a: Decimal, b: Decimal) -> bool:
    return {"eq": a == b, "neq": a != b, "gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]


def rule_matches(rule: Rule, facts: Mapping[str, object]) -> bool:
    have = facts.get(rule.field)
    if have is None:
        return False  # thiếu dữ kiện không bao giờ khớp (kể cả `neq`)
    kind = SEGMENT_FIELDS[rule.field]
    if kind == "B":
        return bool(have) == bool(rule.value)
    if kind == "N":
        return _cmp(rule.op, Decimal(str(have)), Decimal(str(rule.value)))
    a, b = str(have).casefold(), str(rule.value).casefold()
    return {"eq": a == b, "neq": a != b, "contains": b in a}[rule.op]


def segment_matches(rules: Sequence[Rule], facts: Mapping[str, object]) -> bool:
    """Tất cả điều kiện (AND). Thêm điều kiện không bao giờ làm nhóm rộng ra."""
    return all(rule_matches(r, facts) for r in rules)


def rules_to_json(rules: Sequence[Rule]) -> list[dict[str, object]]:
    return [
        {
            "field": r.field,
            "op": r.op,
            "value": str(r.value) if isinstance(r.value, Decimal) else r.value,
        }
        for r in rules
    ]


# ---------------------------------------------------------------- quyền sở hữu
def default_valid_until(assigned_on: date, days: int = DEFAULT_OWNERSHIP_DAYS) -> date:
    if days <= 0:
        raise InvalidArgumentError("Thời hạn sở hữu phải > 0 ngày")
    return assigned_on + timedelta(days=days)


def ownership_state(valid_until: date | None, today: date, released: bool = False) -> str:
    """ACTIVE | EXPIRING (còn <= 7 ngày) | EXPIRED | RELEASED."""
    if released:
        return "RELEASED"
    if valid_until is None or valid_until < today:
        return "EXPIRED"
    return "EXPIRING" if (valid_until - today).days <= EXPIRING_DAYS else "ACTIVE"


def check_claim(active_owner: str | None, me: str, may_reassign: bool) -> None:
    """Nhận khách: chưa có chủ -> ai có quyền ghi cũng nhận; đã có chủ -> chỉ người có quyền duyệt giao lại."""
    if active_owner and active_owner != me and not may_reassign:
        raise InvalidArgumentError("Khách đã có người sở hữu; cần quản lý giao lại")


def care_reasons(state: str, idle_days: int | None, open_deals: int) -> list[str]:
    out: list[str] = []
    if state == "EXPIRING":
        out.append("Sắp hết hạn sở hữu")
    if idle_days is not None and idle_days >= IDLE_CARE_DAYS:
        out.append(f"{idle_days} ngày chưa có hoạt động")
    if open_deals == 0 and state in ("ACTIVE", "EXPIRING"):
        out.append("Chưa có deal đang mở")
    return out


# ---------------------------------------------------------------- đề nghị cập nhật dữ liệu nhạy cảm
SENSITIVE_FIELDS: Mapping[str, str] = {
    "tax_id": "Mã số thuế", "mobile_no": "Số điện thoại", "email_id": "Email", "customer_type": "Loại khách",
}  # fmt: skip
CUSTOMER_TYPES = ("Company", "Individual")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_change(field: str, old: str, new: str) -> str:
    """Chuẩn hoá giá trị mới; sai định dạng hoặc không đổi -> lỗi."""
    if field not in SENSITIVE_FIELDS:
        raise InvalidArgumentError("Trường này không thuộc nhóm dữ liệu nhạy cảm")
    value = " ".join(str(new or "").split())
    if not value:
        raise InvalidArgumentError("Giá trị mới không được để trống")
    if field == "mobile_no":
        phone = canonical_phone(value)
        if phone is None:
            raise InvalidArgumentError("Số điện thoại không hợp lệ")
        value = phone
    elif field == "tax_id":
        key = tax_key(value)
        if not key:
            raise InvalidArgumentError("Mã số thuế cần tối thiểu 10 chữ số")
        value = key
    elif field == "email_id" and not _EMAIL.match(value):
        raise InvalidArgumentError("Email không hợp lệ")
    elif field == "customer_type" and value not in CUSTOMER_TYPES:
        raise InvalidArgumentError("Loại khách phải là Company hoặc Individual")
    if value == " ".join(str(old or "").split()):
        raise InvalidArgumentError("Giá trị mới trùng giá trị hiện tại")
    return value


def check_decider(requester: str, decider: str) -> None:
    if requester == decider:
        raise InvalidArgumentError("Không được tự duyệt đề nghị của chính mình")
