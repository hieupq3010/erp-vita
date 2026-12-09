# ruff: noqa: S106, S107
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.omnichannel.domain import adapters as ad
from vita_erp.modules.omnichannel.domain import inbox as ib
from vita_erp.modules.omnichannel.domain import security as sec
from vita_erp.modules.omnichannel.domain.errors import ChannelDisabledError, SignatureError

ALL = frozenset(ad.CHANNELS)


def _zalo_body(ts: str = "1700000000", mid: str = "m1") -> bytes:
    return json.dumps(
        {
            "app_id": "app",
            "event_name": "user_send_text",
            "timestamp": ts,
            "sender": {"id": "u1"},
            "message": {"msg_id": mid, "text": "xin chào"},
        }
    ).encode()


def _zalo_sig(body: bytes, secret: str = "sec", ts: str = "1700000000") -> str:
    return "mac=" + hashlib.sha256(f"app{body.decode()}{ts}{secret}".encode()).hexdigest()


def test_zalo_signature_ok_and_bad() -> None:
    body = _zalo_body()
    a = ad.ZaloAdapter(app_id="app", oa_secret="sec")
    assert a.verify({"X-ZEvent-Signature": _zalo_sig(body)}, body)
    assert not a.verify({"X-ZEvent-Signature": _zalo_sig(body, secret="x")}, body)
    assert not a.verify({}, body)
    assert not ad.ZaloAdapter(app_id="app", oa_secret="").verify(
        {"X-ZEvent-Signature": _zalo_sig(body, "")}, body
    )


def test_meta_signature_ok_and_bad() -> None:
    body = b'{"object":"page","entry":[]}'
    good = "sha256=" + hmac.new(b"s3", body, hashlib.sha256).hexdigest()
    m = ad.MetaAdapter(app_secret="s3")
    assert m.verify({"x-hub-signature-256": good}, body)
    assert not m.verify({"X-Hub-Signature-256": good[:-1] + "0"}, body)
    assert not ad.MetaAdapter(app_secret="").verify({"X-Hub-Signature-256": good}, body)


def test_meta_challenge() -> None:
    assert (
        sec.verify_meta_challenge(mode="subscribe", token="t", expected_token="t", challenge="c1")
        == "c1"
    )
    assert (
        sec.verify_meta_challenge(mode="subscribe", token="x", expected_token="t", challenge="c1")
        is None
    )
    assert (
        sec.verify_meta_challenge(mode="subscribe", token="", expected_token="", challenge="c")
        is None
    )


def test_receive_webhook_rejects_bad_sig_and_disabled_channel() -> None:
    body = _zalo_body()
    a = ad.ZaloAdapter(app_id="app", oa_secret="sec")
    with pytest.raises(SignatureError):
        ad.receive_webhook(a, {"X-ZEvent-Signature": "mac=00"}, body, ALL)
    with pytest.raises(ChannelDisabledError):
        ad.receive_webhook(a, {"X-ZEvent-Signature": _zalo_sig(body)}, body, ALL - {ad.ZALO})
    msgs = ad.receive_webhook(a, {"X-ZEvent-Signature": _zalo_sig(body)}, body, ALL)
    assert [m.message_id for m in msgs] == ["m1"]


def test_disabled_channel_refuses_poll_and_ingest() -> None:
    mock = ad.MockAdapter(ad.FACEBOOK)
    with pytest.raises(ChannelDisabledError):
        ad.poll_channel(mock, 0, frozenset({ad.ZALO}))
    with pytest.raises(ChannelDisabledError):
        ib.Inbox().ingest(ad.InboundMessage(ad.FACEBOOK, "a", "u", "m", "x"), frozenset({ad.ZALO}))


def test_oa_events_ignored() -> None:
    body = json.dumps(
        {"event_name": "oa_send_text", "sender": {"id": "1"}, "message": {"msg_id": "z"}}
    ).encode()
    assert ad.ZaloAdapter(app_id="a", oa_secret="b").parse(body) == ()


def test_telephony_bearer_and_parse() -> None:
    t = ad.TelephonyAdapter(webhook_token="tok")
    body = json.dumps(
        {"call_id": "c1", "direction": "in", "from": "0912345678", "duration": 12}
    ).encode()
    assert t.verify({"Authorization": "Bearer tok"}, body)
    assert not t.verify({"Authorization": "Bearer nope"}, body)
    assert not t.verify({}, body)
    assert t.parse(body)[0].phone == "0912345678"


def test_inbox_state_rules_and_merge() -> None:
    box = ib.Inbox(default_assignee="sale1")
    r = box.ingest(ad.InboundMessage(ad.ZALO, "oa", "u1", "m1", "hi", phone="+84 912 345 678"), ALL)
    box.ingest(ad.InboundMessage(ad.FACEBOOK, "pg", "f9", "m2", "hello", phone="0912345678"), ALL)
    box.ingest(
        ad.InboundMessage(ad.WEBCHAT, "web", "w:x", "m3", "yo", phone="123"), ALL
    )  # SĐT sai: không gộp
    c = box.get(r.conv_id)
    assert c.assigned_to == "sale1" and c.unread == 1 and c.customer_key == "P:0912345678"
    assert len(box.customer_conversations("P:0912345678")) == 2
    assert box.get("webchat:web:w:x").customer_key == ""
    box.record_outbound(r.conv_id, "o1", "ok", True)
    assert box.get(r.conv_id).status == ib.WAITING and box.get(r.conv_id).unread == 0
    box.ingest(ad.InboundMessage(ad.ZALO, "oa", "u1", "m4", "again"), ALL)
    assert box.get(r.conv_id).status == ib.OPEN and box.get(r.conv_id).unread == 1
    assert box.assign(r.conv_id, "sale2").assigned_to == "sale2"
    with pytest.raises(Exception, match="không hợp lệ"):
        box.set_status(r.conv_id, "BAD")


def test_simulate_does_not_mutate() -> None:
    box = ib.Inbox()
    ib.simulate_ingest(box, ad.InboundMessage(ad.ZALO, "a", "u", "m", "x"), ALL)
    assert box.conversations() == ()


@given(st.lists(st.sampled_from(["a", "b", "c"]), min_size=1, max_size=30))
def test_repeated_webhook_never_writes_twice(ids: list[str]) -> None:
    box = ib.Inbox()
    for mid in ids:
        box.ingest(ad.InboundMessage(ad.ZALO, "oa", "u", mid, "t"), ALL)
    conv = box.get("zalo:oa:u")
    assert len(conv.messages) == len(set(ids))
    assert conv.unread == len(set(ids))


@given(st.binary(max_size=200), st.text(max_size=60))
def test_wrong_signature_always_rejected(body: bytes, header: str) -> None:
    good = "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest()
    ok = sec.verify_meta_signature(app_secret="k", raw_body=body, header=header)
    assert ok == (header.strip() == good)
    assert not sec.verify_meta_signature(app_secret="other", raw_body=body, header=good)


def test_redact_hides_secrets_and_pii() -> None:
    out = sec.redact(
        {
            "access_token": "abc",
            "n": {"Authorization": "Bearer xyz"},
            "t": "gọi 0912 345 678 a@b.vn access_token=ZZZ",
        }
    )
    s = json.dumps(out, ensure_ascii=False)
    assert (
        "abc" not in s
        and "xyz" not in s
        and "ZZZ" not in s
        and "0912" not in s
        and "a@b.vn" not in s
    )
