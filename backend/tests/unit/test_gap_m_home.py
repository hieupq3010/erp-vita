"""Gap M #3: 27 khối Hôm nay theo persona + 3 nút chính (domain thuần + home_blocks với frappe giả)."""

from __future__ import annotations

import importlib
from datetime import date
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.vita_core import home_catalog as hc

TODAY = date(2026, 12, 10)
CTX = hc.Ctx(today=TODAY, me="me@x", now_iso="2026-12-10 12:00:00")
SPECS = {b.id: b for b in hc.BLOCKS}


def test_catalog_has_27_unique_blocks_each_with_module_and_route() -> None:
    assert len(hc.BLOCKS) == 27
    assert all(b.module.startswith("mod_") and b.route.startswith("/vita/") for b in hc.BLOCKS)
    assert all(p in hc.PERSONAS for b in hc.BLOCKS for p in b.personas)


def test_approvals_pending_only_when_me_is_pending_approver() -> None:
    s = SPECS["approvals_pending"]
    ok = {
        "name": "A1",
        "status": "PENDING",
        "pending_approvers": ",me@x,other@x,",
        "sla_deadline": "2026-12-09",
    }
    not_me = {**ok, "pending_approvers": ",meme@x,"}  # không nhầm tiền tố
    closed = {**ok, "status": "APPROVED"}
    hit, alerts = hc.evaluate(s, [ok, not_me, closed], CTX)
    assert [r["name"] for r in hit] == ["A1"] and alerts == 1  # SLA hôm qua = cảnh báo


def test_deals_stalled_threshold_and_deleted() -> None:
    s = SPECS["deals_stalled"]
    rows = [
        {"name": "D1", "status": "Open", "stage_since": "2026-11-20", "title": "a"},  # 20 ngày
        {"name": "D2", "status": "Open", "stage_since": "2026-12-01", "title": "b"},  # 9 ngày
        {"name": "D3", "status": "Open", "stage_since": "2026-11-01", "is_deleted": 1},
        {"name": "D4", "status": "Won", "stage_since": "2026-01-01"},
    ]
    hit, _ = hc.evaluate(s, rows, CTX)
    assert [r["name"] for r in hit] == ["D1"]


def test_lead_unanswered_uses_hours() -> None:
    s = SPECS["leads_unanswered"]
    rows = [
        {"name": "L1", "status": "Open", "waiting_since": "2026-12-10 06:00:00", "lead_name": "x"},
        {"name": "L2", "status": "Open", "waiting_since": "2026-12-10 10:30:00", "lead_name": "y"},
        {
            "name": "L3",
            "status": "Replied",
            "waiting_since": "2026-12-01 00:00:00",
            "lead_name": "z",
        },
    ]
    assert [r["name"] for r in hc.evaluate(s, rows, CTX)[0]] == ["L1"]


def test_tender_delivery_due_uses_decimal_not_float() -> None:
    s = SPECS["tender_deliveries_due"]
    row = {"name": "T1", "due_date": "2026-12-12", "amount": "0.30", "paid_amount": "0.1"}
    assert (
        hc.evaluate(s, [row, {**row, "name": "T2", "paid_amount": "0.30"}], CTX)[0][0]["name"]
        == "T1"
    )


def test_lots_near_expiry_and_item_route() -> None:
    s = SPECS["lots_near_expiry"]
    rows = [
        {"name": "B1", "batch_id": "B1", "item": "I", "expiry_date": "2026-12-20"},
        {"name": "B2", "batch_id": "B2", "item": "I", "expiry_date": "2028-01-01"},
        {"name": "B3", "batch_id": "B3", "item": "I", "expiry_date": "2026-12-01", "disabled": 1},
    ]
    hit, alerts = hc.evaluate(s, rows, CTX)
    assert [r["name"] for r in hit] == ["B1"] and alerts == 0
    assert (
        hc.item_of(SPECS["deals_hot"], {"name": "D9", "title": "t", "stage": "s"})["route"]
        == "/vita/crm/deals/D9"
    )


def _can_of(grants: set[tuple[str, str]]) -> Any:
    return lambda m, a: (m, a) in grants


def test_persona_inferred_from_permissions_not_titles() -> None:
    assert hc.infer_personas(_can_of({("mod_crm", "create")})) == ("sales",)
    got = hc.infer_personas(_can_of({("mod_approvals", "approve"), ("mod_inventory_ops", "write")}))
    assert got == ("approver", "warehouse")
    assert hc.infer_personas(_can_of(set())) == ()


def test_primary_actions_follow_persona_and_permission() -> None:
    can = _can_of(
        {
            ("mod_inventory_ops", "write"),
            ("mod_projects", "create"),
            ("mod_hrm", "read"),
            ("mod_crm", "create"),
        }
    )
    acts = hc.pick_actions(("warehouse",), can)
    assert [a.id for a in acts][:2] == ["issue_stock", "receive_stock"] and len(acts) == 3
    # vai không có quyền không bao giờ thấy nút
    assert hc.pick_actions(("approver",), _can_of(set())) == []
    sales = hc.pick_actions(("sales",), can)
    assert sales[0].id == "new_deal"


@given(
    grants=st.sets(st.sampled_from([(a.module, a.action) for a in hc.ACTIONS])),
    personas=st.lists(st.sampled_from(hc.PERSONAS), unique=True, max_size=4),
)
def test_property_actions_at_most_3_and_always_permitted(
    grants: set[tuple[str, str]], personas: list[str]
) -> None:
    acts = hc.pick_actions(personas, _can_of(grants))
    assert len(acts) <= hc.PRIMARY_MAX
    assert all((a.module, a.action) in grants for a in acts)
    assert len({a.id for a in acts}) == len(acts)


@given(st.lists(st.sampled_from(hc.PERSONAS), unique=True, max_size=7))
def test_property_block_rank_is_total_order(personas: list[str]) -> None:
    ranks = [hc.block_rank(b, personas) for b in hc.BLOCKS]
    assert len(set(ranks)) == len(ranks)


# ---------------------------------------------------------------- home_blocks với frappe giả
def _shell(
    fake_frappe: Any,
    monkeypatch: pytest.MonkeyPatch,
    grants: set[tuple[str, str]],
    rows: dict[str, list[dict[str, Any]]],
) -> Any:
    mod = importlib.import_module("vita_erp.vita_core.shell_api")
    fa = mod.frappe_api
    monkeypatch.setattr(
        fa.registry,
        "effective_state",
        lambda _r: {m: True for m in {g[0] for g in grants} | {"mod_inventory"}},
    )
    monkeypatch.setattr(fa, "requested_modules", lambda: {})
    monkeypatch.setattr(fa, "can", lambda m, a, _r=None: (m, a) in grants)
    monkeypatch.setattr(fa, "action_predicate", lambda m, a: lambda _rec: (m, a) in grants)
    monkeypatch.setattr(mod, "_block_rows", lambda spec: list(rows.get(spec.doctype, [])))
    fake_frappe.session.user = "me@x"
    monkeypatch.setattr(mod.frappe.utils, "now", lambda: "2026-12-10 12:00:00", raising=False)
    return mod


def test_home_blocks_hides_blocks_without_permission(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    deal = {
        "name": "D1",
        "title": "Deal A",
        "stage": "Đàm phán",
        "probability": 80,
        "status": "Open",
        "owner": "x",
        "amount": "5000000",
        "stage_since": "2026-11-01",
    }
    rows = {
        "Vita Deal": [deal],
        "Vita Retail Order": [
            {"name": "R1", "customer": "K", "stage": "NEW", "total": "100", "owner": "x"}
        ],
    }
    mod = _shell(fake_frappe, monkeypatch, {("mod_crm", "read"), ("mod_crm", "create")}, rows)
    out = mod.home_blocks()
    ids = [b["id"] for b in out["blocks"]]
    assert "deals_hot" in ids and "deals_stalled" in ids
    assert "retail_orders_open" not in ids  # không có quyền mod_retail
    assert out["personas"] == ["sales"] and out["actions"][0]["id"] == "new_deal"
    hot = next(b for b in out["blocks"] if b["id"] == "deals_hot")
    assert hot["count"] == 1 and hot["amount"] == "5000000"


def test_home_blocks_no_permission_means_no_blocks_no_actions(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _shell(
        fake_frappe,
        monkeypatch,
        set(),
        {"Vita Deal": [{"name": "D", "status": "Open", "probability": 90}]},
    )
    out = mod.home_blocks()
    assert out["blocks"] == [] and out["actions"] == [] and out["personas"] == []


# ---------------------------------------------------------------- avatar + đặt lại menu
import base64  # noqa: E402

from vita_erp.vita_core import shell_logic as sl  # noqa: E402
from vita_erp.vita_core.errors import InvalidArgumentError  # noqa: E402

PNG = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) + b"x" * 20
JPG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"x" * 20
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"x" * 8


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def test_clean_avatar_detects_type_by_magic_not_by_client_claim() -> None:
    assert sl.clean_avatar(_b64(PNG)).startswith("data:image/png;base64,")
    assert sl.clean_avatar("data:image/svg+xml;base64," + _b64(JPG)).startswith(
        "data:image/jpeg;base64,"
    )  # tên giả bị bỏ
    assert sl.clean_avatar(_b64(WEBP)).startswith("data:image/webp;base64,")


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "%%%",
        _b64(b"<svg onload=alert(1)>"),
        _b64(b"GIF89a" + b"x" * 30),
        _b64(PNG + b"x" * sl.AVATAR_MAX_BYTES),
    ],
)
def test_clean_avatar_rejects(bad: str) -> None:
    with pytest.raises(InvalidArgumentError):
        sl.clean_avatar(bad)


def test_upload_avatar_stores_pref_and_audits(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = importlib.import_module("vita_erp.vita_core.shell_api")
    monkeypatch.setattr(mod, "frappe", fake_frappe)
    saved: dict[str, Any] = {}
    monkeypatch.setattr(
        mod, "_pref_set", lambda user, key, value: saved.update({(user, key): value})
    )
    monkeypatch.setattr(mod, "_pref_get", lambda user, key: (None, saved.get((user, key))))
    monkeypatch.setattr(mod.frappe_api, "write_audit", lambda *_a, **_k: None)
    monkeypatch.setattr(mod.frappe_api, "active_employee", lambda *_a, **_k: None)
    fake_frappe.session.user = "me@x"
    fake_frappe.db.get_value = lambda *_a, **_k: {
        "full_name": "Me",
        "mobile_no": "",
        "email": "me@x",
    }
    out = mod.upload_avatar(_b64(PNG))
    assert (
        out["avatar"].startswith("data:image/png;base64,")
        and saved[("me@x", "avatar")] == out["avatar"]
    )
    assert mod.remove_avatar()["avatar"] == ""
    with pytest.raises(Exception, match="PNG"):
        mod.upload_avatar(_b64(b"not an image at all"))


def test_reset_menu_config_one_or_all(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    mod = importlib.import_module("vita_erp.vita_core.shell_api")
    monkeypatch.setattr(
        mod, "frappe", fake_frappe
    )  # module có thể đã bind frappe giả của test trước
    monkeypatch.setattr(mod.frappe_api, "require_admin", lambda: None)
    monkeypatch.setattr(mod.frappe_api, "write_audit", lambda *_a, **_k: None)
    for n in ("A", "B"):
        fake_frappe.put("Vita Menu Config", n, position=n, items_json="[]")
    assert mod.reset_menu_config("A") == {"position": "A", "reset": 1}
    assert list(fake_frappe.store["Vita Menu Config"]) == ["B"]
    assert mod.reset_menu_config()["reset"] == 1 and not fake_frappe.store["Vita Menu Config"]
