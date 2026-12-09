from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.projects.domain import deadline as dl
from vita_erp.modules.projects.domain import links
from vita_erp.modules.projects.domain import progress as pg
from vita_erp.modules.projects.domain import workflow as wf
from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError

S, C, R = wf.Status, wf.Column, wf.Role


# ---- workflow
def test_open_to_working_by_assignee() -> None:
    mv = wf.plan_move(S.OPEN, C.WORKING, R.ASSIGNEE, True)
    assert mv.new_status is S.WORKING


def test_done_requires_review_when_flag_on() -> None:
    assert wf.plan_move(S.WORKING, C.DONE, R.ASSIGNEE, True).new_status is S.PENDING_REVIEW
    assert wf.plan_move(S.WORKING, C.DONE, R.ASSIGNER, True).new_status is S.COMPLETED


def test_done_direct_when_flag_off() -> None:
    assert wf.plan_move(S.WORKING, C.DONE, R.ASSIGNEE, False).new_status is S.COMPLETED


def test_review_return_needs_reason_and_only_assigner() -> None:
    with pytest.raises(InvalidArgumentError):
        wf.plan_move(S.PENDING_REVIEW, C.WORKING, R.ASSIGNER, True, "  ")
    assert (
        wf.plan_move(S.PENDING_REVIEW, C.WORKING, R.ASSIGNER, True, "sai").new_status is S.WORKING
    )
    with pytest.raises(PermissionDeniedError) as e:
        wf.plan_move(S.PENDING_REVIEW, C.DONE, R.ASSIGNEE, True)
    assert str(e.value) == wf.ERR_PENDING
    assert wf.plan_move(S.PENDING_REVIEW, C.DONE, R.ASSIGNER, True).new_status is S.COMPLETED


def test_cancelled_same_and_outsider_errors() -> None:
    with pytest.raises(InvalidArgumentError, match="hủy"):
        wf.plan_move(S.CANCELLED, C.OPEN, R.ASSIGNER, True)
    with pytest.raises(InvalidArgumentError, match="cột này rồi"):
        wf.plan_move(S.OPEN, C.OPEN, R.ASSIGNER, True)
    for role in (R.WATCHER, R.OTHER):
        with pytest.raises(PermissionDeniedError):
            wf.plan_move(S.OPEN, C.WORKING, role, True)


def test_reopen_from_done() -> None:
    assert wf.plan_move(S.COMPLETED, C.OPEN, R.ASSIGNEE, True).new_status is S.OPEN
    with pytest.raises(PermissionDeniedError):
        wf.plan_move(S.COMPLETED, C.WORKING, R.ASSIGNEE, True)


@given(st.sampled_from(list(S)), st.sampled_from(list(C)), st.sampled_from(list(R)), st.booleans())
def test_reachable_matches_plan_move(
    status: wf.Status, target: wf.Column, role: wf.Role, rr: bool
) -> None:
    """Kéo thả chỉ qua chuyển hợp lệ: reachable_columns == tập đích mà plan_move chấp nhận."""
    ok = True
    try:
        wf.plan_move(status, target, role, rr, "x")
    except (InvalidArgumentError, PermissionDeniedError):
        ok = False
    assert (target in wf.reachable_columns(status, role, rr)) == ok


@given(st.sampled_from(list(S)), st.sampled_from(list(C)), st.sampled_from(list(R)), st.booleans())
def test_watcher_other_never_move(
    status: wf.Status, target: wf.Column, role: wf.Role, rr: bool
) -> None:
    if role in (R.WATCHER, R.OTHER):
        assert wf.reachable_columns(status, role, rr) == ()


@given(
    st.sampled_from(list(S)), st.sampled_from(list(C)), st.sampled_from([R.ASSIGNEE, R.CO_WORKER])
)
def test_worker_cannot_complete_when_review_required(
    status: wf.Status, target: wf.Column, role: wf.Role
) -> None:
    try:
        mv = wf.plan_move(status, target, role, True, "x")
    except (InvalidArgumentError, PermissionDeniedError):
        return
    assert mv.new_status is not S.COMPLETED or status is S.COMPLETED


def test_role_of_priority() -> None:
    kw = {
        "assigner": "a",
        "assignee": "b",
        "co_workers": frozenset({"c"}),
        "watchers": frozenset({"w"}),
    }
    assert wf.role_of("a", **kw) is R.ASSIGNER
    assert wf.role_of("m", managers=frozenset({"m"}), **kw) is R.ASSIGNER
    assert wf.role_of("b", **kw) is R.ASSIGNEE
    assert wf.role_of("c", **kw) is R.CO_WORKER
    assert wf.role_of("w", **kw) is R.WATCHER
    assert wf.role_of("z", **kw) is R.OTHER


# ---- progress
def _item(
    done: int, total: int, status: wf.Status = S.WORKING, kids: tuple[pg.ItemProgress, ...] = ()
) -> pg.ItemProgress:
    return pg.ItemProgress(status=status, checklist_done=done, checklist_total=total, children=kids)


def test_progress_basic() -> None:
    assert pg.work_item_progress(_item(1, 4)) == 25
    assert pg.work_item_progress(_item(0, 0)) == 0
    assert pg.work_item_progress(pg.ItemProgress(S.OPEN, manual_progress=150)) == 100
    assert pg.work_item_progress(_item(0, 3, S.COMPLETED)) == 100
    assert pg.work_item_progress(_item(2, 3, S.CANCELLED)) == 0


def test_group_progress_is_mean_of_children() -> None:
    kids = (_item(0, 0, S.COMPLETED), _item(0, 0, S.OPEN), _item(0, 0, S.CANCELLED))
    assert pg.work_item_progress(_item(0, 0, S.WORKING, kids)) == 50  # hủy không tính


def test_project_progress() -> None:
    assert pg.project_progress([]) == 0
    assert pg.project_progress([_item(0, 0, S.COMPLETED), _item(0, 0, S.OPEN)]) == 50


@given(st.integers(-5, 50), st.integers(-5, 50), st.integers(-500, 500))
def test_progress_in_range(done: int, total: int, manual: int) -> None:
    p = pg.work_item_progress(pg.ItemProgress(S.WORKING, manual, done, total))
    assert 0 <= p <= 100


@given(st.integers(1, 40), st.integers(0, 40), st.integers(0, 40))
def test_progress_monotonic_in_done_count(total: int, a: int, b: int) -> None:
    lo, hi = sorted((min(a, total), min(b, total)))
    assert pg.work_item_progress(_item(lo, total)) <= pg.work_item_progress(_item(hi, total))


@given(st.lists(st.sampled_from([0, 100]), min_size=1, max_size=15), st.integers(0, 15))
def test_progress_monotonic_with_children(vals: list[int], k: int) -> None:
    """Hoàn thành thêm một việc con không làm tiến độ cha giảm."""

    def mk(n_done: int) -> int:
        kids = tuple(_item(0, 0, S.COMPLETED if i < n_done else S.OPEN) for i in range(len(vals)))
        return pg.work_item_progress(_item(0, 0, S.WORKING, kids))

    k = min(k, len(vals))
    assert mk(k) <= mk(min(k + 1, len(vals)))


# ---- deadline
def test_overdue_and_phase() -> None:
    today = date(2026, 12, 9)
    assert dl.is_overdue(date(2026, 12, 8), today, S.WORKING)
    assert not dl.is_overdue(date(2026, 12, 8), today, S.COMPLETED)
    assert not dl.is_overdue(today, today, S.OPEN)
    assert dl.days_late(date(2026, 12, 6), today, S.OPEN) == 3
    kw = {"today": today, "start": None}
    assert (
        dl.phase_of(status=S.OPEN, is_milestone=True, due=date(2026, 12, 1), **kw)
        is dl.Phase.MILESTONE_LATE
    )
    assert (
        dl.phase_of(status=S.COMPLETED, is_milestone=True, due=None, **kw)
        is dl.Phase.MILESTONE_DONE
    )
    assert (
        dl.phase_of(
            status=S.OPEN,
            is_milestone=False,
            due=date(2026, 12, 20),
            today=today,
            start=date(2026, 12, 10),
        )
        is dl.Phase.NOT_STARTED
    )
    assert (
        dl.phase_of(status=S.OPEN, is_milestone=False, due=date(2026, 12, 1), **kw) is dl.Phase.LATE
    )
    assert dl.phase_of(status=S.WORKING, is_milestone=False, due=None, **kw) is dl.Phase.IN_PROGRESS


def test_extension_rules() -> None:
    due = date(2026, 12, 10)
    r = dl.validate_extension(R.ASSIGNEE, due, date(2026, 12, 12), " cần thêm thời gian ")
    assert r.reason == "cần thêm thời gian"
    with pytest.raises(PermissionDeniedError):
        dl.validate_extension(R.ASSIGNER, due, date(2026, 12, 12), "x")
    with pytest.raises(InvalidArgumentError):
        dl.validate_extension(R.ASSIGNEE, due, date(2026, 12, 12), " ")
    with pytest.raises(InvalidArgumentError):
        dl.validate_extension(R.ASSIGNEE, due, due, "x")
    assert dl.can_set_due_directly(R.ASSIGNER) and not dl.can_set_due_directly(R.ASSIGNEE)


def test_counters() -> None:
    today = date(2026, 12, 9)
    rows = [
        (S.OPEN, date(2026, 12, 1), R.ASSIGNEE),
        (S.WORKING, today, R.ASSIGNEE),
        (S.PENDING_REVIEW, None, R.ASSIGNER),
        (S.COMPLETED, date(2026, 11, 1), R.ASSIGNER),
    ]
    c = dl.counters(rows, today)
    assert (c.open, c.overdue, c.due_today, c.waiting_my_review) == (3, 1, 1, 1)


# ---- links
def test_links() -> None:
    assert links.parse_link("", "") is None
    assert links.parse_link("Vita Deal", "D1") == links.LooseRef("Vita Deal", "D1")
    for bad in (("Vita Deal", ""), ("", "D1"), ("User", "x")):
        with pytest.raises(InvalidArgumentError):
            links.parse_link(*bad)
