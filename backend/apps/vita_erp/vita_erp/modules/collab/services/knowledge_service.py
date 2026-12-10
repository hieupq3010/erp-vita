"""Tri thức nội bộ (Vita KB Article): soạn -> gửi duyệt -> duyệt/từ chối -> xuất bản/lưu trữ.

Quyền ở server: đọc/soạn/sửa (`read`/`create`/`write`), duyệt (`approve`, không tự duyệt bài của mình),
xoá (`delete`, chỉ bài chưa xuất bản). Bài chỉ ra cổng công khai khi người duyệt chọn.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import can, check, write_audit

from ..domain import knowledge as kn

MODULE = "mod_collab"
KB = "Vita KB Article"
_FIELDS = [
    "name", "title", "answer", "status", "is_public", "audience", "tags", "category", "slug",
    "owner", "submitted_by", "reviewed_by", "review_note", "published_at", "modified",
]  # fmt: skip


def _row(r: Any, *, body: bool = True) -> dict[str, Any]:
    out = {
        "name": r["name"], "title": r["title"], "status": r.get("status") or kn.DRAFT,
        "category": r.get("category") or "", "tags": r.get("tags") or "", "slug": r.get("slug") or "",
        "is_public": bool(r.get("is_public")), "audience": r.get("audience") or kn.AUDIENCE_INTERNAL,
        "owner": r.get("owner") or "", "submitted_by": r.get("submitted_by") or "",
        "reviewed_by": r.get("reviewed_by") or "", "review_note": r.get("review_note") or "",
        "published_at": r.get("published_at") or "", "modified": str(r.get("modified") or ""),
    }  # fmt: skip
    if body:
        out["answer"] = r.get("answer") or ""
    return out


def _visible(r: Any, me: str, reviewer: bool) -> bool:
    """Bài đã xuất bản ai cũng đọc được; bài khác chỉ tác giả và người duyệt thấy."""
    st = (r.get("status") or kn.DRAFT).lower()
    return st == kn.PUBLISHED or r.get("owner") == me or reviewer


def _load(name: str) -> Any:
    if not frappe.db.exists(KB, name):
        raise NotFoundError("kb article")
    return frappe.get_doc(KB, name)


def list_articles(q: str = "", status: str = "") -> dict[str, Any]:
    check(MODULE, "read")
    me = frappe.session.user
    reviewer = can(MODULE, "approve")
    rows = frappe.get_all(KB, fields=_FIELDS, order_by="modified desc", limit_page_length=1000)
    rows = [r for r in rows if _visible(r, me, reviewer)]
    counts = {s: 0 for s in kn.STATUSES}
    for r in rows:
        counts[(r.get("status") or kn.DRAFT).lower()] = (
            counts.get((r.get("status") or kn.DRAFT).lower(), 0) + 1
        )
    by_name = {r["name"]: r for r in rows}
    arts = [
        kn.Article(r["name"], r["title"], r.get("answer") or "", r.get("tags") or "", r.get("category") or "",
                   (r.get("status") or kn.DRAFT).lower(), r.get("owner") or "")
        for r in rows
    ]  # fmt: skip
    found = kn.search(arts, q, status)
    return {
        "items": [_row(by_name[a.name], body=False) for a in found],
        "counts": counts,
        "can_review": reviewer,
    }


def get_article(name: str) -> dict[str, Any]:
    check(MODULE, "read")
    doc = _load(name)
    r = doc.as_dict()
    if not _visible(r, frappe.session.user, can(MODULE, "approve")):
        raise NotFoundError("kb article")
    return _row(r)


def _taken_slugs(except_name: str = "") -> set[str]:
    rows = frappe.get_all(KB, fields=["name", "slug"], limit_page_length=5000)
    return {r["slug"] for r in rows if r.get("slug") and r["name"] != except_name}


def save_article(
    name: str, title: str, answer: str, category: str = "", tags: str = ""
) -> dict[str, Any]:
    """Tạo (name rỗng) hoặc sửa. Chỉ tác giả hoặc người duyệt được sửa; bài đã xuất bản sửa xong quay về nháp."""
    d = kn.clean_draft(title, answer, category, tags)
    me = frappe.session.user
    if not name:
        check(MODULE, "create")
        doc = frappe.get_doc(
            {
                "doctype": KB, "title": d.title, "answer": d.answer, "category": d.category, "tags": d.tags,
                "status": kn.DRAFT, "is_public": 0, "audience": kn.AUDIENCE_INTERNAL,
                "slug": kn.unique_slug(d.title, _taken_slugs()),
            }
        ).insert(ignore_permissions=True)  # fmt: skip
        write_audit(KB, doc.name, "create")
        return {"name": doc.name, "slug": doc.slug, "status": kn.DRAFT}
    check(MODULE, "write")
    doc = _load(name)
    if doc.owner != me and not can(MODULE, "approve"):
        raise PermissionDeniedError("Chỉ tác giả hoặc người duyệt được sửa bài")
    if doc.status == kn.PENDING:
        raise InvalidArgumentError("Bài đang chờ duyệt, không sửa được")
    doc.title, doc.answer, doc.category, doc.tags = d.title, d.answer, d.category, d.tags
    if doc.status in (
        kn.PUBLISHED,
        kn.ARCHIVED,
    ):  # nội dung mới chưa được duyệt: ra khỏi cổng công khai
        doc.status, doc.is_public, doc.audience = kn.DRAFT, 0, kn.AUDIENCE_INTERNAL
    doc.save(ignore_permissions=True)
    write_audit(KB, name, "update")
    return {"name": name, "slug": doc.slug or "", "status": doc.status}


def _move(name: str, action: str) -> Any:
    doc = _load(name)
    doc.status = kn.next_status(action, (doc.status or kn.DRAFT).lower())
    return doc


def submit_article(name: str) -> dict[str, Any]:
    check(MODULE, "submit")
    doc = _load(name)
    if doc.owner != frappe.session.user:
        raise PermissionDeniedError("Chỉ tác giả được gửi duyệt")
    doc = _move(name, "submit")
    doc.submitted_by, doc.review_note = frappe.session.user, ""
    doc.save(ignore_permissions=True)
    write_audit(KB, name, "submit")
    return {"name": name, "status": doc.status}


def review_article(
    name: str, decision: str, note: str = "", make_public: bool = False
) -> dict[str, Any]:
    """Duyệt (`approve`) hoặc từ chối (`reject`, cần lý do). Người soạn/gửi duyệt không tự duyệt."""
    if decision not in ("approve", "reject"):
        raise InvalidArgumentError("decision phải là approve hoặc reject")
    check(MODULE, "approve")
    me = frappe.session.user
    pre = _load(name)
    kn.require_independent_reviewer(me, pre.submitted_by or "", pre.owner or "")
    doc = _move(name, decision)
    doc.reviewed_by = me
    if decision == "reject":
        doc.review_note = kn.require_reject_note(note)
        doc.is_public, doc.audience = 0, kn.AUDIENCE_INTERNAL
    else:
        doc.review_note = (note or "").strip()[:500]
        doc.is_public, doc.audience = kn.publish_flags(make_public)
        doc.published_at = datetime.now().isoformat(timespec="seconds")
    doc.save(ignore_permissions=True)
    write_audit(KB, name, decision, {"public": bool(doc.is_public)})
    return {"name": name, "status": doc.status, "is_public": bool(doc.is_public)}


def archive_article(name: str, restore: bool = False) -> dict[str, Any]:
    check(MODULE, "approve")
    doc = _move(name, "restore" if restore else "archive")
    doc.is_public, doc.audience = 0, kn.AUDIENCE_INTERNAL
    doc.save(ignore_permissions=True)
    write_audit(KB, name, "restore" if restore else "archive")
    return {"name": name, "status": doc.status}


def delete_article(name: str) -> dict[str, Any]:
    check(MODULE, "delete")
    doc = _load(name)
    if (doc.status or kn.DRAFT).lower() == kn.PUBLISHED:
        raise InvalidArgumentError("Bài đã xuất bản: hãy lưu trữ thay vì xoá")
    if doc.owner != frappe.session.user and not can(MODULE, "approve"):
        raise PermissionDeniedError("Chỉ tác giả hoặc người duyệt được xoá bài")
    write_audit(KB, name, "delete")
    frappe.delete_doc(KB, name, ignore_permissions=True)
    return {"name": name, "deleted": True}
