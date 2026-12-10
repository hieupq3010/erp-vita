"""Lớp CSDL SQLite cho shim `frappe.db`: bảng `tab<DocType>` có cột thật, dịch SQL kiểu MariaDB."""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import threading
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

from .exc import DuplicateEntryError, OperationalError
from .meta import NO_COLUMN, STANDARD_COLUMNS, get_meta, sql_type
from .util import _dict, cint, flt, get_datetime, getdate, now, sql_datetime

# ---- Chuyển đổi kiểu: cột khai DATE_TEXT/DATETIME_TEXT trả về date/datetime như MariaDB ----


def _conv_date(raw: bytes) -> Any:
    text = raw.decode("utf-8", "replace")
    try:
        if (
            len(text) > 10
        ):  # vài cột khai Date nhưng code ghi cả giờ: giữ nguyên thành datetime
            return dt.datetime.fromisoformat(text)
        return dt.date.fromisoformat(text)
    except ValueError:
        return text


def _conv_datetime(raw: bytes) -> Any:
    text = raw.decode("utf-8", "replace")
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return text


sqlite3.register_converter("DATE_TEXT", _conv_date)
sqlite3.register_converter("DATETIME_TEXT", _conv_datetime)
sqlite3.register_adapter(dt.datetime, sql_datetime)
sqlite3.register_adapter(dt.date, lambda d: d.isoformat())
sqlite3.register_adapter(Decimal, lambda d: float(d))
sqlite3.register_adapter(dt.timedelta, str)


def _like_regex(pattern: str, escape: str = "\\") -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == escape and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        out.append(".*" if ch == "%" else "." if ch == "_" else re.escape(ch))
        i += 1
    return re.compile("^" + "".join(out) + "$", re.IGNORECASE | re.DOTALL)


_LIKE_CACHE: dict[str, re.Pattern[str]] = {}


def _like(pattern: Any, value: Any, escape: Any = "\\") -> int | None:
    """LIKE kiểu MariaDB: không phân biệt hoa thường (cả Unicode), `\\` là ký tự thoát mặc định."""
    if pattern is None or value is None:
        return None
    key = f"{escape}{pattern}"
    rx = _LIKE_CACHE.get(key)
    if rx is None:
        rx = _LIKE_CACHE[key] = _like_regex(str(pattern), str(escape or "\\"))
    return 1 if rx.match(str(value)) else 0


_FOR_UPDATE = re.compile(
    r"\s+for\s+update\b(?:\s+(?:nowait|skip\s+locked))?", re.IGNORECASE
)
_SHARE_MODE = re.compile(r"\s+lock\s+in\s+share\s+mode\b", re.IGNORECASE)
_TABLE_REF = re.compile(r"`tab([^`]+)`")


def _expand(value: Any) -> tuple[str, list[Any]]:
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        if not items:
            return "(NULL)", []
        return "(" + ",".join("?" * len(items)) + ")", items
    return "?", [value]


def translate(query: str, values: Any) -> tuple[str, list[Any]]:
    """Dịch câu SQL MariaDB (`%s`, `%(n)s`, FOR UPDATE) sang SQLite. Trả (sql, tham số vị trí)."""
    q = _SHARE_MODE.sub("", _FOR_UPDATE.sub("", query))
    if values is None or (isinstance(values, (tuple, list, dict)) and not values):
        return q, []
    params: list[Any] = []
    if isinstance(values, dict):

        def repl_named(m: re.Match[str]) -> str:
            marks, items = _expand(values[m.group(1)])
            params.extend(items)
            return marks

        q = re.sub(r"%\((\w+)\)s", repl_named, q)
        return q.replace("%%", "%"), params
    seq = list(values) if isinstance(values, (tuple, list)) else [values]
    it = iter(seq)

    def repl_pos(m: re.Match[str]) -> str:
        if m.group(0) == "%%":
            return "%"
        marks, items = _expand(next(it))
        params.extend(items)
        return marks

    q = re.sub(r"%%|%s", repl_pos, q)
    return q, params


def coerce(fieldtype: str | None, value: Any) -> Any:
    """Ép giá trị theo kiểu field trước khi ghi."""
    if value is None:
        return None
    if fieldtype == "Date":
        if value == "":
            return None
        if isinstance(value, dt.datetime) or (
            isinstance(value, str) and len(value.strip()) > 10
        ):
            return sql_datetime(get_datetime(value))
        return getdate(value).isoformat()
    if fieldtype == "Datetime":
        return None if value == "" else sql_datetime(get_datetime(value))
    if fieldtype in ("Check", "Int"):
        if isinstance(value, bool):
            return int(value)
        return cint(value) if value != "" else None if fieldtype == "Int" else 0
    if fieldtype in ("Float", "Currency", "Percent", "Rating"):
        return None if value == "" else flt(value)
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dt.datetime):
        return sql_datetime(value)
    if isinstance(value, dt.date):
        return value.isoformat()
    return value


class _Callbacks:
    def __init__(self) -> None:
        self._fns: list[Callable[..., Any]] = []

    def add(self, fn: Callable[..., Any]) -> None:
        self._fns.append(fn)

    def run(self) -> None:
        fns, self._fns = self._fns, []
        for fn in fns:
            fn()

    def clear(self) -> None:
        self._fns = []


def _quote(col: str) -> str:
    return col if ("." in col or "(" in col or " " in col or col == "*") else f"`{col}`"


class Database:
    """Tương đương frappe.db. Một kết nối dùng chung; server tuần tự hoá yêu cầu bằng một khoá."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.conn = sqlite3.connect(
            self.path,
            detect_types=sqlite3.PARSE_DECLTYPES,
            isolation_level=None,
            check_same_thread=False,
        )
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.create_function("like", 2, _like)
        self.conn.create_function("like", 3, _like)
        self.after_commit = _Callbacks()
        self.after_rollback = _Callbacks()
        self.value_cache: dict[str, Any] = {}
        self.lock = threading.RLock()
        self._known: dict[str, set[str]] = {}
        self.conn.execute(
            "create table if not exists `tabSingles` (doctype text, field text, value text, "
            "primary key (doctype, field))"
        )

    # ---- giao dịch ----
    def begin(self) -> None:
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")

    def commit(self) -> None:
        if self.conn.in_transaction:
            self.conn.execute("COMMIT")
        self.after_rollback.clear()
        self.after_commit.run()

    def rollback(self, *, save_point: str | None = None) -> None:
        if save_point:
            self.conn.execute(f'ROLLBACK TO SAVEPOINT "{save_point}"')
            return
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")
        self.after_commit.clear()
        self.after_rollback.run()

    def savepoint(self, save_point: str) -> None:
        self.begin()
        self.conn.execute(f'SAVEPOINT "{save_point}"')

    def release_savepoint(self, save_point: str) -> None:
        self.conn.execute(f'RELEASE SAVEPOINT "{save_point}"')

    # ---- giản đồ ----
    def table_columns(self, doctype: str) -> set[str]:
        rows = self.conn.execute(f"PRAGMA table_info(`tab{doctype}`)").fetchall()
        return {r[1] for r in rows}

    def ensure_table(self, doctype: str) -> None:
        meta = get_meta(doctype)
        if meta.issingle:
            return
        want = meta.columns()
        known = self._known.get(doctype)
        if known is None:
            have = self.table_columns(doctype)
            if not have:
                cols = ", ".join(
                    f"`{c}` {t}" + (" PRIMARY KEY" if c == "name" else "")
                    for c, t in want.items()
                )
                self.conn.execute(f"create table if not exists `tab{doctype}` ({cols})")
                self.conn.execute(
                    f"create index if not exists `idx_{doctype}_parent` on `tab{doctype}` (`parent`)"
                )
                have = set(want)
            known = self._known[doctype] = have
        for col in want:
            if col not in known:
                self.conn.execute(
                    f"alter table `tab{doctype}` add column `{col}` {want[col]}"
                )
                known.add(col)

    def ensure_column(self, doctype: str, col: str, fieldtype: str = "Data") -> None:
        """Thêm cột cho DocType chuẩn dựng tối thiểu (DocType Vita khai báo đủ trong JSON)."""
        meta = get_meta(doctype)
        self.ensure_table(doctype)
        known = self._known[doctype]
        if col in known or col in STANDARD_COLUMNS or fieldtype in NO_COLUMN:
            return
        if not meta.standard:
            raise OperationalError(f"Unknown column '{col}' in DocType {doctype}")
        meta.add_field({"fieldname": col, "fieldtype": fieldtype})
        self.conn.execute(
            f"alter table `tab{doctype}` add column `{col}` {sql_type(fieldtype)}"
        )
        known.add(col)

    # ---- sql thô ----
    def sql(
        self,
        query: str,
        values: Any = None,
        as_dict: Any = 0,
        as_list: Any = 0,
        debug: Any = 0,
        ignore_ddl: Any = 0,
        auto_commit: Any = 0,
        pluck: str | bool | None = None,
        update: dict[str, Any] | None = None,
        explain: bool = False,
        run: bool = True,
        as_iterator: bool = False,
        **_kw: Any,
    ) -> Any:
        sql, params = translate(query, values)
        for dtname in set(_TABLE_REF.findall(sql)):
            self.ensure_table(dtname)
        self.begin()
        try:
            cur = self.conn.execute(sql, params)
        except sqlite3.IntegrityError as e:
            raise DuplicateEntryError(str(e)) from e
        if cur.description is None:
            return []
        rows = cur.fetchall()
        if as_dict or update is not None:
            names = [d[0] for d in cur.description]
            out = [_dict(zip(names, r, strict=False)) for r in rows]
            if update:
                for r in out:
                    r.update(update)
            return out
        if pluck:
            return [r[0] for r in rows]
        if as_list:
            return [list(r) for r in rows]
        return rows

    def sql_list(self, query: str, values: Any = None, **kw: Any) -> list[Any]:
        return [r[0] for r in self.sql(query, values, **kw)]

    def escape(self, s: Any, percent: bool = True) -> str:
        if s is None:
            return "NULL"
        if isinstance(s, (int, float)):
            return str(s)
        return "'" + str(s).replace("'", "''") + "'"

    # ---- bộ lọc -> WHERE ----
    def _cond(
        self, doctype: str, field: str, op: str, value: Any, out: list[Any]
    ) -> str:
        col = _quote(f"tab{doctype}.{field}") if False else f"`tab{doctype}`.`{field}`"
        o = op.strip().lower()
        if o in ("=", "==") and value is None:
            return f"({col} is null or {col} = '')"
        if o == "!=" and value is None:
            return f"({col} is not null and {col} != '')"
        if o == "!=":
            out.append(value)
            return f"({col} is null or {col} != ?)"
        if o in ("=", ">", "<", ">=", "<="):
            out.append(value)
            return f"{col} {o} ?"
        if o in ("in", "not in"):
            items = (
                list(value)
                if isinstance(value, (list, tuple, set, frozenset))
                else [v.strip() for v in str(value).split(",")]
            )
            if not items:
                return "1=0" if o == "in" else "1=1"
            out.extend(items)
            marks = ",".join("?" * len(items))
            return f"{col} {'not ' if o == 'not in' else ''}in ({marks})"
        if o in ("like", "not like"):
            out.append(value)
            return f"{col} {'not ' if o == 'not like' else ''}like ?"
        if o == "between":
            lo, hi = list(value)[:2]
            out.extend([lo, hi])
            return f"{col} between ? and ?"
        if o == "is":
            if str(value).lower() == "set":
                return f"({col} is not null and {col} != '')"
            return f"({col} is null or {col} = '')"
        raise OperationalError(f"Unsupported filter operator {op!r}")

    def _iter_filters(self, filters: Any) -> list[tuple[str, str, Any]]:
        if not filters:
            return []
        if isinstance(filters, str):
            return [("name", "=", filters)]
        if isinstance(filters, dict):
            out: list[tuple[str, str, Any]] = []
            for k, v in filters.items():
                if (
                    isinstance(v, (list, tuple))
                    and len(v) == 2
                    and isinstance(v[0], str)
                    and v[0].lower()
                    in (
                        "=",
                        "!=",
                        ">",
                        "<",
                        ">=",
                        "<=",
                        "in",
                        "not in",
                        "like",
                        "not like",
                        "between",
                        "is",
                    )
                ):
                    out.append((k, v[0], v[1]))
                else:
                    out.append((k, "=", v))
            return out
        if isinstance(filters, (list, tuple)):
            if filters and isinstance(filters[0], (list, tuple)):
                res: list[tuple[str, str, Any]] = []
                for f in filters:
                    res.extend(self._iter_filters_one(list(f)))
                return res
            return self._iter_filters_one(list(filters))
        raise OperationalError(f"Unsupported filters {filters!r}")

    def _iter_filters_one(self, f: list[Any]) -> list[tuple[str, str, Any]]:
        if len(f) == 4:
            return [(f[1], f[2], f[3])]
        if len(f) == 3:
            return [(f[0], f[1], f[2])]
        if len(f) == 2:
            return [(f[0], "=", f[1])]
        raise OperationalError(f"Unsupported filter {f!r}")

    def build_where(
        self,
        doctype: str,
        filters: Any = None,
        or_filters: Any = None,
        extra: str | None = None,
    ) -> tuple[str, list[Any]]:
        params: list[Any] = []
        conds: list[str] = []
        for field, op, value in self._iter_filters(filters):
            self.ensure_column(doctype, field)
            conds.append(self._cond(doctype, field, op, value, params))
        ors: list[str] = []
        for field, op, value in self._iter_filters(or_filters):
            self.ensure_column(doctype, field)
            ors.append(self._cond(doctype, field, op, value, params))
        if ors:
            conds.append("(" + " or ".join(ors) + ")")
        if extra:
            conds.append(f"({extra})")
        return (" where " + " and ".join(conds)) if conds else "", params

    # ---- đọc ----
    def get_all(
        self,
        doctype: str,
        filters: Any = None,
        fields: Any = None,
        or_filters: Any = None,
        order_by: str | None = None,
        group_by: str | None = None,
        limit_start: int = 0,
        limit_page_length: int | None = None,
        pluck: str | None = None,
        distinct: bool = False,
        as_list: bool = False,
        extra_conditions: str | None = None,
        for_update: bool = False,
    ) -> list[Any]:
        meta = get_meta(doctype)
        self.ensure_table(doctype)
        if meta.issingle:
            raise OperationalError(f"{doctype} is a Single DocType")
        if pluck:
            fields = [pluck]
        if isinstance(fields, str):
            fields = [f.strip() for f in fields.split(",")] if fields != "*" else ["*"]
        fields = list(fields or ["name"])
        sel: list[str] = []
        for f in fields:
            if f == "*":
                sel.append(f"`tab{doctype}`.*")
                continue
            plain = re.fullmatch(r"`?(\w+)`?", f)
            if plain:
                self.ensure_column(
                    doctype, plain.group(1), meta.coltype(plain.group(1)) or "Data"
                )
                sel.append(f"`tab{doctype}`.`{plain.group(1)}`")
            else:
                sel.append(f)
        where, params = self.build_where(doctype, filters, or_filters, extra_conditions)
        sql = f"select {'distinct ' if distinct else ''}{', '.join(sel)} from `tab{doctype}`{where}"
        if group_by:
            sql += f" group by {group_by}"
        sql += (
            f" order by {order_by}"
            if order_by
            else (
                ""
                if group_by
                else f" order by `tab{doctype}`.`modified` desc, `tab{doctype}`.rowid desc"
            )
        )
        if limit_page_length:
            sql += f" limit {int(limit_page_length)} offset {int(limit_start or 0)}"
        self.begin()
        cur = self.conn.execute(sql, params)
        rows = cur.fetchall()
        names = [d[0] for d in cur.description]
        if pluck:
            return [r[0] for r in rows]
        if as_list:
            return [list(r) for r in rows]
        return [_dict(zip(names, r, strict=False)) for r in rows]

    def get_row(self, doctype: str, name: str) -> _dict | None:
        self.ensure_table(doctype)
        self.begin()
        cur = self.conn.execute(f"select * from `tab{doctype}` where name = ?", [name])
        row = cur.fetchone()
        if row is None:
            return None
        return _dict(zip([d[0] for d in cur.description], row, strict=False))

    def get_value(
        self,
        doctype: str,
        filters: Any = None,
        fieldname: Any = "name",
        ignore: Any = None,
        as_dict: bool = False,
        debug: bool = False,
        order_by: str | None = None,
        cache: bool = False,
        for_update: bool = False,
        *,
        run: bool = True,
        pluck: bool = False,
        distinct: bool = False,
        skip_locked: bool = False,
        wait: bool = True,
    ) -> Any:
        meta = get_meta(doctype)
        if meta.issingle:
            single = self.read_single(doctype)
            if isinstance(fieldname, (list, tuple)):
                return (
                    _dict({f: single.get(f) for f in fieldname})
                    if as_dict
                    else tuple(single.get(f) for f in fieldname)
                )
            return single.get(fieldname)
        multi = isinstance(fieldname, (list, tuple))
        fields = list(fieldname) if multi else [fieldname]
        if (
            isinstance(filters, (list, tuple))
            and filters
            and not isinstance(filters[0], (list, tuple))
            and len(filters) not in (2, 3, 4)
        ):
            filters = None
        rows = self.get_all(
            doctype,
            filters=filters,
            fields=fields,
            order_by=order_by,
            limit_page_length=1,
        )
        if not rows:
            return None
        row = rows[0]
        if as_dict:
            return row
        if multi:
            return tuple(row[_alias(f)] for f in fields)
        return row[_alias(fields[0])]

    def exists(self, doctype: str, dn: Any = None, cache: bool = False) -> str | None:
        meta = get_meta(doctype)
        if meta.issingle:
            return doctype
        if not dn:
            return None
        rows = self.get_all(doctype, filters=dn, fields=["name"], limit_page_length=1)
        return rows[0]["name"] if rows else None

    def count(self, doctype: str, filters: Any = None) -> int:
        self.ensure_table(doctype)
        where, params = self.build_where(doctype, filters)
        self.begin()
        return int(
            self.conn.execute(
                f"select count(*) from `tab{doctype}`{where}", params
            ).fetchone()[0]
        )

    # ---- ghi ----
    def insert_row(self, doctype: str, values: dict[str, Any]) -> None:
        meta = get_meta(doctype)
        self.ensure_table(doctype)
        cols = [c for c in values if c in self._known[doctype]]
        sql = f"insert into `tab{doctype}` ({', '.join(f'`{c}`' for c in cols)}) values ({', '.join('?' * len(cols))})"
        self.begin()
        try:
            self.conn.execute(
                sql,
                [
                    coerce(meta.coltype(c), values[c])
                    if c not in STANDARD_COLUMNS
                    else _std(c, values[c])
                    for c in cols
                ],
            )
        except sqlite3.IntegrityError as e:
            raise DuplicateEntryError(doctype, values.get("name"), str(e)) from e

    def update_row(self, doctype: str, name: str, values: dict[str, Any]) -> None:
        meta = get_meta(doctype)
        self.ensure_table(doctype)
        cols = [c for c in values if c in self._known[doctype] and c != "name"]
        if not cols:
            return
        sql = f"update `tab{doctype}` set {', '.join(f'`{c}` = ?' for c in cols)} where name = ?"
        self.begin()
        self.conn.execute(
            sql,
            [
                coerce(meta.coltype(c), values[c])
                if c not in STANDARD_COLUMNS
                else _std(c, values[c])
                for c in cols
            ]
            + [name],
        )

    def delete_row(self, doctype: str, name: str) -> None:
        self.ensure_table(doctype)
        self.begin()
        self.conn.execute(f"delete from `tab{doctype}` where name = ?", [name])

    def delete(self, doctype: str, filters: Any = None, **_kw: Any) -> None:
        self.ensure_table(doctype)
        where, params = self.build_where(doctype, filters)
        self.begin()
        self.conn.execute(f"delete from `tab{doctype}`{where}", params)

    def set_value(
        self,
        doctype: str,
        dn: Any,
        field: Any,
        val: Any = None,
        modified: Any = None,
        modified_by: str | None = None,
        update_modified: bool = True,
        debug: bool = False,
    ) -> None:
        meta = get_meta(doctype)
        values = dict(field) if isinstance(field, dict) else {field: val}
        if meta.issingle:
            for k, v in values.items():
                self.set_single_value(doctype, k, v)
            return
        for k in values:
            self.ensure_column(doctype, k, meta.coltype(k) or "Data")
        if update_modified:
            values["modified"] = modified or now()
            values["modified_by"] = modified_by or _session_user()
        names: list[str]
        if isinstance(dn, str) or dn is None:
            names = [dn] if dn else []
        else:
            names = [
                r["name"] for r in self.get_all(doctype, filters=dn, fields=["name"])
            ]
        for name in names:
            self.update_row(doctype, name, values)

    # ---- Single DocType ----
    def read_single(self, doctype: str) -> _dict:
        meta = get_meta(doctype)
        self.begin()
        rows = self.conn.execute(
            "select field, value from `tabSingles` where doctype = ?", [doctype]
        ).fetchall()
        stored = {r[0]: r[1] for r in rows}
        out = _dict()
        for f in meta.column_fields():
            raw = stored.get(f.fieldname, f.get("default"))
            out[f.fieldname] = _from_single(f.fieldtype, raw)
        for k, v in stored.items():
            out.setdefault(k, v)
        return out

    def get_single_value(
        self, doctype: str, fieldname: str, cache: bool = False
    ) -> Any:
        return self.read_single(doctype).get(fieldname)

    def set_single_value(
        self,
        doctype: str,
        fieldname: Any,
        value: Any = None,
        *,
        update_modified: bool = True,
        **_kw: Any,
    ) -> None:
        meta = get_meta(doctype)
        values = dict(fieldname) if isinstance(fieldname, dict) else {fieldname: value}
        self.begin()
        for k, v in values.items():
            stored = coerce(meta.coltype(k), v)
            self.conn.execute(
                "insert into `tabSingles` (doctype, field, value) values (?, ?, ?) "
                "on conflict(doctype, field) do update set value = excluded.value",
                [doctype, k, None if stored is None else str(stored)],
            )
        self.value_cache.pop(doctype, None)

    # ---- tiện ích ----
    def table_exists(self, doctype: str) -> bool:
        return bool(self.table_columns(doctype))

    def has_column(self, doctype: str, column: str) -> bool:
        return column in self.table_columns(doctype)

    def close(self) -> None:
        self.conn.close()


def _alias(field: str) -> str:
    m = re.search(r"\s+as\s+(\w+)\s*$", field, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.fullmatch(r"`?(\w+)`?", field)
    return m.group(1) if m else field


def _from_single(fieldtype: str, raw: Any) -> Any:
    if raw is None or raw == "":
        return None if fieldtype not in ("Check",) else 0
    if fieldtype in ("Int", "Check"):
        return cint(raw)
    if fieldtype in ("Float", "Currency", "Percent"):
        return flt(raw)
    if fieldtype == "Date":
        return getdate(raw)
    if fieldtype == "Datetime":
        return get_datetime(raw)
    return raw


def _std(col: str, value: Any) -> Any:
    if col in ("creation", "modified"):
        return coerce("Datetime", value)
    if col in ("docstatus", "idx"):
        return cint(value)
    return value


_session_user_getter: Callable[[], str] = lambda: "Administrator"


def set_session_user_getter(fn: Callable[[], str]) -> None:
    global _session_user_getter
    _session_user_getter = fn


def _session_user() -> str:
    return _session_user_getter()
