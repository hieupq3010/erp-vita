"""Logic thuần của Shell (không I/O, không import frappe): tìm kiếm chung, ghim, cấu hình menu, mật khẩu."""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from .errors import InvalidArgumentError

MIN_QUERY = 2
MAX_QUERY = 100
MAX_PINS = 12
MAX_MENU_ITEMS = 80
MIN_PASSWORD = 10
ROUTE_RE = re.compile(r"^/vita/[a-z0-9][a-z0-9/_-]{0,80}$")
APP_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")
MAX_NOTE = 2000
PREF_KEYS = frozenset({"pinned_apps", "bio", "avatar"})
AVATAR_MAX_BYTES = 256 * 1024
_AVATAR_MAGIC: tuple[tuple[bytes, str], ...] = (
    (bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]), "image/png"),
    (bytes([0xFF, 0xD8, 0xFF]), "image/jpeg"),
)


@dataclass(frozen=True)
class SearchSource:
    """Một nguồn tìm kiếm: DocType, module quyết định, trường hiển thị/tìm, mẫu route."""

    key: str
    label: str
    doctype: str
    module: str
    title_field: str
    search_fields: tuple[str, ...]
    route: str
    subtitle_field: str = ""


def clean_query(q: str) -> str:
    text = " ".join((q or "").split())[:MAX_QUERY]
    if len(text) < MIN_QUERY:
        raise InvalidArgumentError("Nhập ít nhất 2 ký tự để tìm")
    return text


def escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def score_hit(query: str, title: str) -> int:
    """Điểm xếp hạng: khớp đúng > bắt đầu bằng > chứa; càng ngắn càng gần chính xác."""
    q, t = query.casefold(), (title or "").casefold()
    if not t:
        return 0
    if t == q:
        return 100
    if t.startswith(q):
        return 80 - min(len(t) - len(q), 30)
    if q in t:
        return 50 - min(t.index(q), 30)
    return 10


def rank_hits(query: str, hits: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """Sắp xếp ổn định theo điểm giảm dần; hòa điểm giữ thứ tự nguồn."""
    scored = [(score_hit(query, str(h.get("title", ""))), i, dict(h)) for i, h in enumerate(hits)]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [h for _s, _i, h in scored]


def normalize_pins(pins: Sequence[object], valid_ids: Sequence[str] | None = None) -> list[str]:
    out: list[str] = []
    allowed = set(valid_ids) if valid_ids is not None else None
    for p in pins:
        s = str(p)
        if not APP_ID_RE.match(s) or s in out:
            continue
        if allowed is not None and s not in allowed:
            continue
        out.append(s)
    return out[:MAX_PINS]


def validate_menu(
    items: Sequence[object], mobile_pins: Sequence[object]
) -> tuple[list[dict[str, object]], list[str]]:
    """Cấu hình menu theo vị trí: [{route, hidden}] có thứ tự. Chỉ nhận route /vita/..., không trùng.

    FE chỉ áp lên các mục sẵn có của app (giao với menu thật) nên mục lạ không tạo được menu mới.
    """
    if len(items) > MAX_MENU_ITEMS:
        raise InvalidArgumentError("Quá nhiều mục menu")
    seen: set[str] = set()
    clean: list[dict[str, object]] = []
    for it in items:
        if not isinstance(it, Mapping):
            raise InvalidArgumentError("Mục menu không hợp lệ")
        row = cast("Mapping[str, object]", it)
        route = str(row.get("route", ""))
        if not ROUTE_RE.match(route) or route in seen:
            raise InvalidArgumentError(f"Route menu không hợp lệ: {route[:40]}")
        seen.add(route)
        clean.append({"route": route, "hidden": bool(row.get("hidden"))})
    pins = [str(p) for p in mobile_pins if ROUTE_RE.match(str(p))]
    pins = [p for i, p in enumerate(pins) if p not in pins[:i]][:5]
    return clean, pins


def password_problem(new: str, old: str, user: str) -> str | None:
    """Trả lý do mật khẩu mới không đạt, hoặc None."""
    if len(new) < MIN_PASSWORD:
        return f"Mật khẩu mới tối thiểu {MIN_PASSWORD} ký tự"
    if new == old:
        return "Mật khẩu mới phải khác mật khẩu hiện tại"
    local = user.split("@")[0].casefold()
    if len(local) >= 3 and local in new.casefold():
        return "Mật khẩu không được chứa tên đăng nhập"
    if new.isdigit() or new.isalpha():
        return "Mật khẩu cần gồm cả chữ và số"
    return None


def clean_profile(fields: Mapping[str, object]) -> dict[str, str]:
    """Hồ sơ tự sửa: chỉ SĐT và giới thiệu; SĐT 8-15 chữ số."""
    out: dict[str, str] = {}
    if "mobile_no" in fields:
        phone = re.sub(r"[\s().-]", "", str(fields["mobile_no"] or ""))
        if phone and not re.fullmatch(r"\+?\d{8,15}", phone):
            raise InvalidArgumentError("Số điện thoại không hợp lệ")
        out["mobile_no"] = phone
    if "bio" in fields:
        out["bio"] = " ".join(str(fields["bio"] or "").split())[:300]
    return out


def clean_avatar(content_b64: object) -> str:
    """Ảnh đại diện: base64 -> data URL. Chỉ PNG/JPEG/WebP (nhận bằng byte đầu, KHÔNG tin tên/loại do client gửi), <= 256 KB."""
    text = re.sub(r"\s+", "", str(content_b64 or ""))
    if "," in text[:80] and text.startswith("data:"):
        text = text.split(",", 1)[1]
    if not text:
        raise InvalidArgumentError("Chưa chọn ảnh")
    if len(text) > AVATAR_MAX_BYTES * 4 // 3 + 8:
        raise InvalidArgumentError("Ảnh quá lớn (tối đa 256 KB)")
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise InvalidArgumentError("Ảnh không hợp lệ") from None
    if len(raw) > AVATAR_MAX_BYTES:
        raise InvalidArgumentError("Ảnh quá lớn (tối đa 256 KB)")
    mime = next((m for sig, m in _AVATAR_MAGIC if raw.startswith(sig)), "")
    if not mime and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        mime = "image/webp"
    if not mime:
        raise InvalidArgumentError("Chỉ nhận ảnh PNG, JPEG hoặc WebP")
    return f"data:{mime};base64,{text}"


def clean_note(content: object) -> str:
    """Ghi chú trao đổi: văn bản thuần 1..MAX_NOTE ký tự, bỏ thẻ HTML thô."""
    text = re.sub(r"<[^>]*>", "", str(content or "")).strip()
    if not text:
        raise InvalidArgumentError("Nội dung trao đổi không được để trống")
    if len(text) > MAX_NOTE:
        raise InvalidArgumentError(f"Nội dung tối đa {MAX_NOTE} ký tự")
    return text
