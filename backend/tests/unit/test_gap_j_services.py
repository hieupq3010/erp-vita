"""Gap J: dịch vụ Hộp thư (link thanh toán trung thực), Tri thức (vòng đời) và job nhắc họp (frappe giả)."""

from __future__ import annotations

import importlib
import json
from datetime import datetime
from typing import Any

import pytest
from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError


def _allow_all(mod: Any, monkeypatch: pytest.MonkeyPatch, *, approve: bool = True) -> None:
    monkeypatch.setattr(mod, "check", lambda *_a, **_k: None)
    if hasattr(mod, "can"):
        monkeypatch.setattr(
            mod, "can", lambda _m, action, *_r: approve if action == "approve" else True
        )


# ---------------------------------------------------------------- Hộp thư
def test_payment_link_without_adapter_is_honest_503(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = importlib.import_module("vita_erp.modules.omnichannel.services.inbox_service")
    ports = importlib.import_module("vita_erp.modules.omnichannel.ports")
    _allow_all(inbox, monkeypatch)
    fake_frappe.put("Vita Omni Conversation", "C1", channel="webchat", status="OPEN")
    monkeypatch.setattr(inbox, "payment_link_port", lambda _r: ports.NullPaymentLinks())
    with pytest.raises(ports.PaymentNotConfiguredError) as ei:
        inbox.send_payment_link("C1", "1500000")
    assert ei.value.http_status == 503
    assert not fake_frappe.store.get("Vita Omni Message")  # không ghi tin giả


def test_payment_link_sends_link_through_channel(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = importlib.import_module("vita_erp.modules.omnichannel.services.inbox_service")
    ports = importlib.import_module("vita_erp.modules.omnichannel.ports")
    _allow_all(inbox, monkeypatch)
    fake_frappe.put("Vita Omni Conversation", "C1", channel="webchat", status="OPEN")
    sent: list[str] = []

    class _Port:
        def create_link(self, *, amount: Any, ref_doctype: str, ref_name: str) -> Any:
            assert (str(amount), ref_doctype, ref_name) == (
                "1500000",
                "Vita Omni Conversation",
                "C1",
            )
            return ports.PaymentLink("https://pay.example/abc", "123", amount)

    monkeypatch.setattr(inbox, "payment_link_port", lambda _r: _Port())
    monkeypatch.setattr(
        inbox,
        "send_message",
        lambda _c, text: sent.append(text) or {"name": "C1", "external_id": "e1"},
    )
    out = inbox.send_payment_link("C1", "1500000", "SO-9")
    assert out["checkout_url"] == "https://pay.example/abc" and out["order_code"] == "123"
    assert "https://pay.example/abc" in sent[0] and "1.500.000" in sent[0]
    with pytest.raises(InvalidArgumentError):
        inbox.send_payment_link("C1", "0")


def test_update_contact_and_tag_write_and_audit(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = importlib.import_module("vita_erp.modules.omnichannel.services.inbox_service")
    _allow_all(inbox, monkeypatch)
    fake_frappe.put(
        "Vita Omni Conversation", "C1", channel="zalo", status="open", unread=2, phone=""
    )
    inbox.update_contact("C1", phone="0905 111 222", note="Khách quen")
    row = fake_frappe.row("Vita Omni Conversation", "C1")
    assert row["phone"] == "0905111222" and row["note"] == "Khách quen"
    inbox.tag_attribution("C1", ad_id="AD1", post_id="")
    assert fake_frappe.row("Vita Omni Conversation", "C1")["ad_id"] == "AD1"
    with pytest.raises(InvalidArgumentError):
        inbox.update_contact("C1", phone="abc")
    got = inbox.get_conversation("C1")
    assert got["status"] == "OPEN"  # trạng thái cũ viết thường được chuẩn hoá
    assert fake_frappe.row("Vita Omni Conversation", "C1")["unread"] == 0


# ---------------------------------------------------------------- Tri thức
def test_kb_lifecycle_and_self_approval_blocked(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = importlib.import_module("vita_erp.modules.collab.services.knowledge_service")
    _allow_all(svc, monkeypatch)
    fake_frappe.session.user = "author@x"
    made = svc.save_article("", "Quy trình A", "Nội dung")
    name = made["name"]
    fake_frappe.row("Vita KB Article", name)["owner"] = "author@x"
    assert made["status"] == "draft" and made["slug"] == "quy-trinh-a"
    svc.submit_article(name)
    with pytest.raises(InvalidArgumentError):  # tác giả tự duyệt
        svc.review_article(name, "approve")
    with pytest.raises(InvalidArgumentError):  # đang chờ duyệt không sửa
        svc.save_article(name, "Quy trình A", "Sửa")
    fake_frappe.session.user = "boss@x"
    with pytest.raises(InvalidArgumentError):  # từ chối phải có lý do
        svc.review_article(name, "reject")
    svc.review_article(name, "reject", "Thiếu số liệu")
    assert fake_frappe.row("Vita KB Article", name)["status"] == "rejected"
    fake_frappe.session.user = "author@x"
    svc.save_article(name, "Quy trình A", "Đã bổ sung")
    svc.submit_article(name)
    fake_frappe.session.user = "boss@x"
    res = svc.review_article(name, "approve", make_public=True)
    row = fake_frappe.row("Vita KB Article", name)
    assert res["status"] == "published" and row["is_public"] == 1 and row["audience"] == "public"
    with pytest.raises(InvalidArgumentError):
        svc.delete_article(name)  # đã xuất bản: chỉ lưu trữ
    fake_frappe.session.user = "author@x"
    svc.save_article(
        name, "Quy trình A", "Sửa sau xuất bản"
    )  # tác giả sửa -> về nháp, rời cổng công khai
    row = fake_frappe.row("Vita KB Article", name)
    assert (row["status"], row["is_public"], row["audience"]) == ("draft", 0, "internal")


def test_kb_stranger_cannot_edit(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    svc = importlib.import_module("vita_erp.modules.collab.services.knowledge_service")
    _allow_all(svc, monkeypatch, approve=False)
    fake_frappe.put("Vita KB Article", "K1", title="t", answer="a", status="draft", owner="a@x")
    fake_frappe.session.user = "other@x"
    with pytest.raises(PermissionDeniedError):
        svc.save_article("K1", "t", "b")
    assert svc.list_articles()["items"] == []  # nháp của người khác không lộ


# ---------------------------------------------------------------- Nhắc họp
def _reminders(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    rs = importlib.import_module("vita_erp.modules.collab.services.reminder_service")
    notify_mod = importlib.import_module("vita_erp.vita_core.notify")
    monkeypatch.setattr(rs, "_enabled", lambda: True)
    monkeypatch.setattr(notify_mod, "notify_push", lambda *_a, **_k: False)
    sent: list[tuple[str, str]] = []

    def _record(
        users: Any, _kind: str, _title: str, *_a: Any, dedupe_key: str = "", **_k: Any
    ) -> int:
        n = 0
        for u in dict.fromkeys(users):
            if (u, dedupe_key) in sent:
                continue
            sent.append((u, dedupe_key))
            n += 1
        return n

    # Ghi nhận người nhận ngay tại ranh giới dịch vụ; không phụ thuộc vào bản `frappe` giả
    # mà module notify đã nạp từ các test trước (cô lập thứ tự chạy).
    monkeypatch.setattr(rs, "notify", _record)
    rs.sent = sent  # type: ignore[attr-defined]
    return rs


def test_event_reminder_sent_once_per_occurrence(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    rs = _reminders(fake_frappe, monkeypatch)
    start = datetime(2026, 12, 10, 9, 0)
    fake_frappe.put(
        "Vita Calendar Event", "E1", title="Giao ban", organizer="o@x", starts_at=start,
        ends_at=datetime(2026, 12, 10, 10, 0), attendees_json=json.dumps(["a@x"]), remind_minutes=15,
        status="CONFIRMED", visibility="PUBLIC", recurrence="NONE", room="A",
    )  # fmt: skip
    early = rs.send_event_reminders(datetime(2026, 12, 10, 8, 30))
    assert early == {"events": 0, "meetings": 0}  # chưa tới giờ nhắc
    first = rs.send_event_reminders(datetime(2026, 12, 10, 8, 47))
    assert first["events"] == 2  # người tổ chức + 1 người mời
    again = rs.send_event_reminders(datetime(2026, 12, 10, 8, 50))
    assert again["events"] == 0  # idempotent: không nhắc lần hai
    assert {u for u, _ in rs.sent} == {"o@x", "a@x"}


def test_meeting_reminder_and_module_off(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    rs = _reminders(fake_frappe, monkeypatch)
    fake_frappe.put(
        "Vita Meeting", "M1", title="Họp tuần", organizer="o@x", starts_at=datetime(2026, 12, 10, 9, 0),
        status="DRAFT", participants_json=json.dumps({"p@x": "ATTENDEE"}), room="", calendar_event="",
    )  # fmt: skip
    out = rs.send_event_reminders(datetime(2026, 12, 10, 8, 46))
    assert out["meetings"] == 2
    monkeypatch.setattr(rs, "_enabled", lambda: False)
    assert rs.send_event_reminders(datetime(2026, 12, 10, 8, 46)) == {"events": 0, "meetings": 0}


# ---------------------------------------------------------------- Marketing (đồng bộ qua adapter)
def test_sync_without_meta_keys_is_honest_503(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mk = importlib.import_module("vita_erp.modules.omnichannel.services.marketing_service")
    http = importlib.import_module("vita_erp.vita_core.integration_http")
    _allow_all(mk, monkeypatch)
    monkeypatch.setattr(mk, "enabled_channels", lambda: frozenset({"facebook", "fb_ads"}))
    for call in (
        lambda: mk.sync_ad_spend("yesterday"),
        lambda: mk.sync_posts(5),
        lambda: mk.post_comments("123"),
    ):
        with pytest.raises(http.IntegrationNotConfiguredError) as ei:
            call()
        assert ei.value.http_status == 503
    with pytest.raises(InvalidArgumentError):
        mk.sync_ad_spend("last_7d")  # chỉ today/yesterday để mỗi dòng là một ngày


def test_ad_spend_upsert_is_idempotent_and_summarised(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mk = importlib.import_module("vita_erp.modules.omnichannel.services.marketing_service")
    _allow_all(mk, monkeypatch)
    row = {
        "spend_date": "2026-12-01",
        "channel": "fb_ads",
        "campaign_id": "C1",
        "spend": "1000000",
        "revenue": "5000000",
        "leads": 4,
    }
    assert mk.save_ad_spend(row)["created"] is True
    assert (
        mk.save_ad_spend({**row, "spend": "1200000"})["created"] is False
    )  # cùng ngày/kênh/chiến dịch: cập nhật
    assert len(fake_frappe.store["Vita Ad Spend"]) == 1
    fake_frappe.store["Vita Ad Spend"][next(iter(fake_frappe.store["Vita Ad Spend"]))][
        "spend_date"
    ] = "2026-12-01"
    rep = mk.list_ad_spend()
    assert rep["total"]["cir_pct"] == "24.0"  # 1.200.000 / 5.000.000
    assert rep["campaigns"][0]["cpl"] == "300000"
