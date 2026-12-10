"""Vận hành lead (thuần): log kết quả liên hệ, tag, chia lead theo "đang trực", leo thang lead chưa phản hồi."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from vita_erp.vita_core.errors import InvalidArgumentError

from . import lead as ld

CHANNELS: tuple[str, ...] = ("CALL", "ZALO", "EMAIL", "VISIT", "OTHER")
RESULTS: tuple[str, ...] = (
    "NO_ANSWER", "CALL_BACK", "INTERESTED", "NOT_INTERESTED", "QUOTED", "WRONG_NUMBER",
)  # fmt: skip
NO_RESPONSE: frozenset[str] = frozenset(
    {"NO_ANSWER", "WRONG_NUMBER"}
)  # chưa phải phản hồi của khách
MAX_NOTE = 500
MAX_TAGS = 10
MAX_TAG_LEN = 30
DEFAULT_SLA_HOURS = 4
ESCALATION_FINAL = 2


@dataclass(frozen=True)
class Outcome:
    channel: str
    result: str
    note: str
    next_action_date: date | None


def clean_outcome(
    channel: str, result: str, note: str, next_action: date | None, today: date
) -> Outcome:
    if channel not in CHANNELS:
        raise InvalidArgumentError("Kênh liên hệ không hợp lệ")
    if result not in RESULTS:
        raise InvalidArgumentError("Kết quả liên hệ không hợp lệ")
    text = " ".join(str(note or "").split())
    if len(text) > MAX_NOTE:
        raise InvalidArgumentError(f"Ghi chú tối đa {MAX_NOTE} ký tự")
    if result == "CALL_BACK" and next_action is None:
        raise InvalidArgumentError("Hẹn gọi lại cần ngày hẹn")
    if next_action is not None and next_action < today:
        raise InvalidArgumentError("Ngày hẹn không được ở quá khứ")
    return Outcome(channel, result, text, next_action)


def is_response(result: str) -> bool:
    """Khách có phản hồi (reset đồng hồ leo thang)? Không nghe máy/sai số thì chưa."""
    return result not in NO_RESPONSE


def status_after_outcome(current: str, result: str) -> str:
    """Trạng thái lead sau khi ghi kết quả; chỉ tiến, không bao giờ đóng lead hoặc chạm Converted."""
    if current in ld.CLOSED_STATUSES or not is_response(result):
        return current
    target = {"INTERESTED": "Interested", "QUOTED": "Quotation"}.get(result, "Replied")
    order = {
        s: i
        for i, s in enumerate(("Lead", "Open", "Replied", "Opportunity", "Quotation", "Interested"))
    }
    if current not in order:
        return current
    return target if order[target] > order[current] else current


def normalize_tags(raw: str | Iterable[str] | None) -> list[str]:
    parts = raw.split(",") if isinstance(raw, str) else list(raw or [])
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        t = " ".join(str(p).split())
        if not t:
            continue
        if len(t) > MAX_TAG_LEN:
            raise InvalidArgumentError(f"Tag tối đa {MAX_TAG_LEN} ký tự")
        if t.casefold() not in seen:
            seen.add(t.casefold())
            out.append(t)
    if len(out) > MAX_TAGS:
        raise InvalidArgumentError(f"Tối đa {MAX_TAGS} tag")
    return out


def join_tags(tags: Iterable[str]) -> str:
    return ", ".join(tags)


def split_tags(text: str | None) -> list[str]:
    return [t.strip() for t in (text or "").split(",") if t.strip()]


def pick_on_duty(load: Mapping[str, int], exclude: Iterable[str] = ()) -> str | None:
    """Người đang trực ít lead mở nhất; hoà thì theo tên (xác định, tái lập). Không ai trực -> None."""
    skip = set(exclude)
    pool = sorted((n, u) for u, n in load.items() if u not in skip)
    return pool[0][1] if pool else None


def escalation_step(hours_waiting: float, level: int, sla_hours: int = DEFAULT_SLA_HOURS) -> str:
    """NONE | REMIND (nhắc người phụ trách) | REASSIGN (chuyển người trực khác). Mỗi lead tối đa 2 bậc."""
    if sla_hours <= 0:
        raise InvalidArgumentError("SLA giờ phải > 0")
    if level >= ESCALATION_FINAL:
        return "NONE"
    if hours_waiting >= 2 * sla_hours:
        return "REASSIGN"
    if level < 1 and hours_waiting >= sla_hours:
        return "REMIND"
    return "NONE"
