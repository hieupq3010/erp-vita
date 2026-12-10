"""Gửi Web Push thật (pywebpush) tới một HTTP Push Receiver cục bộ giả lập FCM/Mozilla.

Receiver là `http.server` trong thread: nhận đúng yêu cầu pywebpush gửi (mã hoá RFC 8291, xác thực
VAPID RFC 8292), test kiểm header, kiểm chữ ký JWT ES256 bằng khoá công khai, GIẢI MÃ payload bằng
khoá của thiết bị rồi so với bản gốc. Không cần bench/mạng ngoài; chỉ thay `frappe` bằng bản giả.
"""

from __future__ import annotations

import base64
import importlib
import importlib.util
import json
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import http_ece
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from unit import fake_frappe as ff
from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.push_logic import MAX_ATTEMPTS

ROOT = Path(__file__).resolve().parents[3]
SUB = "Vita Push Subscription"
SUBJECT = "mailto:it@vita.example"


def _load_keygen() -> Any:
    spec = importlib.util.spec_from_file_location(
        "gen_vapid", ROOT / "scripts" / "generate_vapid_keys.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class Receiver:
    """Giả lập dịch vụ đẩy: mỗi đường dẫn có kịch bản [(status, headers), ...]; phần tử cuối lặp lại."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.script: dict[str, list[tuple[int, dict[str, str]]]] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": body,
                    }
                )
                steps = outer.script.get(self.path, [(201, {})])
                status, headers = steps.pop(0) if len(steps) > 1 else steps[0]
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_a: Any) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def hits(self, path: str) -> list[dict[str, Any]]:
        return [r for r in self.requests if r["path"] == path]


class Device:
    """Thiết bị giả: cặp khoá p256dh + auth như PushSubscription của trình duyệt."""

    def __init__(self) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\x0d\x0e\x0f\x10"
        pub = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        self.p256dh = _b64e(pub)
        self.auth_b64 = _b64e(self.auth)

    def decrypt(self, body: bytes) -> str:
        raw = http_ece.decrypt(
            body, private_key=self.key, auth_secret=self.auth, version="aes128gcm"
        )
        return raw.decode("utf-8")


def verify_vapid(auth_header: str, expected_pub: str, aud: str) -> dict[str, Any]:
    """Kiểm `Authorization: vapid t=<JWT>,k=<khoá công khai>`: chữ ký ES256 và các claim."""
    scheme, _, rest = auth_header.partition(" ")
    assert scheme.lower() == "vapid"
    parts = dict(p.strip().split("=", 1) for p in rest.split(","))
    assert parts["k"] == expected_pub
    head, claims, sig = parts["t"].split(".")
    assert json.loads(_b64d(head)) == {"typ": "JWT", "alg": "ES256"}
    raw_sig = _b64d(sig)
    assert len(raw_sig) == 64
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _b64d(parts["k"]))
    der = encode_dss_signature(
        int.from_bytes(raw_sig[:32], "big"), int.from_bytes(raw_sig[32:], "big")
    )
    pub.verify(der, f"{head}.{claims}".encode("ascii"), ec.ECDSA(hashes.SHA256()))
    payload: dict[str, Any] = json.loads(_b64d(claims))
    assert payload["aud"] == aud and payload["sub"] == SUBJECT
    assert time.time() < payload["exp"] <= time.time() + 24 * 3600
    return payload


@pytest.fixture
def rx() -> Iterator[Receiver]:
    r = Receiver()
    r.thread.start()
    try:
        yield r
    finally:
        r.server.shutdown()
        r.server.server_close()


@pytest.fixture
def keys() -> tuple[str, str]:
    return _load_keygen().generate_keypair()


class Env:
    def __init__(self, fake: ff.FakeFrappe, push: Any, api: Any, delays: list[int]) -> None:
        self.fake, self.push, self.api, self.delays = fake, push, api, delays
        self._n = 0

    def add(self, endpoint: str, user: str = "a@x", dev: Device | None = None) -> Device:
        d = dev or Device()
        self._n += 1
        self.fake.put(
            SUB,
            f"PS-{self._n:03d}",
            user=user,
            endpoint=endpoint,
            p256dh=d.p256dh,
            auth=d.auth_b64,
            endpoint_hash=f"h{self._n}",
        )
        return d

    def names(self) -> list[str]:
        return sorted(self.fake.store.get(SUB, {}))


@pytest.fixture
def env(fake_frappe: ff.FakeFrappe, keys: tuple[str, str]) -> Iterator[Env]:
    # push/push_api giữ tham chiếu `frappe` lúc import: nạp lại sau khi cài bản giả mới
    for m in ("vita_erp.vita_core.push", "vita_erp.vita_core.push_api"):
        sys.modules.pop(m, None)
    push = importlib.import_module("vita_erp.vita_core.push")
    api = importlib.import_module("vita_erp.vita_core.push_api")
    pub, priv = keys
    fake_frappe.conf.update(
        {
            "vita_push_vapid_public_key": pub,
            "vita_push_vapid_private_key": priv,
            "vita_push_vapid_subject": SUBJECT,
            "vita_push_allow_local_endpoint": True,
        }
    )
    delays: list[int] = []
    push._sleep = delays.append  # không chờ thật
    fake_frappe.session.user = "a@x"

    def enqueue(method: str, **kw: Any) -> None:  # worker giả: chạy ngay trong tiến trình
        for k in ("queue", "enqueue_after_commit"):
            kw.pop(k, None)
        mod, _, fn = method.rpartition(".")
        getattr(importlib.import_module(mod), fn)(**kw)

    fake_frappe.enqueue = enqueue  # type: ignore[attr-defined]
    try:
        yield Env(fake_frappe, push, api, delays)
    finally:
        for m in ("vita_erp.vita_core.push", "vita_erp.vita_core.push_api"):
            sys.modules.pop(m, None)


# ---------- gửi thật: header, VAPID, mã hoá ----------


def test_send_ok_headers_vapid_and_decrypted_payload(
    env: Env, rx: Receiver, keys: tuple[str, str]
) -> None:
    dev = env.add(f"{rx.base}/ok/1")
    payload = env.push.build_payload("Duyệt PO-001", "Cần duyệt trước 17h", "/vita/approvals")
    assert env.push.send_push_job("a@x", payload) == 1

    (req,) = rx.hits("/ok/1")
    h = req["headers"]
    assert h["content-encoding"] == "aes128gcm"
    assert h["ttl"] == str(env.push.TTL) and int(h["ttl"]) > 0
    verify_vapid(h["authorization"], keys[0], rx.base)
    plain = dev.decrypt(req["body"])
    assert plain == payload
    assert json.loads(plain) == {
        "title": "Duyệt PO-001",
        "body": "Cần duyệt trước 17h",
        "url": "/vita/approvals",
    }
    assert env.names() == ["PS-001"] and not env.fake.error_logs


def test_vapid_signature_fails_with_foreign_key(env: Env, rx: Receiver) -> None:
    env.add(f"{rx.base}/ok/2")
    env.push.send_push_job("a@x", env.push.build_payload("t", "", ""))
    other_pub, _ = _load_keygen().generate_keypair()
    with pytest.raises((AssertionError, InvalidSignature)):
        verify_vapid(rx.hits("/ok/2")[0]["headers"]["authorization"], other_pub, rx.base)


def test_each_device_gets_its_own_ciphertext(env: Env, rx: Receiver) -> None:
    d1, d2 = env.add(f"{rx.base}/d/1"), env.add(f"{rx.base}/d/2")
    payload = env.push.build_payload("Hai máy", "", "")
    assert env.push.send_push_job("a@x", payload) == 2
    b1, b2 = rx.hits("/d/1")[0]["body"], rx.hits("/d/2")[0]["body"]
    assert b1 != b2 and d1.decrypt(b1) == payload == d2.decrypt(b2)
    with pytest.raises(Exception):
        d1.decrypt(b2)


def test_other_users_devices_untouched(env: Env, rx: Receiver) -> None:
    env.add(f"{rx.base}/me", user="a@x")
    env.add(f"{rx.base}/other", user="b@x")
    env.push.send_push_job("a@x", env.push.build_payload("t", "", ""))
    assert len(rx.hits("/me")) == 1 and rx.hits("/other") == []


# ---------- 404/410 xoá, 429/5xx thử lại có giới hạn ----------


@pytest.mark.parametrize("status", [410, 404])
def test_expired_subscription_is_deleted(env: Env, rx: Receiver, status: int) -> None:
    rx.script["/gone"] = [(status, {})]
    env.add(f"{rx.base}/gone")
    env.add(f"{rx.base}/alive")
    assert env.push.send_push_job("a@x", env.push.build_payload("t", "", "")) == 1
    assert env.names() == ["PS-002"]  # chỉ máy hết hạn bị xoá
    assert len(rx.hits("/gone")) == 1 and env.delays == []  # không thử lại


def test_429_honours_retry_after_then_succeeds(env: Env, rx: Receiver) -> None:
    rx.script["/busy"] = [(429, {"Retry-After": "7"}), (201, {})]
    env.add(f"{rx.base}/busy")
    env.push.send_push_job("a@x", env.push.build_payload("t", "", ""))
    assert len(rx.hits("/busy")) == 2 and env.delays == [7]
    assert env.names() == ["PS-001"] and not env.fake.error_logs


def test_5xx_backoff_is_bounded_and_keeps_subscription(env: Env, rx: Receiver) -> None:
    rx.script["/down"] = [(503, {})]
    env.add(f"{rx.base}/down")
    assert env.push.send_push_job("a@x", env.push.build_payload("t", "", "")) == 0
    assert len(rx.hits("/down")) == MAX_ATTEMPTS == 4
    assert env.delays == [2, 4, 8]  # luỹ thừa 2, mỗi lần gấp đôi, dưới trần
    assert env.names() == ["PS-001"]  # lỗi tạm thời không xoá thiết bị
    assert any("HTTP 503" in str(e["title"]) for e in env.fake.error_logs)


def test_other_4xx_is_logged_not_retried_not_deleted(env: Env, rx: Receiver) -> None:
    rx.script["/forbidden"] = [(403, {})]
    env.add(f"{rx.base}/forbidden")
    env.push.send_push_job("a@x", env.push.build_payload("t", "", ""))
    assert len(rx.hits("/forbidden")) == 1 and env.delays == []
    assert env.names() == ["PS-001"] and any(
        "HTTP 403" in str(e["title"]) for e in env.fake.error_logs
    )


def test_redirect_is_not_followed(env: Env, rx: Receiver) -> None:
    rx.script["/redir"] = [(302, {"Location": f"{rx.base}/elsewhere"})]
    env.add(f"{rx.base}/redir")
    env.push.send_push_job("a@x", env.push.build_payload("t", "", ""))
    assert rx.hits("/elsewhere") == []


def test_network_error_retries_then_gives_up(env: Env) -> None:
    env.add("http://127.0.0.1:9/never")  # cổng đóng
    assert env.push.send_push_job("a@x", env.push.build_payload("t", "", "")) == 0
    assert len(env.delays) == 3 and env.names() == ["PS-001"]


# ---------- SSRF: endpoint ngoài danh sách bị chặn và dọn ----------


def test_disallowed_endpoint_never_requested_and_removed(
    env: Env, rx: Receiver, fake_frappe: ff.FakeFrappe
) -> None:
    fake_frappe.conf["vita_push_allow_local_endpoint"] = False  # như production
    env.add(f"{rx.base}/x")
    assert env.push.send_push_job("a@x", env.push.build_payload("t", "", "")) == 0
    assert rx.requests == [] and env.names() == []


def test_disabled_without_keys_sends_nothing(
    env: Env, rx: Receiver, fake_frappe: ff.FakeFrappe
) -> None:
    fake_frappe.conf["vita_push_vapid_private_key"] = ""
    env.add(f"{rx.base}/x")
    assert env.push.send_push_job("a@x", "{}") == 0 and rx.requests == []
    assert env.push.notify_push("a@x", "t") is False


def test_private_key_never_exposed_by_config_api(env: Env, keys: tuple[str, str]) -> None:
    cfg = env.api.push_config()
    assert cfg["enabled"] is True and cfg["public_key"] == keys[0]
    assert keys[1] not in json.dumps(cfg)


def test_private_key_from_environment(
    env: Env, fake_frappe: ff.FakeFrappe, monkeypatch: pytest.MonkeyPatch, keys: tuple[str, str]
) -> None:
    fake_frappe.conf["vita_push_vapid_private_key"] = ""
    assert env.push.push_enabled() is False
    monkeypatch.setenv("VAPID_PRIVATE_KEY", keys[1])
    assert env.push.push_enabled() is True


# ---------- notify_push xếp hàng đúng ----------


def test_notify_push_enqueues_payload_and_delivers(env: Env, rx: Receiver) -> None:
    dev = env.add(f"{rx.base}/n")
    assert (
        env.push.notify_push("a@x", "Phiếu mới", "Liên hệ 0912345678 / a@b.vn", "/vita/approvals")
        is True
    )
    plain = json.loads(dev.decrypt(rx.hits("/n")[0]["body"]))
    assert (
        plain["title"] == "Phiếu mới"
        and "0912345678" not in plain["body"]
        and "a@b.vn" not in plain["body"]
    )
    assert env.push.notify_push("nobody@x", "t") is False  # chưa có máy nào


# ---------- API đăng ký: RBAC, https, hạn mức ----------


def _sub_args(endpoint: str) -> dict[str, str]:
    d = Device()
    return {"endpoint": endpoint, "p256dh": d.p256dh, "auth": d.auth_b64, "user_agent": "UA"}


def test_subscribe_requires_login(env: Env, fake_frappe: ff.FakeFrappe) -> None:
    fake_frappe.session.user = "Guest"
    with pytest.raises(Exception, match="đăng nhập"):
        env.api.push_subscribe(**_sub_args("https://fcm.googleapis.com/fcm/send/abc"))


def test_subscribe_rejects_http_and_private_hosts_in_production(
    env: Env, fake_frappe: ff.FakeFrappe
) -> None:
    fake_frappe.conf["vita_push_allow_local_endpoint"] = False
    for bad in (
        "http://fcm.googleapis.com/fcm/send/abc",
        "https://127.0.0.1/x",
        "https://localhost/x",
        "http://127.0.0.1:8000/x",
        "https://10.0.0.5/x",
        "https://[::1]/x",
        "https://169.254.169.254/latest",
        "https://evil.example.com/x",
    ):
        with pytest.raises(InvalidArgumentError):
            env.api.push_subscribe(**_sub_args(bad))
    assert env.names() == []


def test_dev_flag_allows_loopback_only(env: Env) -> None:
    env.api.push_subscribe(**_sub_args("http://127.0.0.1:9999/x"))
    with pytest.raises(InvalidArgumentError):
        env.api.push_subscribe(**_sub_args("http://10.0.0.5/x"))
    with pytest.raises(InvalidArgumentError):
        env.api.push_subscribe(**_sub_args("http://evil.example.com/x"))
    assert len(env.names()) == 1


def test_user_only_manages_own_subscriptions(env: Env, fake_frappe: ff.FakeFrappe) -> None:
    ep = "https://fcm.googleapis.com/fcm/send/mine"
    env.api.push_subscribe(**_sub_args(ep))
    fake_frappe.session.user = "b@x"
    assert env.api.push_unsubscribe(endpoint=ep) == {"removed": 0}  # không xoá máy của người khác
    assert env.api.push_unsubscribe() == {"removed": 0}
    assert len(env.names()) == 1
    fake_frappe.session.user = "a@x"
    assert env.api.push_unsubscribe(endpoint=ep) == {"removed": 1}
    assert env.names() == []


def test_subscribe_is_idempotent_per_endpoint(env: Env) -> None:
    args = _sub_args("https://fcm.googleapis.com/fcm/send/same")
    env.api.push_subscribe(**args)
    out = env.api.push_subscribe(**args)
    assert out == {"subscribed": True, "count": 1} and len(env.names()) == 1


def test_per_user_limit_evicts_oldest_keeps_newest(env: Env) -> None:
    limit = env.api.MAX_SUBSCRIPTIONS_PER_USER
    for i in range(limit):  # tên PS-xxx xếp trước tên do API tạo => "cũ" hơn
        env.add(f"https://fcm.googleapis.com/fcm/send/old{i}", user="a@x")
    env.add("https://fcm.googleapis.com/fcm/send/other-user", user="b@x")
    out = env.api.push_subscribe(**_sub_args("https://fcm.googleapis.com/fcm/send/newest"))
    assert out["count"] == limit
    names = env.names()
    assert "PS-001" not in names  # cũ nhất bị gỡ
    assert any(r["endpoint"].endswith("newest") for r in env.fake.store[SUB].values())
    assert any(r["user"] == "b@x" for r in env.fake.store[SUB].values())  # người khác không bị đụng


def test_keygen_format(keys: tuple[str, str]) -> None:
    pub, priv = keys
    assert len(_b64d(pub)) == 65 and _b64d(pub)[0] == 4 and len(_b64d(priv)) == 32
    assert "=" not in pub and "=" not in priv
    gen = _load_keygen()
    assert (
        gen.valid_subject("mailto:a@b.vn")
        and not gen.valid_subject("ftp://x")
        and not gen.valid_subject("mailto:")
    )
    text = gen.env_text(pub, priv, "mailto:a@b.vn")
    assert text.splitlines()[0].startswith("VAPID_PUBLIC_KEY=") and len(text.splitlines()) == 3


def test_push_test_sends_to_own_devices_once_per_cooldown(env: Env, rx: Receiver) -> None:
    with pytest.raises(InvalidArgumentError, match="Chưa có máy"):
        env.api.push_test()
    dev = env.add(f"{rx.base}/t", user="a@x")
    env.add(f"{rx.base}/other", user="b@x")
    out = env.api.push_test()
    assert out == {"queued": True, "devices": 1}
    sent = json.loads(dev.decrypt(rx.hits("/t")[0]["body"]))
    assert sent["url"] == "/vita/account" and "thử" in sent["title"] and rx.hits("/other") == []
    with pytest.raises(InvalidArgumentError, match="đợi"):
        env.api.push_test()
