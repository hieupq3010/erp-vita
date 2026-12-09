# ruff: noqa: E501
"""Chuẩn hoá tên/SĐT/MST và đối chiếu trùng khách (thuần, không I/O)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from vita_erp.vita_core.errors import InvalidArgumentError

# Tiền tố công ty bị bỏ khi so tên (đã bỏ dấu, chữ thường). Thử cụm dài trước.
_PREFIXES: tuple[tuple[str, ...], ...] = (
    ("cong", "ty"), ("benh", "vien"), ("co", "phan"), ("tnhh",), ("ctcp",), ("cty",), ("cp",), ("bv",),
)  # fmt: skip
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")


def normalize_name(name: str) -> str:
    """Tên chuẩn hoá để so trùng: bỏ dấu, thường, bỏ tiền tố Công ty/CP/TNHH/CTCP/Cty/BV/Bệnh viện."""
    tokens = [t for t in _NON_ALNUM.split(strip_accents(name).lower()) if t]
    changed = True
    while changed and tokens:
        changed = False
        for prefix in _PREFIXES:
            n = len(prefix)
            if len(tokens) > n and tuple(tokens[:n]) == prefix:
                tokens = tokens[n:]
                changed = True
                break
    return " ".join(tokens)


def digits_only(raw: str) -> str:
    return "".join(c for c in raw if c.isdigit())


def canonical_phone(raw: str) -> str | None:
    """SĐT dạng `0xxxxxxxxx` (+84/84 -> 0); hợp lệ khi 10-11 số hoặc đầu 1800/1900. Sai -> None."""
    d = digits_only(raw)
    if d.startswith("84") and len(d) in (11, 12):
        d = "0" + d[2:]
    if d.startswith(("1800", "1900")) and len(d) >= 8:
        return d
    if d.startswith("0") and len(d) in (10, 11):
        return d
    return None


def phone_key(raw: str) -> str:
    """9 số cuối khi có >= 8 chữ số; ngược lại rỗng (không dùng để so trùng)."""
    d = digits_only(raw)
    return d[-9:] if len(d) >= 8 else ""


def tax_key(raw: str) -> str:
    """MST chỉ so khi có >= 10 chữ số."""
    d = digits_only(raw)
    return d if len(d) >= 10 else ""


@dataclass(frozen=True)
class Party:
    id: str
    name: str
    phone: str = ""
    tax_id: str = ""


@dataclass(frozen=True)
class DuplicateMatch:
    party_id: str
    reasons: tuple[str, ...]  # tập con của ("name", "phone", "tax_id")


def find_duplicates(
    name: str, phone: str, tax_id: str, existing: Sequence[Party], limit: int = 10
) -> tuple[DuplicateMatch, ...]:
    """Khách trùng theo tên chuẩn hoá, SĐT 9 số cuối (>=8 số), MST >=10 số. Thứ tự ổn định theo id."""
    n, p, t = normalize_name(name), phone_key(phone), tax_key(tax_id)
    out: list[DuplicateMatch] = []
    for party in sorted(existing, key=lambda x: x.id):
        reasons: list[str] = []
        if n and normalize_name(party.name) == n:
            reasons.append("name")
        if p and phone_key(party.phone) == p:
            reasons.append("phone")
        if t and tax_key(party.tax_id) == t:
            reasons.append("tax_id")
        if reasons:
            out.append(DuplicateMatch(party.id, tuple(reasons)))
    return tuple(out[:limit])


def require_text(value: str, label: str, max_len: int) -> str:
    v = value.strip()
    if not v:
        raise InvalidArgumentError(f"{label} không được để trống")
    if len(v) > max_len:
        raise InvalidArgumentError(f"{label} tối đa {max_len} ký tự")
    return v
