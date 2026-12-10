"""Wave 2: kiểm HTTP "không tái khai thác" trên dev-live thật (tiến trình con, DB tạm).

Mỗi ca tái hiện đúng đường tấn công cũ và khẳng định bị chặn:
  1. CRM: OWN_ONLY chỉ thấy khách của mình; chi tiết khách người khác = 403.
  2. Webhook webchat guest: không origin/token = 403, quá hạn mức = 429 + Retry-After, > 64 KB = 413.
  3. miniapp_token: zalo_id trần = 4xx; token Zalo mô phỏng hợp lệ mới cấp token (aud miniapp_customer).
  4. check_conflicts: sự kiện riêng tư của người khác không lộ event_id/tiêu đề.
  5. post_note: chỉ có `read` thì 403.
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "dev_live_server.py"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend" / "apps" / "vita_erp"))
M = "/api/method/vita_erp.modules."
ORIGIN = "http://127.0.0.1:5210"


class Client:
    def __init__(self, base: str) -> None:
        self.base = base
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def raw(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any], Any]:
        req = urllib.request.Request(
            self.base + path,
            data=body,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with self.opener.open(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}"), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}"), e.headers

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode() if body is not None else None
        code, out, _ = self.raw(method, path, data)
        return code, out


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path]]:
    data = tmp_path_factory.mktemp("dev_live_sec")
    port = _free_port()
    env = {**os.environ, "VITA_DEV_LIVE_DIR": str(data), "PYTHONUTF8": "1"}
    proc = subprocess.Popen(
        [sys.executable, str(SCRIPT), "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 120
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/vita/health", timeout=2).read()
            break
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError("dev-live server không khởi động được") from None
            time.sleep(0.5)
    else:
        proc.kill()
        raise RuntimeError("dev-live server không khởi động được")
    try:
        yield f"http://127.0.0.1:{port}", data
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def _login(base: str, data: Path, who: str) -> Client:
    users = {
        u["user"]: u["password"]
        for u in json.loads((data / "dev_users.json").read_text(encoding="utf-8"))["users"]
    }
    c = Client(base)
    code, _ = c.call("POST", "/api/method/login", {"usr": who, "pwd": users[who]})
    assert code == 200
    return c


def _msg(**over: Any) -> bytes:
    body = {"token": "s" * 20, "message_id": "m1", "text": "xin chào", **over}
    return json.dumps(body).encode()


def _secrets(data: Path) -> dict[str, str]:
    return json.loads((data / "dev_secrets.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


# ------------------------------------------------------------------ 1. CRM Data Scope
def test_crm_own_only_sees_only_own_customers_and_gets_403_on_others(
    live: tuple[str, Path],
) -> None:
    base, data = live
    ceo = _login(base, data, "ceo@vita.local")
    sales = _login(base, data, "sales@vita.local")
    code, lead = sales.call(
        "POST", M + "crm.api.crm.create_lead", {"fields": {"lead_name": "Khách của Lan"}}
    )
    assert code == 200, lead
    code, conv = sales.call(
        "POST", M + "crm.api.crm.convert_lead", {"lead": lead["message"]["name"]}
    )
    assert code == 200, conv
    mine = conv["message"]["customer"]

    code, listing = sales.call("GET", M + "crm.api.workspace.list_customers")
    assert code == 200
    names = {r["name"] for r in listing["message"]}
    assert mine in names
    ceo_names = {
        r["name"] for r in ceo.call("GET", M + "crm.api.workspace.list_customers")[1]["message"]
    }
    assert ceo_names - names, "CEO (COMPANY_ALL) phải thấy nhiều khách hơn nhân viên OWN_ONLY"
    foreign = sorted(ceo_names - names)[0]
    for r in listing["message"]:
        assert "owner" not in r
    q = "?customer=" + urllib.parse.quote(foreign)
    assert sales.call("GET", M + "crm.api.crm.customer_360" + q)[0] == 403
    assert sales.call("GET", M + "crm.api.workspace.customer_tabs" + q)[0] == 403
    assert (
        sales.call("GET", M + "crm.api.crm.customer_360?customer=" + urllib.parse.quote(mine))[0]
        == 200
    )


# ------------------------------------------------------------------ 2. webchat guest
def test_webchat_guest_origin_token_ratelimit_and_size(live: tuple[str, Path]) -> None:
    base, data = live
    admin = _login(base, data, "Administrator")
    code, _ = admin.call(
        "POST",
        "/api/method/vita_erp.vita_core.frappe_api.set_module",
        {"module": "mod_omnichannel", "enabled": 1},
    )
    assert code == 200
    token = _secrets(data)["webchat_widget_token"]
    guest = Client(base)
    url = M + "omnichannel.api.webhook?channel=webchat"
    good = {"Origin": ORIGIN, "X-Vita-Widget-Token": token, "X-Forwarded-For": "203.0.113.7"}

    # thiếu origin/token hoặc sai: 403
    assert guest.raw("POST", url, _msg(), {})[0] == 403
    assert guest.raw("POST", url, _msg(), {**good, "X-Vita-Widget-Token": "sai"})[0] == 403
    assert guest.raw("POST", url, _msg(), {**good, "Origin": "https://evil.example.com"})[0] == 403

    # > 64 KB: 413 (kể cả khi chưa xác thực)
    big = _msg(text="x" * 70_000)
    assert guest.raw("POST", url, big, good)[0] == 413
    assert guest.raw("POST", url, big, {})[0] == 413

    # burst 10 qua, yêu cầu tiếp theo 429 + Retry-After
    sent = 0
    over: tuple[int, dict[str, Any], Any] | None = None
    for i in range(14):
        res = guest.raw("POST", url, _msg(message_id=f"b{i}"), good)
        if res[0] == 429:
            over = res
            break
        assert res[0] == 200, res
        sent += 1
    assert over is not None and sent == 10
    retry = over[2].get("Retry-After")
    assert retry is not None and int(retry) >= 1
    # IP khác vẫn qua (khoá theo IP + phiên)
    other = {**good, "X-Forwarded-For": "203.0.113.8"}
    assert guest.raw("POST", url, _msg(message_id="z1", token="t" * 20), other)[0] == 200


# ------------------------------------------------------------------ 3. miniapp_token
def test_miniapp_token_needs_verified_zalo_proof(live: tuple[str, Path]) -> None:
    from dev_live import zalo_sim
    from vita_erp.modules.portal_miniapp.domain import gateway as gw

    base, data = live
    admin = _login(base, data, "Administrator")
    code, _ = admin.call(
        "POST",
        "/api/method/vita_erp.vita_core.frappe_api.set_module",
        {"module": "mod_portal_miniapp", "enabled": 1},
    )
    assert code == 200
    sec = _secrets(data)
    guest = Client(base)
    url = M + "portal_miniapp.api.miniapp_token"

    # zalo_id trần (tham số cũ) và token giả: không cấp
    assert guest.call("POST", url, {"zalo_id": "8800112233"})[0] in (400, 401, 403, 417)
    code, out = guest.call("POST", url, {"zalo_access_token": "8800112233"})
    assert code in (401, 403) and "token" not in json.dumps(out.get("message", {}))
    forged = zalo_sim.mint_access_token("khoa-gia-mao", "8800112233")
    assert guest.call("POST", url, {"zalo_access_token": forged})[0] in (401, 403)
    expired = zalo_sim.mint_access_token(sec["zalo_sim_key"], "8800112233", ttl=-10)
    assert guest.call("POST", url, {"zalo_access_token": expired})[0] in (401, 403)

    # token Zalo mô phỏng hợp lệ: cấp token ngắn hạn, đúng audience
    good = zalo_sim.mint_access_token(sec["zalo_sim_key"], "8800112233", name="Khách")
    code, out = guest.call("POST", url, {"zalo_access_token": good})
    assert code == 200, out
    msg = out["message"]
    assert msg["audience"] == "miniapp_customer" and msg["expires_in"] <= 900
    claims = gw.verify_token(sec["portal_token_secret"], msg["token"], int(time.time()))
    assert claims.subject == "zalo:8800112233" and claims.audience == "miniapp_customer"

    # OAuth code + PKCE
    verifier = "v" * 43
    code_tok = zalo_sim.mint_oauth_code(sec["zalo_sim_key"], "8800112233", verifier)
    ok = guest.call("POST", url, {"oauth_code": code_tok, "code_verifier": verifier})
    assert ok[0] == 200
    bad = guest.call("POST", url, {"oauth_code": code_tok, "code_verifier": "w" * 43})
    assert bad[0] in (401, 403)


# ------------------------------------------------------------------ 4. check_conflicts
def test_check_conflicts_hides_private_event_metadata(live: tuple[str, Path]) -> None:
    base, data = live
    ceo = _login(base, data, "ceo@vita.local")
    sales = _login(base, data, "sales@vita.local")
    room = "Phòng họp kín W2"
    code, made = ceo.call(
        "POST",
        M + "collab.api.collab.create_event",
        {
            "title": "Bí mật sa thải",
            "starts_at": "2031-03-01T09:00:00",
            "ends_at": "2031-03-01T10:00:00",
            "visibility": "PRIVATE",
            "room": room,
        },
    )
    assert code == 200, made
    event_id = made["message"]["name"]
    qs = urllib.parse.urlencode(
        {"starts_at": "2031-03-01T09:30:00", "ends_at": "2031-03-01T10:30:00", "room": room}
    )
    code, out = sales.call("GET", M + "collab.api.collab.check_conflicts?" + qs)
    assert code == 200
    found = out["message"]
    assert found and all(c["event_id"] is None and c["status"] == "BUSY" for c in found)
    dumped = json.dumps(found, ensure_ascii=False)
    for secret in (event_id, "Bí mật", "ceo@vita.local"):
        assert secret not in dumped
    # người tổ chức vẫn thấy chi tiết của chính mình
    mine = ceo.call("GET", M + "collab.api.collab.check_conflicts?" + qs)[1]["message"]
    assert {c["event_id"] for c in mine} == {event_id}


# ------------------------------------------------------------------ 5. post_note
def test_post_note_requires_comment_action(live: tuple[str, Path]) -> None:
    base, data = live
    admin = _login(base, data, "Administrator")
    sales = _login(base, data, "sales@vita.local")
    code, lead = sales.call(
        "POST", M + "crm.api.crm.create_lead", {"fields": {"lead_name": "Khách ghi chú W2"}}
    )
    assert code == 200, lead
    code, conv = sales.call(
        "POST", M + "crm.api.crm.convert_lead", {"lead": lead["message"]["name"]}
    )
    assert code == 200, conv
    code, made = sales.call(
        "POST",
        M + "crm.api.crm.create_deal",
        {
            "title": "Deal ghi chú W2",
            "customer": conv["message"]["customer"],
            "pipeline": "Bệnh viện - Thiết bị",
        },
    )
    assert code == 200, made
    deal = made["message"]["name"]
    note = "/api/method/vita_erp.vita_core.shell_api.post_note"
    body = {"ref_doctype": "Vita Deal", "ref_name": deal, "content": "ghi chú hợp lệ"}
    assert (
        sales.call("POST", note, body)[0] == 200
    )  # Nhân viên có comment (OWN_ONLY) trên bản ghi của mình

    # rút `comment`, chỉ còn `read`: 403 và không ghi thêm
    code, matrix = admin.call(
        "GET",
        "/api/method/vita_erp.vita_core.matrix_read_api.position_matrix?position="
        + urllib.parse.quote("Nhân viên"),
    )
    assert code == 200, matrix
    grants = [
        g
        for g in matrix["message"]["grants"]
        if not (g["module"] == "mod_crm" and g["action"] == "comment")
    ]
    code, _ = admin.call(
        "POST",
        "/api/method/vita_erp.vita_core.frappe_api.upsert_position_role_matrix",
        {"position": "Nhân viên", "grants_json": json.dumps(grants)},
    )
    assert code == 200
    code, out = sales.call("POST", note, {**body, "content": "lén"})
    assert code == 403, out
    notes = sales.call(
        "GET",
        "/api/method/vita_erp.vita_core.shell_api.list_notes?ref_doctype=Vita%20Deal&ref_name="
        + deal,
    )[1]["message"]
    assert "lén" not in json.dumps(notes, ensure_ascii=False)
