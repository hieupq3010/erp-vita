"""Bản giả tối thiểu của `frappe` để chạy lớp services/api trong test cục bộ (không có bench).

Chỉ đủ cho các đường đi được kiểm: kho tài liệu trong bộ nhớ, get_all lọc bằng, cache, db.sql ghi lại
lệnh, session/roles/local. Kiểm tích hợp thật vẫn chạy ở CI (FrappeTestCase).
"""

from __future__ import annotations

import itertools
import sys
import types
from collections.abc import Callable
from datetime import date, datetime
from typing import Any


class FakePermissionError(Exception):
    pass


class FakeValidationError(Exception):
    pass


class FakeDoesNotExistError(LookupError):
    pass


class FakeDoc:
    def __init__(self, fake: FakeFrappe, doctype: str, values: dict[str, Any]) -> None:
        object.__setattr__(self, "_fake", fake)
        object.__setattr__(self, "doctype", doctype)
        object.__setattr__(self, "_values", dict(values))

    def __getattr__(self, key: str) -> Any:
        if key.startswith("__"):
            raise AttributeError(key)
        return self._values.get(key)

    def __setattr__(self, key: str, value: Any) -> None:
        self._values[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, default)

    def insert(self, **_kw: Any) -> FakeDoc:
        self._fake.write_kw.append(("insert", _kw))
        if not self._values.get("name"):
            self._values["name"] = f"{self.doctype[:3].upper()}-{next(self._fake.counter)}"
        self._fake.store.setdefault(self.doctype, {})[self._values["name"]] = dict(self._values)
        self._fake.events.append(("insert", self.doctype, self._values["name"]))
        return self

    def save(self, **_kw: Any) -> FakeDoc:
        self._fake.write_kw.append(("save", _kw))
        if not self._values.get("name"):
            return self.insert()
        self._fake.store.setdefault(self.doctype, {})[self._values["name"]] = dict(self._values)
        self._fake.events.append(("save", self.doctype, self._values["name"]))
        return self

    def update(self, values: dict[str, Any]) -> None:
        self._values.update(values)

    def db_set(self, field: Any, value: Any = None, **_kw: Any) -> None:
        values = field if isinstance(field, dict) else {field: value}
        self._values.update(values)
        row = self._fake.store.get(self.doctype, {}).get(self._values.get("name"))
        if row is not None:
            row.update(values)
        self._fake.events.append(("db_set", self.doctype, str(self._values.get("name"))))

    def add_comment(self, comment_type: str, text: str = "", **_kw: Any) -> None:
        self._fake.comments.append(
            (self.doctype, str(self._values.get("name")), comment_type, text)
        )


_CMP: dict[str, Callable[[Any, Any], bool]] = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "!=": lambda a, b: a != b,
}


class _Row:
    def __init__(self, values: dict[str, Any]) -> None:
        self.__dict__.update(values)

    def __getattr__(self, key: str) -> Any:
        if key.startswith("__"):
            raise AttributeError(key)
        return None  # như frappe._dict: trường được yêu cầu nhưng chưa ghi -> None

    def __iter__(self) -> Any:
        return iter(self.__dict__.items())

    def keys(self) -> Any:
        return self.__dict__.keys()

    def get(self, key: str, default: Any = None) -> Any:
        return self.__dict__.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.__dict__[key]


class _Cache:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.ttls: dict[str, Any] = {}  # expires_in_sec đã ghi theo khoá (kiểm hạn của bucket)

    def get_value(self, key: str) -> Any:
        return self.data.get(key)

    def set_value(self, key: str, value: Any, user: Any = None, expires_in_sec: Any = None) -> None:
        self.data[key] = value
        self.ttls[key] = expires_in_sec

    def delete_value(self, key: str) -> None:
        self.data.pop(key, None)

    def ping(self) -> bool:
        return True


class _AfterCommit:
    def __init__(self) -> None:
        self.callbacks: list[Callable[[], None]] = []

    def add(self, fn: Callable[[], None]) -> None:
        self.callbacks.append(fn)

    def run(self) -> None:
        for fn in self.callbacks:
            fn()
        self.callbacks.clear()


class FakeDb:
    def __init__(self, fake: FakeFrappe) -> None:
        self._fake = fake
        self.sql_calls: list[tuple[str, Any]] = []
        self.sql_results: list[Any] = []
        self.after_commit = _AfterCommit()
        self.single: dict[tuple[str, str], Any] = {}
        self.savepoints: list[tuple[str, str]] = []

    def sql(self, query: str, values: Any = None, as_dict: bool = False) -> Any:
        if "`tabSingles`" in query:  # đọc cấu hình Single: không tiêu thụ hàng đợi kết quả của test
            doctype, field = values
            hit = self.single.get((doctype, field))
            return [] if hit is None else [(hit,)]
        self.sql_calls.append((" ".join(query.split()), values))
        return self.sql_results.pop(0) if self.sql_results else []

    def exists(self, doctype: str, name: Any) -> bool:
        if isinstance(name, dict):
            return bool(self._fake.match(doctype, name))
        return name in self._fake.store.get(doctype, {})

    def get_value(
        self, doctype: str, name: Any, field: Any = "name", as_dict: bool = False, **_kw: Any
    ) -> Any:
        rows = self._fake.match(doctype, name if isinstance(name, dict) else {"name": name})
        if not rows:
            return None
        if isinstance(field, str):
            return rows[0].get(field)
        if as_dict:
            return _Row({f: rows[0].get(f) for f in field})
        return tuple(rows[0].get(f) for f in field)

    def savepoint(self, name: str) -> None:
        self.savepoints.append(("savepoint", name))

    def commit(self) -> None:
        self.commits = getattr(self, "commits", 0) + 1

    def rollback(self, *, save_point: str | None = None) -> None:
        self.savepoints.append(("rollback", save_point or ""))

    @staticmethod
    def escape(value: Any) -> str:
        """Giống pymysql: bao nháy đơn, nhân đôi dấu gạch chéo ngược và thoát nháy đơn."""
        return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"

    def set_value(self, doctype: str, name: str, field: Any, value: Any = None, **_kw: Any) -> None:
        row = self._fake.store[doctype][name]
        if isinstance(field, dict):
            row.update(field)
        else:
            row[field] = value

    def get_single_value(self, doctype: str, field: str) -> Any:
        return self.single.get((doctype, field))


class FakeFrappe(types.ModuleType):
    PermissionError = FakePermissionError
    ValidationError = FakeValidationError
    DoesNotExistError = FakeDoesNotExistError

    def __init__(self) -> None:
        super().__init__("frappe")
        self.counter = itertools.count(1)
        self.store: dict[str, dict[str, dict[str, Any]]] = {}
        self.events: list[tuple[str, str, str]] = []
        self.reads: list[tuple[str, str, bool]] = []  # (doctype, name, for_update) của get_doc
        self.comments: list[tuple[str, str, str, str]] = []
        self.write_kw: list[tuple[str, dict[str, Any]]] = []  # kwargs của insert()/save()
        self.db = FakeDb(self)
        self._cache = _Cache()
        self.session = types.SimpleNamespace(user="tester@x")
        self.local = types.SimpleNamespace(response={})
        self.conf: dict[str, Any] = {}
        self.roles: list[str] = ["System Manager"]
        self.headers: dict[str, str] = {}
        self.today = date(2026, 12, 9)
        self.now = datetime(2026, 12, 9, 9, 0)
        self.hooks: dict[str, list[str]] = {}
        self.attrs: dict[str, Callable[..., Any]] = {}
        self.error_logs: list[dict[str, Any]] = []
        self.utils = types.SimpleNamespace(
            getdate=self._getdate,
            now_datetime=lambda: self.now,
            get_datetime=lambda v: v,
        )

    # ---- API giả ----
    def whitelist(self, **_kw: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        return lambda fn: fn

    def get_hooks(self, key: str, default: Any = None) -> list[str]:
        return list(self.hooks.get(key, default or []))

    def get_attr(self, path: str) -> Callable[..., Any]:
        return self.attrs[path]

    def log_error(self, title: str | None = None, message: str | None = None, **kw: Any) -> None:
        self.error_logs.append({"title": title, "message": message, **kw})

    @staticmethod
    def get_traceback() -> str:
        return "traceback"

    def cache(self) -> _Cache:
        return self._cache

    def get_roles(self) -> list[str]:
        return list(self.roles)

    def get_request_header(self, name: str, default: str | None = None) -> str | None:
        return self.headers.get(name, default)

    def throw(self, msg: str, exc: type[Exception] = Exception, **_kw: Any) -> None:
        raise exc(msg)

    def _getdate(self, value: Any = None) -> date:
        if value is None:
            return self.today
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return date.fromisoformat(str(value))

    def match(self, doctype: str, filters: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in self.store.get(doctype, {}).values():
            if all(self._ok(row.get(k), v) for k, v in (filters or {}).items()):
                out.append(row)
        return sorted(out, key=lambda r: str(r.get("name")))

    @staticmethod
    def _ok(actual: Any, cond: Any) -> bool:
        if isinstance(cond, list | tuple) and cond and cond[0] == "in":
            return actual in cond[1]
        if isinstance(cond, list | tuple) and cond and cond[0] == "is":
            return actual not in (None, "")
        if isinstance(cond, list | tuple) and len(cond) == 2 and cond[0] in _CMP:
            return actual is not None and _CMP[cond[0]](actual, cond[1])
        return actual == cond

    def get_all(
        self,
        doctype: str,
        filters: dict[str, Any] | None = None,
        fields: list[str] | None = None,
        pluck: str | None = None,
        order_by: str | None = None,
        **_kw: Any,
    ) -> list[Any]:
        rows = self.match(doctype, filters or {})
        if pluck:
            return [r.get(pluck) for r in rows]
        return [_Row(r) for r in rows]

    def get_doc(self, doctype: Any, name: str | None = None, **kw: Any) -> FakeDoc:
        if isinstance(doctype, dict):
            values = dict(doctype)
            return FakeDoc(self, str(values.pop("doctype")), values)
        self.reads.append((doctype, str(name), bool(kw.get("for_update"))))
        row = self.store.get(doctype, {}).get(str(name))
        if row is None:
            raise FakeDoesNotExistError(f"{doctype} {name} not found")
        return FakeDoc(self, doctype, row)

    def new_doc(self, doctype: str) -> FakeDoc:
        return FakeDoc(self, doctype, {})

    def delete_doc(self, doctype: str, name: str, **_kw: Any) -> None:
        self.store.get(doctype, {}).pop(name, None)
        self.events.append(("delete", doctype, name))

    # ---- tiện cho test ----
    def put(self, doctype: str, name: str, **values: Any) -> None:
        self.store.setdefault(doctype, {})[name] = {"name": name, **values}

    def row(self, doctype: str, name: str) -> dict[str, Any]:
        return self.store[doctype][name]


def install() -> FakeFrappe:
    fake = FakeFrappe()
    sys.modules["frappe"] = fake
    return fake
