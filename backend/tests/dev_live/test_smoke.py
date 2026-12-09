# ruff: noqa: S310, S603
"""Smoke test dev-live: chạy server thật (tiến trình con, DB tạm), đăng nhập, bootstrap, bật/tắt module, lưu bền."""

from __future__ import annotations

import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "dev_live_server.py"


class Client:
    def __init__(self, base: str) -> None:
        self.base = base
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        try:
            with self.opener.open(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start(data_dir: Path, port: int) -> subprocess.Popen[bytes]:
    env = {**os.environ, "VITA_DEV_LIVE_DIR": str(data_dir), "PYTHONUTF8": "1"}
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
            return proc
        except OSError:
            if proc.poll() is not None:
                break
            time.sleep(0.5)
    proc.kill()
    raise RuntimeError("dev-live server không khởi động được")


@pytest.fixture(scope="module")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path, int]]:
    data = tmp_path_factory.mktemp("dev_live")
    port = _free_port()
    proc = _start(data, port)
    try:
        yield f"http://127.0.0.1:{port}", data, port
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def _login(base: str, data: Path, who: str = "Administrator") -> Client:
    users = {
        u["user"]: u["password"]
        for u in json.loads((data / "dev_users.json").read_text(encoding="utf-8"))["users"]
    }
    c = Client(base)
    code, _ = c.call("POST", "/api/method/login", {"usr": who, "pwd": users[who]})
    assert code == 200
    return c


def test_health_and_login(live: tuple[str, Path, int]) -> None:
    base, data, _ = live
    code, body = Client(base).call("GET", "/api/vita/health")
    assert code == 200 and body
    c = _login(base, data)
    code, body = c.call("GET", "/api/method/frappe.auth.get_logged_user")
    assert code == 200 and body["message"] == "Administrator"


def test_bad_password_rejected(live: tuple[str, Path, int]) -> None:
    code, _ = Client(live[0]).call(
        "POST", "/api/method/login", {"usr": "Administrator", "pwd": "sai-mat-khau"}
    )
    assert code in (401, 403)


def test_bootstrap_lists_modules(live: tuple[str, Path, int]) -> None:
    base, data, _ = live
    code, body = _login(base, data).call("GET", "/api/vita/bootstrap")
    assert code == 200
    assert "mod_hrm" in json.dumps(body["message"])


def test_module_toggle_gives_403(live: tuple[str, Path, int]) -> None:
    base, data, _ = live
    admin = _login(base, data)
    ceo = _login(base, data, "ceo@vita.local")
    assert (
        ceo.call("GET", "/api/method/vita_erp.modules.projects.api.projects.list_projects")[0]
        == 200
    )
    code, _ = admin.call(
        "POST",
        "/api/method/vita_erp.vita_core.frappe_api.set_module",
        {"module": "mod_projects", "enabled": 0},
    )
    assert code == 200
    code, body = ceo.call("GET", "/api/method/vita_erp.modules.projects.api.projects.list_projects")
    assert code == 403 and "ERR_MODULE_DISABLED" in json.dumps(body)
    code, _ = admin.call(
        "POST",
        "/api/method/vita_erp.vita_core.frappe_api.set_module",
        {"module": "mod_projects", "enabled": 1},
    )
    assert code == 200
    assert (
        ceo.call("GET", "/api/method/vita_erp.modules.projects.api.projects.list_projects")[0]
        == 200
    )


def test_create_persists_across_restart(live: tuple[str, Path, int]) -> None:
    base, data, port = live
    ceo = _login(base, data, "ceo@vita.local")
    code, body = ceo.call(
        "POST",
        "/api/method/vita_erp.modules.projects.api.projects.create_project",
        {"title": "Dự án kiểm thử bền vững"},
    )
    assert code == 200
    name = body["message"]["name"]
    # khởi động lại tiến trình: dữ liệu phải còn (SQLite bền)
    time.sleep(0.2)
    proc = _start(data, _free_port())
    try:
        assert proc.poll() is None
    finally:
        proc.terminate()
        proc.wait(timeout=15)
    code, body = ceo.call("GET", "/api/method/vita_erp.modules.projects.api.projects.list_projects")
    assert code == 200
    assert name in json.dumps(body["message"])
    _ = port
