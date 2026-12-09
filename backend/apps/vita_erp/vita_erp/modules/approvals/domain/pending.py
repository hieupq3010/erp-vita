"""Người đang chờ duyệt của một luồng (thuần): nguồn cho cột `pending_approvers`."""

from __future__ import annotations

from .engine import Flow, Mode, Status, level_done


def pending_approvers(flow: Flow) -> frozenset[str]:
    """Những user còn có thể quyết định ngay bây giờ (trực tiếp, chưa tính uỷ quyền).

    Luồng đã kết thúc -> rỗng. Tuần tự: cấp hiện tại. Song song: mọi cấp chưa đủ quorum. Loại
    người tạo và những người đã duyệt ở bất kỳ cấp nào (bốn mắt), khớp `engine.decide`.
    """
    if flow.status is not Status.PENDING:
        return frozenset()
    done_by: set[str] = set()
    for approved in flow.approvals:
        done_by |= approved
    candidates: set[str] = set()
    if flow.mode is Mode.SEQUENTIAL:
        candidates |= flow.levels[flow.current].approvers
    else:
        for i, lv in enumerate(flow.levels):
            if not level_done(flow, i):
                candidates |= lv.approvers
    return frozenset(candidates - done_by - {flow.requester})
