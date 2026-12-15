"""Shim `frappe` tối thiểu, đặt vào sys.modules TRƯỚC khi import vita_erp.

Chỉ cung cấp nền (ORM, quyền DocPerm, hook, bộ nhớ đệm); không có nghiệp vụ Vita ở đây: mọi
quyết định (module_guard, rbac, approvals, hrm...) là mã thật của vita_erp.
"""

from __future__ import annotations

import functools
import hashlib
import importlib
import inspect
import json
import logging
import pickle
import secrets
import sys
import threading
import time
import traceback
import types
from collections.abc import Callable
from typing import Any

from . import exc as _exc
from . import meta as _meta
from . import util as _util
from .store import Database, coerce, set_session_user_getter
from .util import _dict, cint, cstr, now, sql_datetime

log = logging.getLogger("vita.dev_live")

CONF = _dict(
    {
        "vita_dev_live": 1,
        "db_type": "sqlite",
    }
)
ERROR_LOG: list[dict[str, Any]] = []
OUTBOX: list[dict[str, Any]] = []
WHITELISTED: set[Callable[..., Any]] = set()


class _Local(threading.local):
    """frappe.local: trạng thái theo luồng (mỗi yêu cầu HTTP một luồng, nhưng tuần tự hoá bằng khoá)."""

    def __init__(self) -> None:
        super().__init__()
        self.reset()

    def reset(self) -> None:
        self.response = _dict()
        self.flags = _dict()
        self.message_log: list[dict[str, Any]] = []
        self.form_dict = _dict()
        self.session = _dict(user="Guest", sid=None, data=_dict())
        self.request: Any = None
        self.request_headers: dict[str, str] = {}
        self.site = "vita-dev.local"
        self.conf = CONF
        self.role_cache: dict[str, list[str]] = {}
        for key in (
            "vita_request_id",
            "vita_request_started",
            "vita_retry_after",
            "request_ip",
        ):
            self.__dict__.pop(key, None)


LOCAL = _Local()
DB: Database | None = None


class _FrappeModule(types.ModuleType):
    @property
    def local(self) -> _Local:
        return LOCAL

    @property
    def session(self) -> _dict:
        return LOCAL.session

    @property
    def conf(self) -> _dict:
        return CONF

    @property
    def flags(self) -> _dict:
        return LOCAL.flags

    @property
    def response(self) -> _dict:
        return LOCAL.response

    @property
    def request(self) -> Any:
        return LOCAL.request

    @property
    def form_dict(self) -> _dict:
        return LOCAL.form_dict

    @property
    def db(self) -> Database:
        assert DB is not None, "frappe shim chưa gắn DB"
        return DB

    @property
    def message_log(self) -> list[dict[str, Any]]:
        return LOCAL.message_log


frappe = _FrappeModule("frappe")
frappe.__path__ = []  # type: ignore[attr-defined]  # coi là package để import frappe.x.y


# ---------------------------------------------------------------- đăng ký phương thức whitelisted
def whitelist(
    allow_guest: bool = False, xss_safe: bool = False, methods: list[str] | None = None
) -> Callable[..., Any]:
    if callable(allow_guest):  # @frappe.whitelist không ngoặc
        fn = allow_guest
        WHITELISTED.add(fn)
        fn.allow_guest = False  # type: ignore[attr-defined]
        fn.http_methods = None  # type: ignore[attr-defined]
        return fn

    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        WHITELISTED.add(fn)
        fn.allow_guest = bool(allow_guest)  # type: ignore[attr-defined]
        fn.http_methods = [m.upper() for m in methods] if methods else None  # type: ignore[attr-defined]
        return fn

    return deco


def get_attr(method_string: str) -> Any:
    if "." not in method_string:
        raise _exc.DoesNotExistError(f"Unknown attribute {method_string}")
    module_name, _, attr = method_string.rpartition(".")
    return getattr(importlib.import_module(module_name), attr)


def _filter_kwargs(fn: Callable[..., Any], kwargs: dict[str, Any]) -> dict[str, Any]:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return kwargs
    params = sig.parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return kwargs
    return {k: v for k, v in kwargs.items() if k in params}


def call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    if isinstance(fn, str):
        fn = get_attr(fn)
    return fn(*args, **_filter_kwargs(fn, kwargs))


def get_hooks(
    hook: str | None = None, default: Any = None, app_name: str | None = None
) -> Any:
    import vita_erp.hooks as app_hooks

    if hook is None:
        return _dict(
            {k: v for k, v in vars(app_hooks).items() if not k.startswith("_")}
        )
    val = getattr(app_hooks, hook, None)
    if val is None:
        return default if default is not None else []
    if isinstance(val, str):
        return [val]
    return val


# ---------------------------------------------------------------- thông điệp / lỗi
def msgprint(
    msg: Any,
    title: str | None = None,
    raise_exception: Any = 0,
    indicator: str | None = None,
    **_kw: Any,
) -> None:
    LOCAL.message_log.append(
        {
            "message": cstr(msg),
            "title": title or "Message",
            "indicator": indicator or ("red" if raise_exception else "blue"),
            "raise_exception": 1 if raise_exception else 0,
        }
    )
    if raise_exception:
        exc_class = (
            raise_exception
            if isinstance(raise_exception, type)
            else _exc.ValidationError
        )
        raise exc_class(cstr(msg))


def throw(msg: Any, exc: Any = None, title: str | None = None, **_kw: Any) -> None:
    msgprint(msg, title=title or "Error", raise_exception=exc or _exc.ValidationError)


def errprint(msg: Any) -> None:
    log.error("%s", msg)


def get_traceback(with_context: bool = False) -> str:
    return traceback.format_exc()


def log_error(
    title: str | None = None,
    message: str | None = None,
    reference_doctype: str | None = None,
    reference_name: str | None = None,
    **_kw: Any,
) -> None:
    entry = {
        "title": title,
        "message": message or get_traceback(),
        "ref": [reference_doctype, reference_name],
    }
    ERROR_LOG.append(entry)
    del ERROR_LOG[:-200]
    log.warning("log_error: %s", title)


def logger(*_a: Any, **_kw: Any) -> logging.Logger:
    return logging.getLogger("frappe")


def enqueue(
    method: Any,
    queue: str = "default",
    timeout: Any = None,
    event: Any = None,
    is_async: bool = True,
    job_name: Any = None,
    now: bool = False,
    enqueue_after_commit: bool = False,
    **kwargs: Any,
) -> None:
    """Chạy ngay trong tiến trình (không có worker); lỗi công việc nền chỉ ghi log."""
    for k in (
        "at_front",
        "on_success",
        "on_failure",
        "job_id",
        "deduplicate",
        "retry",
        "at_time",
    ):
        kwargs.pop(k, None)

    def run() -> None:
        try:
            call(method, **kwargs)
            if enqueue_after_commit:  # worker thật commit riêng: giữ thay đổi của job (vd. xoá máy push hết hạn)
                db().commit()
        except Exception:  # công việc nền lỗi không làm hỏng yêu cầu gọi
            log_error(title=f"enqueue {method} failed")

    if enqueue_after_commit:
        db().after_commit.add(run)
    else:
        run()


def sendmail(
    recipients: Any = None,
    subject: str | None = None,
    message: str | None = None,
    **kw: Any,
) -> None:
    OUTBOX.append(
        {
            "recipients": recipients,
            "subject": subject,
            "message": message,
            "at": now(),
            **kw,
        }
    )
    del OUTBOX[:-200]
    log.info("sendmail -> %s: %s", recipients, subject)


def get_request_header(key: str, default: str | None = None) -> str | None:
    wanted = key.lower()
    for k, v in LOCAL.request_headers.items():
        if k.lower() == wanted:
            return v
    return default


def generate_hash(txt: str | None = None, length: int | None = None) -> str:
    h = hashlib.sha224((cstr(txt) + secrets.token_hex(16)).encode()).hexdigest()
    return h[:length] if length else h


def db() -> Database:
    assert DB is not None
    return DB


def clear_cache(*_a: Any, **_kw: Any) -> None:
    return None


def set_user(user: str) -> None:
    LOCAL.session.user = user
    LOCAL.role_cache = {}


# ---------------------------------------------------------------- bộ nhớ đệm (thay Redis)
class _Cache:
    """Thay Redis: giá trị pickle + hạn (TTL) tuỳ chọn; khoá hết hạn bị bỏ khi đọc/ghi."""

    def __init__(self) -> None:
        self._data: dict[str, bytes] = {}
        self._expiry: dict[str, float] = {}
        self._lock = threading.Lock()

    def _alive(self, key: str) -> bool:
        exp = self._expiry.get(key)
        if exp is not None and exp <= time.monotonic():
            self._data.pop(key, None)
            self._expiry.pop(key, None)
            return False
        return key in self._data

    def get_value(
        self,
        key: str,
        generator: Callable[[], Any] | None = None,
        user: Any = None,
        expires: Any = False,
        **_kw: Any,
    ) -> Any:
        with self._lock:
            raw = self._data.get(key) if self._alive(key) else None
        if raw is not None:
            return pickle.loads(raw)
        if generator is not None:
            value = generator()
            self.set_value(key, value)
            return value
        return None

    def set_value(
        self,
        key: str,
        val: Any,
        user: Any = None,
        expires_in_sec: Any = None,
        **_kw: Any,
    ) -> None:
        with self._lock:
            self._data[key] = pickle.dumps(val)
            if expires_in_sec:
                self._expiry[key] = time.monotonic() + float(expires_in_sec)
            else:
                self._expiry.pop(key, None)
            if len(self._data) > 50_000:  # chặn phình bộ nhớ: dọn khoá hết hạn
                for k in [k for k in list(self._data) if not self._alive(k)]:
                    self._data.pop(k, None)

    def delete_value(self, keys: Any, **_kw: Any) -> None:
        with self._lock:
            for k in [keys] if isinstance(keys, str) else list(keys):
                self._data.pop(k, None)
                self._expiry.pop(k, None)

    def delete_keys(self, pattern: str) -> None:
        prefix = pattern.rstrip("*")
        with self._lock:
            for k in [k for k in self._data if k.startswith(prefix)]:
                del self._data[k]
                self._expiry.pop(k, None)

    def hget(
        self,
        name: str,
        key: str,
        generator: Callable[[], Any] | None = None,
        **_kw: Any,
    ) -> Any:
        mapping = self.get_value(name) or {}
        if key in mapping:
            return mapping[key]
        if generator is not None:
            val = generator()
            self.hset(name, key, val)
            return val
        return None

    def hset(self, name: str, key: str, value: Any, **_kw: Any) -> None:
        mapping = self.get_value(name) or {}
        mapping[key] = value
        self.set_value(name, mapping)

    def hdel(self, name: str, key: str) -> None:
        mapping = self.get_value(name) or {}
        mapping.pop(key, None)
        self.set_value(name, mapping)

    def ping(self) -> bool:
        return True


_CACHE = _Cache()


def cache() -> _Cache:
    return _CACHE


# ---------------------------------------------------------------- meta + quyền
def get_meta(doctype: str, cached: bool = True) -> _meta.Meta:
    return _meta.get_meta(doctype, cached)


def get_roles(user: str | None = None) -> list[str]:
    user = user or LOCAL.session.user
    cached = LOCAL.role_cache.get(user)
    if cached is not None:
        return cached
    if user == "Administrator":
        names = {r for r in db().get_all("Role", pluck="name")}
        roles = sorted(
            names | {"Administrator", "System Manager", "Employee", "All", "Guest"}
        )
    elif user == "Guest":
        roles = ["Guest", "All"]
    else:
        held = db().get_all(
            "Has Role", filters={"parent": user, "parenttype": "User"}, pluck="role"
        )
        roles = sorted({"All", "Guest", *held})
    LOCAL.role_cache[user] = roles
    return roles


_STUB_PERMS = [
    {
        "role": "System Manager",
        "read": 1,
        "write": 1,
        "create": 1,
        "delete": 1,
        "submit": 1,
        "cancel": 1,
        "print": 1,
        "export": 1,
        "report": 1,
        "share": 1,
        "email": 1,
        "select": 1,
    },
    {"role": "All", "read": 1, "select": 1, "print": 1, "report": 1},
]


def _perm_rows(meta: _meta.Meta) -> list[dict[str, Any]]:
    return meta.permissions if meta.permissions or not meta.standard else _STUB_PERMS


def has_permission(
    doctype: str,
    ptype: str = "read",
    doc: Any = None,
    user: str | None = None,
    throw: bool = False,
    parent_doctype: str | None = None,
    **_kw: Any,
) -> bool:
    user = user or LOCAL.session.user
    ok = _has_permission(doctype, ptype, doc, user)
    if not ok and throw:
        LOCAL.response["http_status_code"] = 403
        raise _exc.PermissionError(
            f"No permission for {doctype}"
            if doc is None
            else f"No permission for {doctype} {getattr(doc, 'name', '')}".strip()
        )
    return ok


def _has_permission(doctype: str, ptype: str, doc: Any, user: str) -> bool:
    if user == "Administrator":
        return True
    meta = get_meta(doctype)
    if meta.istable:
        return True  # quyền con theo cha, kiểm ở chứng từ cha
    roles = set(get_roles(user))
    want = "read" if ptype == "select" else ptype
    if not any(p.get(want) and p.get("role") in roles for p in _perm_rows(meta)):
        return False
    if doc is not None:
        hooks = get_hooks("has_permission")
        paths = hooks.get(doctype, []) if isinstance(hooks, dict) else []
        for path in [paths] if isinstance(paths, str) else list(paths):
            if call(path, doc=doc, ptype=ptype, user=user) is False:
                return False
    return True


def _query_conditions(doctype: str, user: str) -> str:
    hooks = get_hooks("permission_query_conditions")
    paths = hooks.get(doctype, []) if isinstance(hooks, dict) else []
    conds = [
        c
        for p in ([paths] if isinstance(paths, str) else list(paths))
        if (c := call(p, user=user, doctype=doctype))
    ]
    return " and ".join(f"({c})" for c in conds)


# ---------------------------------------------------------------- truy vấn
_LIST_KEYS = (
    "filters",
    "fields",
    "or_filters",
    "order_by",
    "group_by",
    "limit_start",
    "limit_page_length",
    "pluck",
    "distinct",
    "as_list",
    "extra_conditions",
    "for_update",
)


def _query_args(kwargs: dict[str, Any]) -> dict[str, Any]:
    kw = dict(kwargs)
    if "start" in kw:
        kw.setdefault("limit_start", kw.pop("start"))
    if "page_length" in kw:
        kw.setdefault("limit_page_length", kw.pop("page_length"))
    if "limit" in kw:
        kw.setdefault("limit_page_length", kw.pop("limit"))
    return {k: kw[k] for k in _LIST_KEYS if k in kw}


def get_all(doctype: str, *args: Any, **kwargs: Any) -> list[Any]:
    if args:
        kwargs.setdefault("filters", args[0])
    if len(args) > 1:
        kwargs.setdefault("fields", args[1])
    kwargs.pop("ignore_permissions", None)
    return db().get_all(doctype, **_query_args(kwargs))


def get_list(doctype: str, *args: Any, **kwargs: Any) -> list[Any]:
    if args:
        kwargs.setdefault("filters", args[0])
    if len(args) > 1:
        kwargs.setdefault("fields", args[1])
    if not kwargs.pop("ignore_permissions", False):
        user = kwargs.pop("user", None) or LOCAL.session.user
        if not has_permission(doctype, "read", user=user, throw=True):
            raise _exc.PermissionError(doctype)
        if user != "Administrator":
            cond = _query_conditions(doctype, user)
            if cond:
                kwargs["extra_conditions"] = " and ".join(
                    filter(None, [kwargs.get("extra_conditions"), cond])
                )
    kwargs.pop("user", None)
    return db().get_all(doctype, **_query_args(kwargs))


# ---------------------------------------------------------------- đặt tên
def _series_next(pattern: str) -> str:
    """`HR-EMP-.#####` / `SAL-ORD-.YYYY.-.#####` -> HR-EMP-00001."""
    import datetime as dt

    year = dt.date.today()
    parts = pattern.split(".")
    prefix = ""
    digits = 0
    for part in parts:
        if part and set(part) == {"#"}:
            digits = len(part)
        elif part == "YYYY":
            prefix += f"{year.year}"
        elif part == "YY":
            prefix += f"{year.year % 100:02d}"
        elif part == "MM":
            prefix += f"{year.month:02d}"
        else:
            prefix += part
    d = db()
    d.begin()
    d.conn.execute(
        "create table if not exists `tabSeries` (name text primary key, current integer)"
    )
    row = d.conn.execute(
        "select current from `tabSeries` where name = ?", [prefix]
    ).fetchone()
    nxt = (row[0] if row else 0) + 1
    d.conn.execute(
        "insert into `tabSeries` (name, current) values (?, ?) on conflict(name) do update set current = excluded.current",
        [prefix, nxt],
    )
    return f"{prefix}{nxt:0{digits or 1}d}"


def set_new_name(doc: Document) -> None:
    meta = get_meta(doc.doctype)
    rule = meta.autoname or ""
    low = rule.lower()
    if low.startswith("field:"):
        field = rule.split(":", 1)[1]
        value = cstr(doc.get(field)).strip()
        if not value:
            raise _exc.MandatoryError(
                f"{doc.doctype}: {field} is required to set the name"
            )
        doc.name = value
    elif low.startswith("series:"):
        if not doc.name:
            doc.name = _series_next(rule.split(":", 1)[1])
    elif low.startswith("naming_series:"):
        doc.name = _series_next(f"{doc.get('naming_series') or 'SER-'}.#####")
    elif low.startswith("format:"):
        doc.name = _series_next(rule.split(":", 1)[1].replace("{", "").replace("}", ""))
    elif not doc.name:
        doc.name = generate_hash(length=10)


# ---------------------------------------------------------------- Document
_NUMERIC = ("Check", "Int", "Float", "Currency", "Percent")


def _hook_paths(doctype: str, event: str) -> list[str]:
    events = get_hooks("doc_events")
    out: list[str] = []
    if isinstance(events, dict):
        for key in (doctype, "*"):
            val = events.get(key, {}).get(event)
            if val:
                out.extend([val] if isinstance(val, str) else list(val))
    return out


_INTERNAL = frozenset({"flags", "_new", "_load_name", "_doc_before_save"})


def _before_copy(doctype: str, name: Any) -> Any:
    try:
        return get_doc(doctype, name)
    except Exception:  # noqa: BLE001
        return None


class Document:
    """Chứng từ Frappe tối thiểu: thuộc tính = trường (lưu ở __dict__ như Frappe), bảng con = list Document."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.flags = _dict()
        self._new = True
        self._load_name: str | None = None
        data: dict[str, Any] = {}
        if args and isinstance(args[0], dict):
            data = dict(args[0])
        elif args and isinstance(args[0], str):
            data = {"doctype": args[0]}
            if len(args) > 1 and args[1] is not None:
                data["name"] = args[1]
                self._load_name = args[1]
        data.update(kwargs)
        doctype = data.get("doctype")
        if doctype is None:
            raise _exc.ValidationError("Document needs a doctype")
        self.__dict__["doctype"] = doctype
        meta = get_meta(doctype)
        for f in meta.get_table_fields():
            self.__dict__[f.fieldname] = []
        if self._load_name is not None or (meta.issingle and len(data) == 1):
            self._load_from_db(meta)
        else:
            for k, v in data.items():
                if k != "doctype":
                    self.set(k, v)

    # -- truy cập kiểu dict/thuộc tính
    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        return None

    def __getitem__(self, key: str) -> Any:
        return self.__dict__.get(key)

    def __setitem__(self, key: str, value: Any) -> None:
        self.__dict__[key] = value

    def __contains__(self, key: object) -> bool:
        return key in self.__dict__ and key not in _INTERNAL

    def _fields(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k not in _INTERNAL}

    def __repr__(self) -> str:
        return f"<Document {self.doctype} {self.name}>"

    # -- khởi tạo / nạp
    def _load_from_db(self, meta: _meta.Meta) -> None:
        if meta.issingle:
            values = db().read_single(self.doctype)
            self.__dict__.update(values)
            self.__dict__["name"] = self.doctype
            self._new = False
            return
        row = db().get_row(self.doctype, self._load_name)
        if row is None:
            LOCAL.response["http_status_code"] = 404
            raise _exc.DoesNotExistError(f"{self.doctype} {self._load_name} not found")
        for k, v in row.items():
            if k not in ("parent", "parenttype", "parentfield") or meta.istable:
                self.__dict__[k] = v
        for f in meta.get_table_fields():
            child_rows = db().get_all(
                f.options,
                filters={
                    "parent": self.name,
                    "parenttype": self.doctype,
                    "parentfield": f.fieldname,
                },
                fields=["*"],
                order_by="idx asc, rowid asc",
            )
            kids = [Document({"doctype": f.options, **r}) for r in child_rows]
            for child in kids:
                child._new = False
            self.__dict__[f.fieldname] = kids
        self._new = False

    @property
    def meta(self) -> _meta.Meta:
        return get_meta(self.doctype)

    def is_new(self) -> bool:
        return bool(self._new)

    # -- đọc/ghi giá trị
    def set(self, key: str, value: Any) -> None:
        field = self.meta.get_field(key)
        if field is not None and field.fieldtype in ("Table", "Table MultiSelect"):
            self.__dict__[key] = []
            for row in value or []:
                self.append(key, row)
        else:
            self.__dict__[key] = value

    def update(self, other: Any = None, **kw: Any) -> None:
        src = other._fields() if isinstance(other, Document) else dict(other or {})
        for k, v in {**src, **kw}.items():
            if k != "doctype":
                self.set(k, v)

    def append(self, key: str, value: Any = None) -> Document:
        field = self.meta.get_field(key)
        child_dt = (
            field.options
            if field is not None and field.fieldtype in ("Table", "Table MultiSelect")
            else None
        )
        data = value._fields() if isinstance(value, Document) else dict(value or {})
        data["doctype"] = child_dt or data.get("doctype") or key
        child = Document(data)
        rows = self.__dict__.setdefault(key, [])
        child.__dict__.update(
            idx=len(rows) + 1,
            parent=self.name,
            parenttype=self.doctype,
            parentfield=key,
        )
        rows.append(child)
        return child

    def get(self, key: str, default: Any = None) -> Any:
        value = self.__dict__.get(key)
        return default if value is None else value

    def as_dict(
        self,
        no_nulls: bool = False,
        convert_dates_to_str: bool = False,
        no_default_fields: bool = False,
        **_kw: Any,
    ) -> _dict:
        out = _dict()
        for k, v in self._fields().items():
            if isinstance(v, list) and v and all(isinstance(r, Document) for r in v):
                out[k] = [r.as_dict() for r in v]
            elif no_nulls and v is None:
                continue
            else:
                out[k] = v
        return out

    # -- giá trị mặc định / chuẩn hoá
    def apply_defaults(self) -> None:
        for f in self.meta.column_fields():
            if self.__dict__.get(f.fieldname) is None:
                default = f.get("default")
                if default not in (None, ""):
                    if default == "Today":
                        default = _util.nowdate()
                    elif default == "Now":
                        default = now()
                    self.__dict__[f.fieldname] = (
                        coerce(f.fieldtype, default)
                        if f.fieldtype in _NUMERIC
                        else default
                    )
                elif f.fieldtype in _NUMERIC:
                    self.__dict__[f.fieldname] = 0
        if self.__dict__.get("docstatus") is None:
            self.__dict__["docstatus"] = 0

    def _check_mandatory(self) -> None:
        if self.flags.ignore_mandatory:
            return
        missing = [
            f.label or f.fieldname
            for f in self.meta.column_fields()
            if f.get("reqd") and self.__dict__.get(f.fieldname) in (None, "")
        ]
        if missing:
            LOCAL.response["http_status_code"] = 417
            raise _exc.MandatoryError(
                f"{self.doctype}: Value missing for: {', '.join(missing)}"
            )

    def _check_unique(self) -> None:
        for f in self.meta.column_fields():
            if (
                f.get("unique")
                and f.fieldname != "name"
                and self.__dict__.get(f.fieldname) not in (None, "")
            ):
                rows = db().get_all(
                    self.doctype,
                    filters={f.fieldname: self.__dict__[f.fieldname]},
                    fields=["name"],
                )
                if any(r["name"] != self.name for r in rows):
                    raise _exc.DuplicateEntryError(
                        self.doctype, self.name, f"{f.fieldname} must be unique"
                    )

    # -- hook / sự kiện
    def run_method(self, event: str, *args: Any, **kwargs: Any) -> None:
        for path in _hook_paths(self.doctype, event):
            call(path, self, event)

    def check_permission(self, ptype: str = "read", permlevel: Any = None) -> None:
        has_permission(self.doctype, ptype, self, throw=True)

    def has_permission(self, ptype: str = "read", user: str | None = None) -> bool:
        return has_permission(self.doctype, ptype, self, user)

    def _perm(self, ptype: str, ignore: Any) -> None:
        if (
            ignore
            or self.flags.ignore_permissions
            or (LOCAL.flags.get("vita_method") and self.doctype.startswith("Vita "))
        ):
            return
        self.check_permission(ptype)

    # -- ghi
    def _std_new(self) -> None:
        user = LOCAL.session.user
        stamp = now()
        self.__dict__["owner"] = self.__dict__.get("owner") or user
        self.__dict__["creation"] = self.__dict__.get("creation") or stamp
        self.__dict__["modified"] = stamp
        self.__dict__["modified_by"] = user

    def _write_children(self) -> None:
        d = db()
        for f in self.meta.get_table_fields():
            rows: list[Document] = self.__dict__.get(f.fieldname) or []
            d.ensure_table(f.options)
            d.begin()
            d.conn.execute(
                f"delete from `tab{f.options}` where parent = ? and parenttype = ? and parentfield = ?",
                [self.name, self.doctype, f.fieldname],
            )
            for i, child in enumerate(rows, start=1):
                child.__dict__.update(
                    idx=i,
                    parent=self.name,
                    parenttype=self.doctype,
                    parentfield=f.fieldname,
                )
                child.apply_defaults()
                if not child.name:
                    child.__dict__["name"] = generate_hash(length=10)
                child.__dict__["owner"] = child.owner or LOCAL.session.user
                child.__dict__["creation"] = child.creation or now()
                child.__dict__["modified"] = now()
                child.__dict__["modified_by"] = LOCAL.session.user
                d.insert_row(f.options, child._fields())
                child._new = False

    def insert(
        self,
        ignore_permissions: Any = None,
        ignore_links: Any = None,
        ignore_if_duplicate: bool = False,
        ignore_mandatory: Any = None,
        set_name: str | None = None,
        set_child_names: bool = True,
    ) -> Document:
        if ignore_mandatory:
            self.flags.ignore_mandatory = True
        self._perm("create", ignore_permissions)
        if set_name:
            self.__dict__["name"] = set_name
        self.run_method("before_insert")
        self.apply_defaults()
        self._std_new()
        set_new_name(self)
        self.run_method("before_validate")
        self.run_method("validate")
        self.run_method("before_save")
        self._check_mandatory()
        self._check_unique()
        d = db()
        if self.meta.issingle:
            d.set_single_value(
                self.doctype,
                {
                    f.fieldname: self.__dict__.get(f.fieldname)
                    for f in self.meta.column_fields()
                },
            )
        else:
            try:
                d.insert_row(self.doctype, self._fields())
            except _exc.DuplicateEntryError:
                if ignore_if_duplicate:
                    return self
                LOCAL.response["http_status_code"] = 409
                raise
            self._write_children()
        self._new = False
        self.run_method("after_insert")
        self.run_method("on_update")
        self.run_method("on_change")
        return self

    def save(
        self, ignore_permissions: Any = None, ignore_version: Any = None, **_kw: Any
    ) -> Document:
        if self.is_new():
            return self.insert(ignore_permissions=ignore_permissions)
        self._perm("write", ignore_permissions)
        self.__dict__["_doc_before_save"] = _before_copy(self.doctype, self.name)
        self.apply_defaults()
        self.__dict__["modified"] = now()
        self.__dict__["modified_by"] = LOCAL.session.user
        self.run_method("before_validate")
        self.run_method("validate")
        self.run_method("before_save")
        self._check_mandatory()
        self._check_unique()
        d = db()
        if self.meta.issingle:
            d.set_single_value(
                self.doctype,
                {
                    f.fieldname: self.__dict__.get(f.fieldname)
                    for f in self.meta.column_fields()
                },
            )
        else:
            d.update_row(self.doctype, self.name, self._fields())
            self._write_children()
        self.run_method("on_update")
        self.run_method("on_change")
        return self

    def get_doc_before_save(self) -> Document | None:
        return self.__dict__.get("_doc_before_save")

    def submit(self) -> Document:
        self._perm("submit", None)
        self.__dict__["docstatus"] = 1
        self.run_method("before_submit")
        self.save(ignore_permissions=True)
        self.run_method("on_submit")
        return self

    def cancel(self) -> Document:
        self._perm("cancel", None)
        self.__dict__["docstatus"] = 2
        self.run_method("before_cancel")
        self.save(ignore_permissions=True)
        self.run_method("on_cancel")
        return self

    def delete(self, ignore_permissions: bool = False, force: bool = False) -> None:
        delete_doc(
            self.doctype, self.name, ignore_permissions=ignore_permissions, force=force
        )

    def db_set(
        self,
        fieldname: Any,
        value: Any = None,
        update_modified: bool = True,
        notify: bool = False,
        commit: bool = False,
    ) -> None:
        values = dict(fieldname) if isinstance(fieldname, dict) else {fieldname: value}
        self.__dict__.update(values)
        db().set_value(self.doctype, self.name, values, update_modified=update_modified)
        if commit:
            db().commit()

    def reload(self) -> Document:
        fresh = Document(self.doctype, self.name)
        self.__dict__.update(fresh.__dict__)
        return self

    def add_comment(
        self, comment_type: str = "Comment", text: str | None = None, **_kw: Any
    ) -> Document:
        return Document(
            {
                "doctype": "Comment",
                "comment_type": comment_type,
                "reference_doctype": self.doctype,
                "reference_name": self.name,
                "content": text,
            }
        ).insert(ignore_permissions=True)

    def get_title(self) -> str:
        return cstr(self.get("title") or self.name)

    # -- User
    def add_roles(self, *roles: str) -> None:
        have = {r.role for r in self.roles or []}
        for role in roles:
            if role not in have:
                self.append("roles", {"role": role})
        self.save(ignore_permissions=True)


def get_doc(*args: Any, **kwargs: Any) -> Document:
    return Document(*args, **kwargs)


def get_cached_doc(*args: Any, **kwargs: Any) -> Document:
    return Document(*args, **kwargs)


def new_doc(doctype: str, *_a: Any, **kwargs: Any) -> Document:
    doc = Document({"doctype": doctype, **kwargs})
    doc.apply_defaults()
    return doc


def delete_doc(
    doctype: str,
    name: str | None = None,
    force: Any = 0,
    ignore_doctypes: Any = None,
    for_reload: bool = False,
    ignore_permissions: bool = False,
    flags: Any = None,
    ignore_on_trash: bool = False,
    ignore_missing: bool = True,
    delete_permanently: bool = False,
) -> None:
    d = db()
    if not d.exists(doctype, name):
        if ignore_missing:
            return
        raise _exc.DoesNotExistError(f"{doctype} {name} not found")
    doc = Document(doctype, name)
    if not (ignore_permissions or force):
        has_permission(doctype, "delete", doc, throw=True)
    elif not ignore_permissions:
        pass
    if doc.get("docstatus") == 1 and not force:
        raise _exc.ValidationError(f"Cannot delete submitted {doctype} {name}")
    if not ignore_on_trash:
        doc.run_method("on_trash")
    for f in doc.meta.get_table_fields():
        d.delete(f.options, {"parent": name, "parenttype": doctype})
    d.delete_row(doctype, name)
    if not ignore_on_trash:
        doc.run_method("after_delete")


def as_json(obj: Any, indent: int | None = None, separators: Any = None) -> str:
    return _util.as_json(obj, indent)


def parse_json(val: Any) -> Any:
    return _util.parse_json(val)


# ---------------------------------------------------------------- Custom Field (setup/custom_fields.py)
def create_custom_fields(
    custom_fields: dict[Any, list[dict[str, Any]]],
    ignore_validate: bool = False,
    update: bool = True,
) -> None:
    for dts, fields in custom_fields.items():
        names = [dts] if isinstance(dts, str) else list(dts)
        for dt_name in names:
            meta = get_meta(dt_name)
            for f in fields:
                meta.add_field({k: v for k, v in f.items() if k != "insert_after"})
            db().ensure_table(dt_name)


def make_get_request(url: str, **_kw: Any) -> Any:
    raise ConnectionError(
        "dev-live: không gọi mạng ngoài (enable_external_geocoding=False)"
    )


def get_csrf_token() -> str:
    token = LOCAL.session.data.get("csrf_token")
    if not token:
        token = secrets.token_hex(16)
        LOCAL.session.data["csrf_token"] = token
    return token


class _Redirect(_exc.Redirect):
    pass


# ---------------------------------------------------------------- phương thức hệ thống whitelisted (frappe.*)
@whitelist(allow_guest=True)
def ping() -> str:
    return "pong"


@whitelist(allow_guest=True)
def get_logged_user() -> str:
    return LOCAL.session.user


def _client_get(
    doctype: str, name: str | None = None, filters: Any = None, **_kw: Any
) -> Any:
    doc = Document(doctype, name if name else db().get_value(doctype, filters, "name"))
    doc.check_permission("read")
    return doc.as_dict()


def _client_get_list(
    doctype: str,
    fields: Any = None,
    filters: Any = None,
    order_by: str | None = None,
    limit_start: int = 0,
    limit_page_length: int = 20,
    **_kw: Any,
) -> Any:
    if isinstance(filters, str):
        filters = json.loads(filters)
    if isinstance(fields, str):
        fields = json.loads(fields)
    return get_list(
        doctype,
        fields=fields,
        filters=filters,
        order_by=order_by,
        limit_start=limit_start,
        limit_page_length=limit_page_length,
    )


def _client_get_count(doctype: str, filters: Any = None, **_kw: Any) -> int:
    if isinstance(filters, str):
        filters = json.loads(filters)
    has_permission(doctype, "read", throw=True)
    return db().count(doctype, filters)


# ---------------------------------------------------------------- xác thực (phiên + mật khẩu) do server dev-live cấp
AUTH_BACKEND: Any = (
    None  # server.App tự gắn vào (check_password/set_password/clear_sessions)
)


def clear_sessions(
    user: str | None = None, keep_current: bool = False, force: bool = False, **_kw: Any
) -> None:
    """Như frappe.sessions.clear_sessions: xoá phiên của `user`, giữ phiên hiện tại nếu keep_current."""
    if AUTH_BACKEND is None:
        raise RuntimeError("dev-live: chưa có AUTH_BACKEND")
    AUTH_BACKEND.clear_sessions(
        user or LOCAL.session.user, LOCAL.session.sid if keep_current else None
    )


def check_password(user: str, pwd: str, **_kw: Any) -> str:
    """Như frappe.utils.password.check_password: sai thì AuthenticationError."""
    if AUTH_BACKEND is None or not AUTH_BACKEND.check_password(user, pwd):
        raise _exc.AuthenticationError("Incorrect password")
    return user


def update_password(user: str, pwd: str, **_kw: Any) -> None:
    if AUTH_BACKEND is None:
        raise RuntimeError("dev-live: chưa có AUTH_BACKEND")
    AUTH_BACKEND.set_password(user, pwd)


# ---------------------------------------------------------------- lắp ráp module `frappe`
def _make_module(name: str, **attrs: Any) -> types.ModuleType:
    mod = types.ModuleType(name)
    mod.__path__ = []  # type: ignore[attr-defined]
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    parent, _, leaf = name.rpartition(".")
    if parent:
        setattr(sys.modules[parent], leaf, mod)
    return mod


def install(database: Database) -> _FrappeModule:
    """Gắn DB và đưa shim vào sys.modules (gọi một lần, TRƯỚC import vita_erp)."""
    global DB
    DB = database
    set_session_user_getter(lambda: LOCAL.session.user)
    exports: dict[str, Any] = {
        "whitelist": whitelist,
        "get_attr": get_attr,
        "call": call,
        "get_hooks": get_hooks,
        "msgprint": msgprint,
        "throw": throw,
        "errprint": errprint,
        "get_traceback": get_traceback,
        "log_error": log_error,
        "logger": logger,
        "enqueue": enqueue,
        "sendmail": sendmail,
        "get_request_header": get_request_header,
        "generate_hash": generate_hash,
        "clear_cache": clear_cache,
        "set_user": set_user,
        "cache": cache,
        "get_meta": get_meta,
        "get_roles": get_roles,
        "has_permission": has_permission,
        "get_all": get_all,
        "get_list": get_list,
        "get_doc": get_doc,
        "get_cached_doc": get_cached_doc,
        "new_doc": new_doc,
        "delete_doc": delete_doc,
        "as_json": as_json,
        "parse_json": parse_json,
        "_dict": _dict,
        "Document": Document,
        "get_cached_value": lambda dt, dn, f, **kw: database.get_value(dt, dn, f),
        "ping": ping,
    }
    for k, v in exports.items():
        setattr(frappe, k, v)
    for name in (
        "ValidationError",
        "PermissionError",
        "AuthenticationError",
        "DoesNotExistError",
        "NameError",
        "DuplicateEntryError",
        "MandatoryError",
        "LinkValidationError",
        "UpdateAfterSubmitError",
        "DocstatusTransitionError",
        "Redirect",
    ):
        setattr(frappe, name, getattr(_exc, name))
    sys.modules["frappe"] = frappe
    _make_module(
        "frappe.exceptions",
        **{n: v for n, v in vars(_exc).items() if isinstance(v, type)},
    )
    _make_module(
        "frappe.utils",
        getdate=_util.getdate,
        get_datetime=_util.get_datetime,
        now_datetime=_util.now_datetime,
        now=_util.now,
        nowdate=_util.nowdate,
        today=_util.today,
        add_days=_util.add_days,
        add_months=_util.add_months,
        date_diff=_util.date_diff,
        get_first_day=_util.get_first_day,
        get_last_day=_util.get_last_day,
        flt=_util.flt,
        cint=_util.cint,
        cstr=_util.cstr,
    )
    _make_module(
        "frappe.utils.password",
        check_password=check_password,
        update_password=update_password,
    )
    _make_module("frappe.model")
    _make_module("frappe.model.document", Document=Document)
    _make_module("frappe.custom")
    _make_module("frappe.custom.doctype")
    _make_module("frappe.custom.doctype.custom_field")
    _make_module(
        "frappe.custom.doctype.custom_field.custom_field",
        create_custom_fields=create_custom_fields,
    )
    _make_module(
        "frappe.sessions", get_csrf_token=get_csrf_token, clear_sessions=clear_sessions
    )
    _make_module("frappe.integrations")
    _make_module("frappe.integrations.utils", make_get_request=make_get_request)
    _make_module("frappe.auth", get_logged_user=get_logged_user)
    _make_module(
        "frappe.client",
        get=whitelist()(_client_get),
        get_list=whitelist()(_client_get_list),
        get_count=whitelist()(_client_get_count),
    )
    _make_module("frappe.handler", ping=ping)
    return frappe


def server_messages() -> str | None:
    if not LOCAL.message_log:
        return None
    return json.dumps(
        [json.dumps(m, ensure_ascii=False) for m in LOCAL.message_log],
        ensure_ascii=False,
    )


# giữ tham chiếu để linter không báo import thừa
_UNUSED = (functools, cint, sql_datetime)
