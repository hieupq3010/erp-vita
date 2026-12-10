"""Quản trị ma trận quyền theo vị trí (thuần): kiểm hợp lệ, kế hoạch upsert, tuần tự hoá cache.

Ngữ nghĩa deny-by-default: không có dòng = không có quyền. Mỗi dòng phải nêu rõ module, hành động
và ít nhất một phạm vi; không có ký tự đại diện, không có "phạm vi rỗng = tất cả".
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import rbac
from .errors import InvalidArgumentError, InvalidGrantError
from .registry import ALL_MODULES

ADMIN_ROLE = "System Manager"
MAX_GRANTS = len(ALL_MODULES) * len(rbac.ACTIONS)
_ALLOWED_KEYS = frozenset({"module", "action", "scopes"})
_VALID_SCOPES = tuple(s.value for s in rbac.Scope)


@dataclass(frozen=True)
class GrantRow:
    module: str
    action: str
    scopes: tuple[str, ...]  # đã sắp xếp, không trùng

    @property
    def scopes_text(self) -> str:
        return ",".join(self.scopes)


@dataclass(frozen=True)
class ExistingRow:
    name: str
    module: str
    action: str
    scopes_text: str


@dataclass(frozen=True)
class UpsertPlan:
    inserts: tuple[GrantRow, ...]
    updates: tuple[tuple[str, GrantRow], ...]  # (tên dòng, giá trị mới)
    deletes: tuple[str, ...]


def is_admin(roles: Iterable[str]) -> bool:
    return ADMIN_ROLE in set(roles)


def parse_flag(raw: Any) -> bool:
    """Cờ bật/tắt từ API: 0/1/'0'/'1'/true/false. Giá trị khác -> ERR_BAD_ARGUMENT."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        text = raw.strip().lower()
        if text in ("1", "true"):
            return True
        if text in ("0", "false"):
            return False
    raise InvalidArgumentError("enabled must be 0 or 1")


def _scopes(raw: Any, idx: int) -> tuple[str, ...]:
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split(",") if p.strip()]
    elif isinstance(raw, list | tuple):
        items: list[Any] = list(raw)  # pyright: ignore[reportUnknownArgumentType]
        if not all(isinstance(p, str) for p in items):
            raise InvalidGrantError(f"grant {idx}: scopes must be strings")
        parts = [str(p).strip() for p in items if str(p).strip()]
    else:
        raise InvalidGrantError(f"grant {idx}: scopes must be a list or comma-separated string")
    if not parts:
        raise InvalidGrantError(f"grant {idx}: scopes must not be empty (deny by default)")
    bad = sorted({p for p in parts if p not in _VALID_SCOPES})
    if bad:
        raise InvalidGrantError(f"grant {idx}: unknown scope {', '.join(bad)}")
    return tuple(sorted(set(parts)))


def validate_grants(grants_json: str | Sequence[Any]) -> list[GrantRow]:
    """Danh sách {module, action, scopes} -> các GrantRow hợp lệ (tập đầy đủ của một vị trí).

    Từ chối: JSON hỏng, không phải list, khoá lạ, module ngoài registry, hành động ngoài
    `rbac.ACTIONS`, phạm vi rỗng/lạ, trùng (module, action). Danh sách rỗng hợp lệ = thu hồi hết.
    """
    raw: Any = grants_json
    if isinstance(grants_json, str):
        try:
            raw = json.loads(grants_json or "[]")
        except ValueError as e:
            raise InvalidGrantError(f"grants_json is not valid JSON: {e}") from e
    if not isinstance(raw, list):
        raise InvalidGrantError("grants must be a list")
    entries: list[Any] = list(raw)  # pyright: ignore[reportUnknownArgumentType]
    if len(entries) > MAX_GRANTS:
        raise InvalidGrantError("too many grants")
    out: list[GrantRow] = []
    seen: set[tuple[str, str]] = set()
    for idx, item in enumerate(entries):
        if not isinstance(item, Mapping):
            raise InvalidGrantError(f"grant {idx}: must be an object")
        row: Mapping[str, Any] = item  # pyright: ignore[reportUnknownVariableType]
        extra = sorted(str(k) for k in row if k not in _ALLOWED_KEYS)
        if extra:
            raise InvalidGrantError(f"grant {idx}: unknown key {', '.join(extra)}")
        module, action = row.get("module"), row.get("action")
        if not isinstance(module, str) or module not in ALL_MODULES:
            raise InvalidGrantError(f"grant {idx}: module is not in the registry")
        if not isinstance(action, str) or action not in rbac.ACTIONS:
            raise InvalidGrantError(f"grant {idx}: action is not a known action")
        key = (module, action)
        if key in seen:
            raise InvalidGrantError(f"grant {idx}: duplicate {module}/{action}")
        seen.add(key)
        out.append(GrantRow(module, action, _scopes(row.get("scopes"), idx)))
    return out


def normalize_scopes_text(text: str) -> tuple[str, ...]:
    return tuple(sorted({p.strip() for p in (text or "").split(",") if p.strip()}))


def plan_upsert(existing: Sequence[ExistingRow], wanted: Sequence[GrantRow]) -> UpsertPlan:
    """So dòng hiện có của vị trí với tập mong muốn: thêm/sửa/xoá tối thiểu (thay thế toàn bộ)."""
    want = {(g.module, g.action): g for g in wanted}
    kept: set[tuple[str, str]] = set()
    updates: list[tuple[str, GrantRow]] = []
    deletes: list[str] = []
    for row in sorted(existing, key=lambda r: r.name):
        key = (row.module, row.action)
        target = want.get(key)
        if target is None or key in kept:  # không còn trong tập mới, hoặc dòng trùng dư
            deletes.append(row.name)
            continue
        kept.add(key)
        if normalize_scopes_text(row.scopes_text) != target.scopes:
            updates.append((row.name, target))
    inserts = [g for k, g in sorted(want.items()) if k not in kept]
    return UpsertPlan(tuple(inserts), tuple(updates), tuple(deletes))


def matrix_to_cache(matrix: Mapping[str, tuple[rbac.Grant, ...]]) -> dict[str, list[list[Any]]]:
    """Ma trận -> cấu trúc JSON-thường (Redis): {vị trí: [[module, action, [scope,...]], ...]}."""
    return {
        pos: [[g.module, g.action, sorted(s.value for s in g.scopes)] for g in grants]
        for pos, grants in matrix.items()
    }


def matrix_from_cache(data: Any) -> dict[str, tuple[rbac.Grant, ...]] | None:
    """Ngược lại của matrix_to_cache; dữ liệu hỏng -> None (người gọi nạp lại từ DB)."""
    if not isinstance(data, Mapping):
        return None
    out: dict[str, tuple[rbac.Grant, ...]] = {}
    items: Any = {k: v for k, v in data.items()}  # pyright: ignore[reportUnknownVariableType]
    try:
        for pos, grants in items.items():
            built: list[rbac.Grant] = []
            for g in grants:
                scopes: list[Any] = list(g[2])
                built.append(
                    rbac.Grant(str(g[0]), str(g[1]), frozenset(rbac.Scope(str(s)) for s in scopes))
                )
            out[str(pos)] = tuple(built)
    except (ValueError, TypeError, IndexError):
        return None
    return out


@dataclass(frozen=True)
class PositionRow:
    position: str
    module: str
    action: str
    scopes_text: str


def plan_comment_backfill(rows: Sequence[PositionRow]) -> tuple[PositionRow, ...]:
    """Vá khi thêm action `comment`: vị trí có `write` ở một module thì có `comment` cùng phạm vi.

    Chỉ THÊM dòng còn thiếu (không sửa dòng `comment` đã có, không cấp cho vị trí chỉ có `read`):
    quyền `read` một mình không đủ để ghi ghi chú. Kết quả sắp xếp ổn định, idempotent.
    """
    have = {(r.position, r.module) for r in rows if r.action == "comment"}
    out: dict[tuple[str, str], PositionRow] = {}
    for r in sorted(rows, key=lambda x: (x.position, x.module, x.action)):
        key = (r.position, r.module)
        if r.action != "write" or key in have:
            continue
        scopes = ",".join(normalize_scopes_text(r.scopes_text))
        if scopes:
            out[key] = PositionRow(r.position, r.module, "comment", scopes)
    return tuple(out.values())
