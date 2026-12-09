"""FEFO khoá hàng đúng thứ tự, set_module/upsert ma trận chỉ System Manager, validator thuần."""

from __future__ import annotations

import json
from decimal import Decimal as D
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.vita_core import locking, matrix_admin, rbac, registry
from vita_erp.vita_core.errors import (
    CoreModuleLockedError,
    InvalidArgumentError,
    InvalidGrantError,
    PermissionDeniedError,
    UnknownModuleError,
    VitaError,
)

# ---------------- locking (SQL thuần) ----------------


def test_lock_sql_is_ordered_and_for_update() -> None:
    for sql in (locking.LOCK_BATCHES_OF_ITEM, locking.LOCK_RESERVATIONS_OF_DOC):
        low = sql.lower()
        assert low.endswith("order by name for update")
        assert low.startswith("select name from `tab")
        assert "%s" in sql
    assert "`tabBatch`" in locking.LOCK_BATCHES_OF_ITEM
    assert "`item`" in locking.LOCK_BATCHES_OF_ITEM
    assert "`tabVita Stock Reservation`" in locking.LOCK_RESERVATIONS_OF_DOC


@pytest.mark.parametrize(
    ("doctype", "col"),
    [("Batch; drop", "item"), ("Batch", "item or 1=1"), ("", "x"), ("Batch", ""), ("Ba`tch", "x")],
)
def test_lock_sql_rejects_bad_identifiers(doctype: str, col: str) -> None:
    with pytest.raises(ValueError):
        locking.lock_rows_sql(doctype, col)


# ---------------- FEFO: lock TRƯỚC khi đọc tồn (frappe giả) ----------------


def _first_is_lock(calls: list[tuple[str, Any]]) -> bool:
    return calls[0][0] == " ".join(locking.LOCK_BATCHES_OF_ITEM.split())


def _kinds(calls: list[tuple[str, Any]]) -> list[str]:
    out: list[str] = []
    for sql, _ in calls:
        if sql == " ".join(locking.LOCK_BATCHES_OF_ITEM.split()):
            out.append("lock_batches")
        elif sql == " ".join(locking.LOCK_READ_RESERVED_OF_ITEM.split()):
            out.append("reserved_for_update")
        elif sql == " ".join(locking.READ_RESERVED_OF_ITEM.split()):
            out.append("reserved_plain")
        elif "tabStock Ledger Entry" in sql:
            out.append("on_hand")
        else:
            out.append("other")
    return out


def test_reservation_service_locks_batches_before_reading_availability(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    rsv.reserve("ITEM", "WH", D(1), "SO-0")  # đường ghi: khoá Batch, rồi đọc tồn, rồi đọc giữ chỗ
    calls = fake_frappe.db.sql_calls
    assert calls[0] == (" ".join(locking.LOCK_BATCHES_OF_ITEM.split()), ("ITEM",))
    assert _kinds(calls[:3]) == ["lock_batches", "on_hand", "reserved_for_update"]
    assert "order by b.name" in calls[1][0]
    assert "for update" not in calls[1][0]  # không khoá dòng Stock Ledger Entry


def test_reservation_simulate_does_not_lock(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    assert rsv.simulate("ITEM", "WH", D(1)).shortage == D(1)
    assert _kinds(fake_frappe.db.sql_calls) == ["on_hand", "reserved_plain"]


def test_reservation_reserve_reads_reservations_with_current_read_after_lock(
    fake_frappe: Any,
) -> None:
    """Giữ chỗ thấy dòng đã giữ bằng `FOR UPDATE` (đọc hiện tại), cả lần đọc kiểm bất biến."""
    from vita_erp.modules.inventory.services import reservation_service as rsv

    lot = type("R", (), {"lot_id": "B1", "expiry": None, "qty": D(5)})()
    taken = type("R", (), {"lot_id": "B1", "warehouse": "WH", "qty": D(2)})()
    other_wh = type("R", (), {"lot_id": "B1", "warehouse": "WH2", "qty": D(4)})()
    # lần 1: không ai giữ; lần 2 (kiểm bất biến): thấy dòng 2 vừa ghi; giữ chỗ kho khác không tính
    fake_frappe.db.sql_results = [[], [lot], [other_wh], [], [lot], [taken, other_wh]]
    res = rsv.reserve("ITEM", "WH", D(2), "SO-1")
    assert res.shortage == D(0)
    assert _kinds(fake_frappe.db.sql_calls) == [
        "lock_batches", "on_hand", "reserved_for_update",
        "lock_batches", "on_hand", "reserved_for_update",
    ]  # fmt: skip
    assert fake_frappe.store["Vita Stock Reservation"]  # đã ghi dòng giữ chỗ


def test_reservation_on_hand_query_covers_serial_and_batch_bundle(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    rsv.simulate("ITEM", "WH", D(1))
    sql, params = fake_frappe.db.sql_calls[0]
    assert "tabSerial and Batch Entry" in sql and "union all" in sql
    # item ở 2 nhánh UNION, rồi Batch.item, kho, ngày hôm nay (loại lô hết hạn)
    assert params[:4] == ("ITEM", "ITEM", "ITEM", "WH")
    assert len(params) == 5 and "expiry_date >= %s" in sql


def test_movement_subquery_shape() -> None:
    sql = locking.BATCH_MOVEMENTS_OF_ITEM
    assert sql.count("%s") == 2 and locking.batch_movements_params("I") == ("I", "I")
    branch_direct, branch_bundle = sql.split(" union all ")
    assert "sbe" not in branch_direct and "sle.actual_qty" in branch_direct
    assert "sbe.parent = sle.serial_and_batch_bundle" in branch_bundle
    assert "ifnull(sle.batch_no, '') = ''" in branch_bundle  # không đếm trùng dòng có cả hai
    assert "is_cancelled = 0" in branch_direct and "is_cancelled = 0" in branch_bundle
    assert locking.LOCK_READ_RESERVED_OF_ITEM.endswith("order by name for update")
    assert (
        locking.READ_RESERVED_OF_ITEM == locking.LOCK_READ_RESERVED_OF_ITEM[: -len(" for update")]
    )


def test_release_and_consume_lock_rows_in_name_order(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    fake_frappe.put("Vita Stock Reservation", "R1", status="RESERVED", reserved_for="SO-1")
    row = type("R", (), {"name": "R1", "status": "RESERVED"})()
    fake_frappe.db.sql_results = [[row], [row]]
    assert rsv.release_reservation("SO-1", "CANCELLED") == 1
    assert rsv.consume_reservation("SO-1") == 1
    for sql, _ in fake_frappe.db.sql_calls:  # câu khoá đọc luôn cả status (đọc hiện tại)
        assert sql == " ".join(locking.LOCK_RESERVATIONS_OF_DOC_WITH_STATUS.split())


def test_tender_stock_locks_item_batches_first_and_simulate_does_not(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.tender_moq.services import stock_service as ss

    fake_frappe.session.user = "u@x"
    monkeypatch.setattr(ss, "check", lambda *_a, **_k: None)
    monkeypatch.setattr(ss, "_custom_cols", lambda: "NULL as co_status")
    fake_frappe.db.sql_results = [[], [], [], []]
    out = ss.reserve_stock("ITEM", "1", "2027-01-01", write=False)
    assert out["simulated"] is True
    assert all(not c[0].endswith("for update") for c in fake_frappe.db.sql_calls)
    assert _kinds(fake_frappe.db.sql_calls) == ["on_hand", "reserved_plain"]

    fake_frappe.db.sql_calls.clear()
    ss.reserve_stock("ITEM", "1", "2027-01-01", write=True)
    calls = fake_frappe.db.sql_calls
    assert calls[0][0] == " ".join(locking.LOCK_BATCHES_OF_ITEM.split())  # khoá trước mọi đọc tồn
    assert _kinds(calls[:3]) == ["lock_batches", "on_hand", "reserved_for_update"]
    assert "tabSerial and Batch Entry" in calls[1][0] and calls[1][1] == ("ITEM", "ITEM")


# ---------------- matrix_admin thuần ----------------


def _g(
    module: str = "mod_sales", action: str = "read", scopes: Any = ("OWN_ONLY",)
) -> dict[str, Any]:
    return {
        "module": module,
        "action": action,
        "scopes": scopes if isinstance(scopes, str) else list(scopes),
    }


def test_validate_ok_normalizes_scopes() -> None:
    rows = matrix_admin.validate_grants(
        json.dumps(
            [
                _g(scopes=("DEPARTMENT", "OWN_ONLY", "OWN_ONLY")),
                _g("mod_hrm", "write", "BRANCH_WAREHOUSE, COMPANY_ALL"),
            ]
        )
    )
    assert rows[0] == matrix_admin.GrantRow("mod_sales", "read", ("DEPARTMENT", "OWN_ONLY"))
    assert rows[1].scopes == ("BRANCH_WAREHOUSE", "COMPANY_ALL")
    assert matrix_admin.validate_grants("[]") == [] and matrix_admin.validate_grants("") == []


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "{}",
        '"x"',
        "[1]",
        json.dumps([_g("mod_nope")]),
        json.dumps([_g(action="hack")]),
        json.dumps([_g(action="*")]),
        json.dumps([_g(module="*")]),
        json.dumps([_g(scopes=())]),  # phạm vi rỗng không có nghĩa "tất cả"
        json.dumps([_g(scopes=("EVERYONE",))]),
        json.dumps([{"module": "mod_sales", "action": "read"}]),
        json.dumps([{**_g(), "extra": 1}]),
        json.dumps([_g(), _g()]),  # trùng
        json.dumps([_g(scopes=[1])]),
        json.dumps([{"module": 1, "action": "read", "scopes": ["OWN_ONLY"]}]),
    ],
)
def test_validate_rejects(payload: str) -> None:
    with pytest.raises(InvalidGrantError) as ei:
        matrix_admin.validate_grants(payload)
    assert ei.value.code == "ERR_INVALID_GRANT"


def test_validate_caps_size() -> None:
    too_many = [_g()] * (matrix_admin.MAX_GRANTS + 1)
    with pytest.raises(InvalidGrantError):
        matrix_admin.validate_grants(too_many)


@given(
    st.lists(
        st.tuples(
            st.sampled_from(registry.ALL_MODULES),
            st.sampled_from(rbac.ACTIONS),
            st.sets(st.sampled_from([s.value for s in rbac.Scope]), min_size=1),
        ),
        unique_by=lambda t: (t[0], t[1]),
        max_size=20,
    )
)
def test_valid_grants_round_trip_through_rbac_decide(
    items: list[tuple[str, str, set[str]]],
) -> None:
    rows = matrix_admin.validate_grants([_g(m, a, tuple(s)) for m, a, s in items])
    assert len(rows) == len(items)
    grants = tuple(
        rbac.Grant(r.module, r.action, frozenset(rbac.Scope(s) for s in r.scopes)) for r in rows
    )
    matrix = {"P": grants}
    assert matrix_admin.matrix_from_cache(matrix_admin.matrix_to_cache(matrix)) == matrix
    user = rbac.User("u", frozenset({"P"}))
    everything_on = dict.fromkeys(registry.ALL_MODULES, True)
    granted = {(m, a) for m, a, _ in items}
    for m in registry.ALL_MODULES:
        for a in rbac.ACTIONS:
            allowed = rbac.decide(user, matrix, everything_on, m, a).allowed
            assert allowed == ((m, a) in granted)  # deny by default: chỉ dòng được ghi mới có quyền


def test_lower_position_never_exceeds_higher() -> None:
    low = matrix_admin.validate_grants([_g(action="read", scopes=("OWN_ONLY",))])
    high = matrix_admin.validate_grants(
        [_g(action="read", scopes=("COMPANY_ALL",)), _g(action="write", scopes=("COMPANY_ALL",))]
    )

    def mk(rows: list[matrix_admin.GrantRow]) -> tuple[rbac.Grant, ...]:
        return tuple(
            rbac.Grant(r.module, r.action, frozenset(rbac.Scope(s) for s in r.scopes)) for r in rows
        )

    mat = {"low": mk(low), "high": mk(high)}
    on = dict.fromkeys(registry.ALL_MODULES, True)
    rec = rbac.Record(owner="someone-else")
    assert not rbac.decide(
        rbac.User("u", frozenset({"low"})), mat, on, "mod_sales", "read", rec
    ).allowed
    assert rbac.decide(
        rbac.User("v", frozenset({"high"})), mat, on, "mod_sales", "read", rec
    ).allowed
    assert not rbac.decide(
        rbac.User("u", frozenset({"low"})), mat, on, "mod_sales", "write"
    ).allowed


def test_plan_upsert_minimal_changes() -> None:
    existing = [
        matrix_admin.ExistingRow("A", "mod_sales", "read", "OWN_ONLY"),
        matrix_admin.ExistingRow("B", "mod_sales", "write", "OWN_ONLY"),
        matrix_admin.ExistingRow("C", "mod_hrm", "read", "COMPANY_ALL"),
        matrix_admin.ExistingRow("D", "mod_sales", "read", "COMPANY_ALL"),  # trùng key với A
    ]
    wanted = matrix_admin.validate_grants(
        [
            _g("mod_sales", "read", ("OWN_ONLY",)),
            _g("mod_sales", "write", ("DEPARTMENT",)),
            _g("mod_sales", "delete", ("OWN_ONLY",)),
        ]
    )
    plan = matrix_admin.plan_upsert(existing, wanted)
    assert [g.action for g in plan.inserts] == ["delete"]
    assert [(n, g.scopes) for n, g in plan.updates] == [("B", ("DEPARTMENT",))]
    assert sorted(plan.deletes) == ["C", "D"]
    assert matrix_admin.plan_upsert(existing[:1], wanted[:1]) == matrix_admin.UpsertPlan((), (), ())
    cleared = matrix_admin.plan_upsert(existing, [])
    assert sorted(cleared.deletes) == ["A", "B", "C", "D"] and not cleared.inserts


def test_cache_from_garbage_is_none() -> None:
    assert matrix_admin.matrix_from_cache(None) is None
    assert matrix_admin.matrix_from_cache([1]) is None
    assert matrix_admin.matrix_from_cache({"P": [["m"]]}) is None
    assert matrix_admin.matrix_from_cache({"P": [["m", "read", ["BAD"]]]}) is None
    assert matrix_admin.matrix_from_cache({}) == {}


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        (1, True),
        (0, False),
        ("1", True),
        ("0", False),
        (True, True),
        ("false", False),
        (" TRUE ", True),
    ],
)
def test_parse_flag(raw: Any, want: bool) -> None:
    assert matrix_admin.parse_flag(raw) is want


@pytest.mark.parametrize("raw", [2, -1, "yes", "", None, 1.5, [], "01"])
def test_parse_flag_rejects(raw: Any) -> None:
    with pytest.raises(InvalidArgumentError):
        matrix_admin.parse_flag(raw)


def test_registry_core_lock_and_unknown_codes() -> None:
    with pytest.raises(CoreModuleLockedError) as ei:
        registry.validate_toggle({}, "mod_core", False)
    assert ei.value.code == "ERR_CORE_MODULE_LOCKED" and isinstance(ei.value, VitaError)
    with pytest.raises(UnknownModuleError):
        registry.validate_toggle({}, "mod_zzz", True)
    registry.validate_toggle({}, "mod_core", True)  # bật mod_core là no-op hợp lệ


def test_is_admin() -> None:
    assert matrix_admin.is_admin(["Guest", "System Manager"])
    assert not matrix_admin.is_admin(["Sales User", "HR Manager"])
    assert not matrix_admin.is_admin([])


# ---------------- set_module (frappe giả) ----------------


@pytest.fixture
def api(fake_frappe: Any) -> Any:
    from vita_erp.vita_core import frappe_api

    return frappe_api


def _flags(fake: Any) -> dict[str, bool]:
    return {
        r["module_id"]: bool(r["enabled"])
        for r in fake.store.get("Vita Module Config", {}).values()
    }


def test_set_module_requires_system_manager(fake_frappe: Any, api: Any) -> None:
    fake_frappe.roles = ["Sales Manager", "HR Manager"]  # không có System Manager
    with pytest.raises(PermissionDeniedError):
        api.set_module("mod_sales", 1)
    assert fake_frappe.local.response["http_status_code"] == 403
    assert not fake_frappe.store.get("Vita Module Config")
    fake_frappe.session.user = "Guest"
    fake_frappe.roles = ["System Manager"]  # Guest không bao giờ được
    with pytest.raises(PermissionDeniedError):
        api.set_module("mod_sales", 1)


def test_set_module_refuses_disabling_core_and_unknown(fake_frappe: Any, api: Any) -> None:
    with pytest.raises(CoreModuleLockedError):
        api.set_module("mod_core", 0)
    with pytest.raises(UnknownModuleError):
        api.set_module("mod_nope", 1)
    with pytest.raises(InvalidArgumentError):
        api.set_module("mod_sales", "maybe")
    assert not fake_frappe.store.get("Vita Module Config") and not fake_frappe.store.get("Comment")


def test_set_module_audits_and_clears_cache_immediately(fake_frappe: Any, api: Any) -> None:
    fake_frappe.cache().set_value("vita_module_flags", {"mod_sales": True})  # cache cũ
    out = api.set_module("mod_sales", "1")
    assert out["mod_sales"] is True and out["mod_core"] is True
    assert _flags(fake_frappe) == {"mod_sales": True}
    assert fake_frappe.cache().get_value("vita_module_flags") is None  # xoá ngay, không để cache cũ
    audit = [json.loads(r["content"]) for r in fake_frappe.store["Comment"].values()]
    assert audit[0]["vita_audit"] == "set_module" and audit[0]["actor"] == "tester@x"
    assert audit[0]["detail"] == {"module": "mod_sales", "from": False, "to": True}
    assert fake_frappe.db.after_commit.callbacks  # và xoá lại sau commit
    # đọc lại (yêu cầu khác) nạp cache; commit xong thì cache bị xoá để không giữ bản cũ
    api.requested_modules()
    assert fake_frappe.cache().get_value("vita_module_flags") is not None
    fake_frappe.db.after_commit.run()
    assert fake_frappe.cache().get_value("vita_module_flags") is None
    # tắt lại
    out = api.set_module("mod_sales", 0)
    assert out["mod_sales"] is False and _flags(fake_frappe) == {"mod_sales": False}


def test_set_module_respects_hard_deps(fake_frappe: Any, api: Any) -> None:
    with pytest.raises(VitaError, match="enable mod_inventory first"):
        api.set_module("mod_retail", 1)
    api.set_module("mod_inventory", 1)
    api.set_module("mod_retail", 1)
    with pytest.raises(VitaError, match="disable mod_retail first"):
        api.set_module("mod_inventory", 0)


def test_warm_module_cache_reloads_from_db(fake_frappe: Any, api: Any) -> None:
    fake_frappe.put("Vita Module Config", "x", module_id="mod_hrm", enabled=1)
    fake_frappe.cache().set_value("vita_module_flags", {"mod_hrm": False})
    api.warm_module_cache()
    assert fake_frappe.cache().get_value("vita_module_flags") == {"mod_hrm": True}


# ---------------- upsert_position_role_matrix (frappe giả) ----------------


@pytest.fixture
def desig(fake_frappe: Any) -> None:
    fake_frappe.put("Designation", "Sales Rep")


def test_upsert_requires_system_manager_and_known_position(
    fake_frappe: Any, api: Any, desig: None
) -> None:
    fake_frappe.roles = ["HR Manager"]
    with pytest.raises(PermissionDeniedError):
        api.upsert_position_role_matrix("Sales Rep", "[]")
    fake_frappe.roles = ["System Manager"]
    with pytest.raises(InvalidArgumentError):
        api.upsert_position_role_matrix("Ghost", "[]")
    assert not fake_frappe.store.get("Vita Position Role Matrix")


def test_upsert_validates_before_writing(fake_frappe: Any, api: Any, desig: None) -> None:
    with pytest.raises(InvalidGrantError):
        api.upsert_position_role_matrix("Sales Rep", json.dumps([_g(), _g("mod_nope")]))
    assert not fake_frappe.store.get("Vita Position Role Matrix")
    assert not fake_frappe.store.get("Comment")


def test_upsert_writes_audit_and_invalidates_cache(fake_frappe: Any, api: Any, desig: None) -> None:
    fake_frappe.cache().set_value("vita_position_matrix", {"stale": []})
    out = api.upsert_position_role_matrix(
        "Sales Rep",
        json.dumps(
            [
                _g("mod_sales", "read", ("OWN_ONLY",)),
                _g("mod_sales", "create", ("OWN_ONLY", "DEPARTMENT")),
            ]
        ),
    )
    assert out == {"position": "Sales Rep", "inserted": 2, "updated": 0, "deleted": 0}
    rows = {
        (r["module_id"], r["action"]): r["scopes"]
        for r in fake_frappe.store["Vita Position Role Matrix"].values()
    }
    assert rows == {
        ("mod_sales", "read"): "OWN_ONLY",
        ("mod_sales", "create"): "DEPARTMENT,OWN_ONLY",
    }
    assert fake_frappe.cache().get_value("vita_position_matrix") is None
    audit = json.loads(next(iter(fake_frappe.store["Comment"].values()))["content"])
    assert audit["vita_audit"] == "upsert_position_role_matrix" and audit["detail"]["inserted"] == 2
    assert (
        fake_frappe.store["Comment"][next(iter(fake_frappe.store["Comment"]))]["reference_doctype"]
        == "Designation"
    )
    assert fake_frappe.db.after_commit.callbacks


def test_upsert_replace_update_and_revoke(fake_frappe: Any, api: Any, desig: None) -> None:
    api.upsert_position_role_matrix(
        "Sales Rep",
        json.dumps(
            [_g("mod_sales", "read", ("OWN_ONLY",)), _g("mod_sales", "write", ("OWN_ONLY",))]
        ),
    )
    out = api.upsert_position_role_matrix(
        "Sales Rep", json.dumps([_g("mod_sales", "read", ("COMPANY_ALL",))])
    )
    assert out == {"position": "Sales Rep", "inserted": 0, "updated": 1, "deleted": 1}
    assert {
        (r["action"], r["scopes"]) for r in fake_frappe.store["Vita Position Role Matrix"].values()
    } == {("read", "COMPANY_ALL")}
    out = api.upsert_position_role_matrix("Sales Rep", "[]")  # thu hồi hết = deny
    assert out["deleted"] == 1 and not fake_frappe.store["Vita Position Role Matrix"]
    again = api.upsert_position_role_matrix("Sales Rep", "[]")
    assert again == {"position": "Sales Rep", "inserted": 0, "updated": 0, "deleted": 0}


def test_matrix_cache_is_used_and_rebuilt(fake_frappe: Any, api: Any, desig: None) -> None:
    api.upsert_position_role_matrix(
        "Sales Rep", json.dumps([_g("mod_sales", "read", ("OWN_ONLY",))])
    )
    m = api._load_matrix()
    assert m["Sales Rep"][0].action == "read"
    assert fake_frappe.cache().get_value("vita_position_matrix") is not None
    fake_frappe.store["Vita Position Role Matrix"].clear()  # DB đổi nhưng cache còn
    assert api._load_matrix()["Sales Rep"]  # đọc từ cache
    api.on_matrix_change()  # hook Desk
    assert api._load_matrix() == {}
    fake_frappe.cache().set_value("vita_position_matrix", "garbage")
    assert api._load_matrix() == {}  # cache hỏng -> nạp lại từ DB
