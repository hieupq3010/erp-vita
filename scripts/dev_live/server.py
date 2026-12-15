"""Bộ định tuyến HTTP kiểu Frappe (stdlib http.server) trên shim `frappe`.

Chỉ làm: phiên (cookie sid), /api/method, /api/resource, rewrite /api/vita/*, ánh xạ lỗi và
mã HTTP như Frappe. Không có nghiệp vụ: mọi hàm whitelisted là mã thật của vita_erp.
"""

from __future__ import annotations

import hmac
import json
import logging
import secrets
import sys
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import exc as _exc
from . import meta as _meta
from . import shim
from .shim import LOCAL, WHITELISTED, frappe
from .util import _dict, as_json, cors_origin_allowed

log = logging.getLogger("vita.dev_live.http")

# nginx (deploy/canary/nginx-canary.conf.tpl) rewrite hai đường dẫn; bootstrap thêm cho tiện SPA.
VITA_ALIASES = {
    "/api/vita/health": "vita_erp.vita_core.frappe_api.health",
    "/api/vita/metrics": "vita_erp.vita_core.frappe_api.metrics",
    "/api/vita/bootstrap": "vita_erp.vita_core.frappe_api.bootstrap",
}
MAX_BODY = 8 * 1024 * 1024


class Sessions:
    """sid -> user, lưu file để giữ phiên qua lần khởi động lại."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data: dict[str, str] = {}
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def _save(self) -> None:
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def create(self, user: str) -> str:
        sid = secrets.token_hex(20)
        self.data[sid] = user
        self._save()
        return sid

    def user(self, sid: str | None) -> str:
        return self.data.get(sid or "", "Guest")

    def clear_user(self, user: str, keep: str | None) -> None:
        drop = [k for k, v in self.data.items() if v == user and k != keep]
        for k in drop:
            del self.data[k]
        if drop:
            self._save()

    def destroy(self, sid: str | None) -> None:
        if sid and self.data.pop(sid, None) is not None:
            self._save()


class _Request:
    def __init__(
        self,
        method: str,
        path: str,
        query: str,
        headers: dict[str, str],
        body: bytes,
        remote_addr: str = "127.0.0.1",
        declared_length: int | None = None,
    ) -> None:
        self.method, self.path, self.query_string, self.headers, self._body = (
            method,
            path,
            query.encode(),
            headers,
            body,
        )
        self.remote_addr = remote_addr
        self.content_length = (
            declared_length if declared_length is not None else len(body)
        )

    def get_data(self, as_text: bool = False) -> Any:
        return self._body.decode("utf-8", "replace") if as_text else self._body


class _Response:
    def __init__(self) -> None:
        self.headers: dict[str, str] = {}
        self.status_code = 200


class App:
    def __init__(self, users_file: Path, sessions_file: Path) -> None:
        self.users_file = users_file
        self.sessions = Sessions(sessions_file)
        shim.AUTH_BACKEND = self

    # ---- đăng nhập
    def _passwords(self) -> dict[str, str]:
        try:
            raw = json.loads(self.users_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {u["user"]: u["password"] for u in raw.get("users", [])}

    def check_password(self, user: str, pwd: str) -> bool:
        expected = self._passwords().get(user)
        return bool(expected) and hmac.compare_digest(expected.encode(), pwd.encode())

    def set_password(self, user: str, pwd: str) -> None:
        raw = json.loads(self.users_file.read_text(encoding="utf-8"))
        for u in raw.get("users", []):
            if u["user"] == user:
                u["password"] = pwd
        self.users_file.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def clear_sessions(self, user: str, keep: str | None) -> None:
        self.sessions.clear_user(user, keep)

    def login(self, args: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
        usr, pwd = str(args.get("usr") or ""), str(args.get("pwd") or "")
        expected = self._passwords().get(usr)
        enabled = frappe.db.get_value("User", usr, "enabled") if expected else None
        if (
            not expected
            or not enabled
            or not hmac.compare_digest(expected.encode(), pwd.encode())
        ):
            raise _exc.AuthenticationError("Incorrect password or user")
        sid = self.sessions.create(usr)
        full_name = frappe.db.get_value("User", usr, "full_name") or usr
        cookie = {"Set-Cookie": f"sid={sid}; Path=/; HttpOnly; SameSite=Lax"}
        return (
            200,
            {"message": "Logged In", "home_page": "/vita/", "full_name": full_name},
            cookie,
        )

    # ---- định tuyến
    def dispatch(
        self, req: _Request, args: dict[str, Any], sid: str | None
    ) -> tuple[int, Any, dict[str, str]]:
        path = req.path
        if path in VITA_ALIASES:
            return self.call_method(VITA_ALIASES[path], req, args)
        if path.startswith("/api/method/"):
            name = unquote(path[len("/api/method/") :])
            if name == "login":
                return self.login(args)
            if name == "logout":
                self.sessions.destroy(sid)
                return (
                    200,
                    {"message": "Logged out"},
                    {"Set-Cookie": "sid=; Path=/; Max-Age=0"},
                )
            return self.call_method(name, req, args)
        if path.startswith("/api/resource/"):
            return self.resource(req, args)
        if path.startswith("/api/dev/scheduler/"):
            return self.run_scheduler(path.rsplit("/", 1)[1])
        if path in ("/", "/api"):
            return (
                200,
                {
                    "app": "vita_erp dev-live",
                    "health": "/api/vita/health",
                    "login": "POST /api/method/login",
                },
                {},
            )
        raise _exc.DoesNotExistError(f"Not found: {path}")

    def call_method(
        self, name: str, req: _Request, args: dict[str, Any]
    ) -> tuple[int, Any, dict[str, str]]:
        if not (name.startswith("vita_erp.") or name.startswith("frappe.")):
            raise _exc.PermissionError("Not permitted")
        try:
            fn = frappe.get_attr(name)
        except (ImportError, AttributeError) as e:
            raise _exc.DoesNotExistError(f"Method {name} not found") from e
        if fn not in WHITELISTED:
            raise _exc.PermissionError("Not permitted")
        if LOCAL.session.user == "Guest" and not getattr(fn, "allow_guest", False):
            raise _exc.PermissionError("Not permitted")
        allowed = getattr(fn, "http_methods", None)
        if allowed and req.method not in allowed:
            raise _MethodNotAllowed("Method Not Allowed")
        args.pop("cmd", None)
        LOCAL.form_dict = _dict(args)
        if name.startswith("vita_erp."):
            LOCAL.flags.vita_method = True  # check() của vita_erp đã kiểm quyền; DocPerm chỉ siết ở /api/resource
        result = frappe.call(fn, **args)
        body: dict[str, Any] = {} if result is None else {"message": result}
        sm = shim.server_messages()
        if sm:
            body["_server_messages"] = sm
        return int(LOCAL.response.get("http_status_code") or 200), body, {}

    def resource(
        self, req: _Request, args: dict[str, Any]
    ) -> tuple[int, Any, dict[str, str]]:
        parts = [unquote(p) for p in req.path[len("/api/resource/") :].split("/", 1)]
        doctype = parts[0]
        name = parts[1] if len(parts) > 1 and parts[1] else None
        if doctype not in _meta.vita_doctypes() and doctype not in _meta.STANDARD:
            raise _exc.DoesNotExistError(f"DocType {doctype} not found")
        if req.method == "GET" and name is None:
            kw: dict[str, Any] = {}
            for key in ("fields", "filters", "or_filters"):
                if key in args:
                    kw[key] = (
                        json.loads(args[key])
                        if isinstance(args[key], str)
                        else args[key]
                    )
            for key in ("order_by", "group_by"):
                if args.get(key):
                    kw[key] = args[key]
            kw["limit_page_length"] = int(
                args.get("limit_page_length", args.get("limit", 20)) or 0
            )
            kw["limit_start"] = int(args.get("limit_start", 0) or 0)
            kw.setdefault("fields", ["name"])
            return 200, {"data": frappe.get_list(doctype, **kw)}, {}
        if req.method == "GET":
            doc = frappe.get_doc(doctype, name)
            doc.check_permission("read")
            return 200, {"data": doc.as_dict()}, {}
        if req.method == "POST" and name is None:
            doc = frappe.get_doc({**args, "doctype": doctype})
            doc.insert()
            return 200, {"data": doc.as_dict()}, {}
        if req.method == "PUT" and name:
            doc = frappe.get_doc(doctype, name)
            doc.check_permission("write")
            doc.update({k: v for k, v in args.items() if k not in ("doctype", "name")})
            doc.save()
            return 200, {"data": doc.as_dict()}, {}
        if req.method == "DELETE" and name:
            frappe.delete_doc(doctype, name, ignore_missing=False)
            return 202, {"message": "ok"}, {}
        raise _MethodNotAllowed("Method Not Allowed")

    def run_scheduler(self, event: str) -> tuple[int, Any, dict[str, str]]:
        """Tiện ích dev: chạy các tác vụ scheduler_events[event] của vita_erp (chỉ Administrator)."""
        if LOCAL.session.user != "Administrator":
            raise _exc.PermissionError("Not permitted")
        # `cron` là dict {mẫu: [tác vụ]}; `cron:<từ khoá>` chỉ chạy tác vụ có đường dẫn chứa từ khoá (vd cron:send_daily_digest).
        event, _, needle = event.partition(":")
        events = frappe.get_hooks("scheduler_events") or {}
        jobs = events.get(event, [])
        if isinstance(jobs, dict):
            jobs = [j for group in jobs.values() for j in group]
        ran = []
        for path in jobs:
            if needle and needle not in path:
                continue
            frappe.get_attr(path)()
            ran.append(path)
        return 200, {"message": ran}, {}


class _MethodNotAllowed(_exc.FrappeException):
    http_status_code = 405


_MethodNotAllowed.__module__ = "frappe.exceptions"


def _parse_args(
    handler: BaseHTTPRequestHandler, query: str, body: bytes
) -> dict[str, Any]:
    args: dict[str, Any] = {
        k: v[-1] for k, v in parse_qs(query, keep_blank_values=True).items()
    }
    ctype = (handler.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if body:
        if ctype == "application/json":
            parsed = json.loads(body.decode("utf-8"))
            if isinstance(parsed, dict):
                args.update(parsed)
        elif ctype == "application/x-www-form-urlencoded":
            args.update(
                {
                    k: v[-1]
                    for k, v in parse_qs(
                        body.decode("utf-8"), keep_blank_values=True
                    ).items()
                }
            )
    return args


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "VitaDevLive/1.0"

        def log_message(self, fmt: str, *a: Any) -> None:
            log.info("%s %s", self.address_string(), fmt % a)

        def _cors(self) -> dict[str, str]:
            origin = self.headers.get("Origin") or ""
            if cors_origin_allowed(origin):
                return {
                    "Access-Control-Allow-Origin": origin,
                    "Access-Control-Allow-Credentials": "true",
                    "Access-Control-Allow-Headers": "Content-Type, X-Request-ID, X-Frappe-CSRF-Token, X-Vita-Metrics-Token",
                    "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
                    "Access-Control-Expose-Headers": "X-Request-ID",
                    "Vary": "Origin",
                }
            return {}

        def do_OPTIONS(self) -> None:
            self._send(204, b"", {**self._cors()})

        def do_GET(self) -> None:
            self._handle()

        def do_POST(self) -> None:
            self._handle()

        def do_PUT(self) -> None:
            self._handle()

        def do_DELETE(self) -> None:
            self._handle()

        def _send(self, status: int, body: bytes, headers: dict[str, str]) -> None:
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _handle(self) -> None:
            split = urlsplit(self.path)
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            body = self.rfile.read(min(length, MAX_BODY)) if length else b""
            headers_in = {k: v for k, v in self.headers.items()}
            cookies = SimpleCookie(self.headers.get("Cookie") or "")
            sid = cookies["sid"].value if "sid" in cookies else None
            with frappe.db.lock:
                status, payload, extra = self._process(split, body, headers_in, sid)
            out = {
                "Content-Type": "application/json; charset=utf-8",
                **self._cors(),
                **extra,
            }
            self._send(status, payload.encode("utf-8"), out)

        def _process(
            self, split: Any, body: bytes, headers_in: dict[str, str], sid: str | None
        ) -> tuple[int, str, dict[str, str]]:
            LOCAL.reset()
            forwarded = (
                (headers_in.get("X-Forwarded-For") or "").split(",")[0].strip()
            )  # dev: như nginx đặt trước Frappe
            peer = forwarded or str(self.client_address[0])
            try:
                declared = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                declared = 0
            req = _Request(
                self.command, split.path, split.query, headers_in, body, peer, declared
            )
            LOCAL.request = req
            LOCAL.request_ip = peer
            LOCAL.request_headers = headers_in
            LOCAL.session.user = app.sessions.user(sid)
            LOCAL.session.sid = sid
            resp = _Response()
            extra: dict[str, str] = {}
            status, data = 500, {}
            try:
                for path in frappe.get_hooks("before_request") or []:
                    frappe.call(path)
                args = _parse_args(self, split.query, body)
                status, data, extra = app.dispatch(req, args, sid)
                if self.command == "GET":
                    frappe.db.rollback()
                else:
                    frappe.db.commit()
            except BaseException as e:  # noqa: BLE001  (mọi lỗi -> JSON kiểu Frappe)
                frappe.db.rollback()
                status, data = self._error(e)
            resp.status_code = status
            try:
                for path in frappe.get_hooks("after_request") or []:
                    frappe.call(path, response=resp, request=req)
            except Exception:
                log.exception("after_request hook failed")
            extra = {**extra, **resp.headers}
            if "X-Request-ID" not in extra:
                extra["X-Request-ID"] = secrets.token_hex(16)
            return status, as_json(data), extra

        def _error(self, e: BaseException) -> tuple[int, dict[str, Any]]:
            cls = type(e)
            message = " ".join(str(e).split()) if e.args else ""
            body: dict[str, Any] = {}
            if isinstance(e, _exc.FrappeException):
                status = int(getattr(e, "http_status_code", 500))
            elif hasattr(e, "http_status") and hasattr(
                e, "code"
            ):  # VitaError không qua map_errors
                status = int(e.http_status)  # type: ignore[attr-defined]
                message = f"{e.code}: {message}" if e.code not in message else message  # type: ignore[attr-defined]
            elif isinstance(e, json.JSONDecodeError):
                status = 400
            else:
                status = 500
            sm = shim.server_messages()
            if sm:
                body["_server_messages"] = sm
            body["exception"] = f"{cls.__module__}.{cls.__name__}: {message}"
            body["exc_type"] = cls.__name__
            if status >= 500:
                log.error(
                    "500 %s %s\n%s", self.command, self.path, traceback.format_exc()
                )
                body["exc"] = json.dumps([traceback.format_exc()])
            elif status == 417 or status == 409:
                log.info(
                    "%s %s -> %s %s", self.command, self.path, status, message[:200]
                )
            return status, body

    return Handler


def serve(host: str, port: int, users_file: Path, sessions_file: Path) -> None:
    app = App(users_file, sessions_file)
    server = ThreadingHTTPServer((host, port), make_handler(app))
    server.daemon_threads = True
    print(
        f"vita dev-live: http://{host}:{port}  (Ctrl+C để dừng)",
        file=sys.stderr,
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def make_server(
    host: str, port: int, users_file: Path, sessions_file: Path
) -> ThreadingHTTPServer:
    app = App(users_file, sessions_file)
    server = ThreadingHTTPServer((host, port), make_handler(app))
    server.daemon_threads = True
    return server
