"""Danh mục dự án, cây WBS, Gantt và rủi ro: hàm thuần, Decimal, không I/O."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

RISK_STATUSES: tuple[str, ...] = ("Open", "Mitigating", "Closed")
RISK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "Open": ("Mitigating", "Closed"),
    "Mitigating": ("Closed", "Open"),
    "Closed": ("Open",),
}
MILESTONE_SOON_DAYS = 14

# Mẫu cấu trúc việc cho wizard tạo dự án: (tên mẫu, [(tên nhóm, các việc con)]).
WBS_TEMPLATES: dict[str, tuple[str, tuple[tuple[str, tuple[str, ...]], ...]]] = {
    "blank": ("Dự án trống", ()),
    "rollout": (
        "Triển khai hệ thống",
        (
            ("Khảo sát", ("Thu thập yêu cầu", "Chốt phạm vi")),
            ("Cấu hình", ("Dựng môi trường", "Nhập dữ liệu nền")),
            ("Đào tạo và nghiệm thu", ("Đào tạo người dùng", "Nghiệm thu")),
        ),
    ),
    "warehouse": (
        "Mở rộng kho",
        (
            ("Chuẩn bị", ("Khảo sát mặt bằng", "Lập ngân sách")),
            ("Thi công", ("Lắp kệ", "Lắp hệ thống lạnh")),
            ("Vận hành", ("Chuyển hàng", "Kiểm kê đầu kỳ")),
        ),
    ),
}


def template_choices() -> list[dict[str, object]]:
    return [{"id": k, "label": v[0], "groups": len(v[1])} for k, v in WBS_TEMPLATES.items()]


def avg_pct(values: Sequence[int]) -> int:
    """Trung bình cộng làm tròn nửa lên, Decimal, kẹp 0..100."""
    if not values:
        return 0
    q = (Decimal(sum(values)) / Decimal(len(values))).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return max(0, min(100, int(q)))


@dataclass(frozen=True)
class WbsInput:
    name: str
    title: str
    parent: str | None
    status: str
    progress: int
    start: date | None
    due: date | None
    is_milestone: bool
    seq: str = ""


def build_wbs(items: Sequence[WbsInput]) -> list[dict[str, object]]:
    """Cây WBS phẳng theo thứ tự duyệt: mã 1, 1.1, 1.2; nhóm = TB tiến độ con (không tính việc hủy)."""
    names = {i.name for i in items}
    kids: dict[str | None, list[WbsInput]] = {}
    for i in sorted(items, key=lambda x: (x.seq, x.due or date.max, x.name)):
        key = i.parent if i.parent in names and i.parent != i.name else None
        kids.setdefault(key, []).append(i)

    def pct(i: WbsInput, seen: frozenset[str]) -> int:
        if i.status == "Completed":
            return 100
        if i.status == "Cancelled":
            return 0
        live = [c for c in kids.get(i.name, []) if c.status != "Cancelled" and c.name not in seen]
        if live:
            return avg_pct([pct(c, seen | {i.name}) for c in live])
        return max(0, min(100, i.progress))

    out: list[dict[str, object]] = []

    def walk(parent: str | None, prefix: str, depth: int, seen: frozenset[str]) -> None:
        for n, i in enumerate(kids.get(parent, []), 1):
            if i.name in seen:
                continue
            code = f"{prefix}{n}"
            out.append(
                {
                    "name": i.name,
                    "code": code,
                    "depth": depth,
                    "title": i.title,
                    "status": i.status,
                    "progress": pct(i, seen),
                    "is_milestone": i.is_milestone,
                    "start": i.start.isoformat() if i.start else None,
                    "due": i.due.isoformat() if i.due else None,
                    "is_group": bool(kids.get(i.name)),
                }
            )
            walk(i.name, f"{code}.", depth + 1, seen | {i.name})

    walk(None, "", 0, frozenset())
    return out


def gantt(rows: Sequence[dict[str, object]], today: date) -> dict[str, object]:
    """Thanh Gantt theo phần trăm trên trục [min..max]; việc thiếu một đầu ngày lấy 1 ngày tại đầu còn lại."""
    spans: list[tuple[dict[str, object], date, date]] = []
    for r in rows:
        s = date.fromisoformat(str(r["start"])) if r.get("start") else None
        d = date.fromisoformat(str(r["due"])) if r.get("due") else None
        if s is None and d is None:
            continue
        a = s if s is not None else d
        b = d if d is not None else s
        if a is None or b is None:
            continue
        spans.append((r, min(a, b), max(a, b)))
    if not spans:
        return {"from": None, "to": None, "days": 0, "today_pct": None, "bars": []}
    lo = min(min(s for _, s, _ in spans), today)
    hi = max(max(e for _, _, e in spans), today)
    total = Decimal((hi - lo).days + 1)

    def p(n: int) -> str:
        return str((Decimal(n) * 100 / total).quantize(Decimal("0.01")))

    bars = [
        {
            "name": r["name"],
            "code": r["code"],
            "title": r["title"],
            "depth": r["depth"],
            "left_pct": p((s - lo).days),
            "width_pct": p((e - s).days + 1),
            "progress": r["progress"],
            "is_milestone": r["is_milestone"],
            "status": r["status"],
            "late": e < today and r["status"] not in ("Completed", "Cancelled"),
        }
        for r, s, e in spans
    ]
    return {
        "from": lo.isoformat(),
        "to": hi.isoformat(),
        "days": int(total),
        "today_pct": p((today - lo).days),
        "bars": bars,
    }


def risk_score(probability: int, impact: int) -> int:
    return max(1, min(5, int(probability))) * max(1, min(5, int(impact)))


def risk_level(score: int) -> str:
    return "high" if score >= 15 else "medium" if score >= 8 else "low"


def can_change_risk(old: str, new: str) -> bool:
    return new in RISK_TRANSITIONS.get(old, ())


def milestone_flags(due: date | None, status: str, today: date) -> tuple[bool, bool]:
    """(chậm mốc, mốc trong 14 ngày tới)."""
    if due is None or status in ("Completed", "Cancelled"):
        return (False, False)
    return (due < today, 0 <= (due - today).days <= MILESTONE_SOON_DAYS)


@dataclass(frozen=True)
class MilestoneSuggestion:
    new_due: date
    late_children: int
    max_late_days: int
    reason: str


def suggest_milestone_shift(
    milestone_due: date | None, children: Sequence[tuple[date | None, str]], today: date
) -> MilestoneSuggestion | None:
    """Gợi ý đổi mốc khi việc con chưa xong bị chậm: dời mốc đúng số ngày chậm lớn nhất (hoặc tới hạn việc con muộn nhất
    nếu vượt mốc). Mốc không có hạn, hoặc không có việc con chậm/vượt mốc thì không gợi ý."""
    if milestone_due is None:
        return None
    open_kids = [d for d, st in children if d is not None and st not in ("Completed", "Cancelled")]
    late = [(today - d).days for d in open_kids if d < today]
    beyond = [d for d in open_kids if d > milestone_due]
    if not late and not beyond:
        return None
    latest_beyond = max(beyond) if beyond else milestone_due
    shifted = milestone_due.fromordinal(milestone_due.toordinal() + (max(late) if late else 0))
    new_due = max(latest_beyond, shifted)
    if new_due <= milestone_due:
        return None
    n_late = max(late) if late else 0
    reason = (
        f"{len(late)} việc con chậm tối đa {n_late} ngày"
        if late
        else "Hạn việc con muộn hơn hạn mốc"
    )
    return MilestoneSuggestion(new_due, len(late), n_late, reason)


def project_card(
    *,
    milestones: Sequence[tuple[str, date | None, str]],
    risks: Sequence[tuple[str, int]],
    today: date,
) -> dict[str, object]:
    """Số liệu một dự án: mốc kế tiếp, số mốc chậm, số rủi ro cao còn mở."""
    live = sorted(
        ((t, d) for t, d, s in milestones if d is not None and s not in ("Completed", "Cancelled")),
        key=lambda x: x[1],
    )
    nxt = next(((t, d) for t, d in live if d >= today), None)
    return {
        "next_milestone": {"title": nxt[0], "due": nxt[1].isoformat()} if nxt else None,
        "late_milestones": sum(1 for _, d in live if d < today),
        "high_risks": sum(1 for st, sc in risks if st != "Closed" and risk_level(sc) == "high"),
    }
