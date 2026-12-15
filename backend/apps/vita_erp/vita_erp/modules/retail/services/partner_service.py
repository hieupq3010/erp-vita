"""CTV/Partner: đăng ký OTP, hồ sơ, duyệt, ví hoa hồng (ORM Frappe; quyết định ở domain.partner)."""

from __future__ import annotations

import hashlib
import importlib
import secrets
import threading
from decimal import Decimal
from typing import Any, Protocol

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import partner as pt
from vita_erp.vita_core.errors import InvalidArgumentError, VitaError
from vita_erp.vita_core.frappe_api import can, check, write_audit

from ._base import MODULE, dec, get_doc, need, now, record_of_doc, scope_of, visible

PARTNER = "Vita Partner"
OTP = "Vita Partner Otp"
ENTRY = "Vita Commission Entry"
OTP_PER_HOUR = 5  # theo số điện thoại
OTP_PER_IP_HOUR = 10  # theo IP (`vita_retail_otp_per_ip_per_hour`)
OTP_GLOBAL_HOUR = 300  # toàn hệ thống (`vita_retail_otp_global_per_hour`)
LOOKUP_PER_IP_HOUR = 60  # `lookup_ref` guest (`vita_retail_lookup_per_ip_per_hour`)
_HOUR = 3600
EDITABLE = (
    "bank_account_no", "bank_name", "bank_account_holder", "tax_id", "pit_request",
    "payout_frequency", "payout_min_custom", "tax_commit_year", "tax_commit_limit", "sale_owner",
)  # fmt: skip


class OtpSender(Protocol):
    """Cổng gửi OTP (SMS/Zalo ZNS). Mặc định không gọi mạng; adapter thật khai ở `vita_retail_otp_sender`."""

    def send(self, mobile: str, code: str) -> None: ...


class NullOtpSender:
    def send(self, mobile: str, code: str) -> None:  # không gửi gì (dev/test hoặc chưa cấu hình)
        return None


def otp_sender() -> OtpSender:
    path = frappe.conf.get("vita_retail_otp_sender")
    if not path:
        return NullOtpSender()
    mod, _, attr = str(path).rpartition(".")
    return getattr(importlib.import_module(mod), attr)()  # type: ignore[no-any-return]


class PartnerExistsError(VitaError):
    code = "ERR_PARTNER_EXISTS"
    http_status = 409


class OtpRejectedError(VitaError):
    code = "ERR_OTP_REJECTED"
    http_status = 422


class OtpRateLimitError(VitaError):
    code = "ERR_OTP_RATE_LIMIT"
    http_status = 429


class OtpNotConfiguredError(VitaError):
    code = "ERR_OTP_NOT_CONFIGURED"
    http_status = 503


_DEV_SALT = "vita-otp-dev"


def _salt() -> str:
    """Muối băm OTP: `vita_retail_otp_salt` hoặc `encryption_key` của site. Thiếu = lỗi 503 (không có muối
    mặc định công khai). Riêng môi trường dev/test đã bật `vita_retail_otp_echo` (mã OTP đã trả thẳng trong
    phản hồi, không có bí mật cần bảo vệ) thì dùng muối dev."""
    salt = frappe.conf.get("vita_retail_otp_salt") or frappe.conf.get("encryption_key")
    if salt:
        return str(salt)
    if frappe.conf.get("vita_retail_otp_echo"):
        return _DEV_SALT
    raise OtpNotConfiguredError(
        "OTP salt is not configured (vita_retail_otp_salt / encryption_key)"
    )


_mem_hits: dict[str, list[float]] = {}
_mem_lock = threading.Lock()


def _client_ip() -> str:
    return str(getattr(frappe.local, "request_ip", "") or "anon")


def _int_conf(key: str, default: int) -> int:
    try:
        v = int(str(frappe.conf.get(key) or "").strip())
    except ValueError:
        return default
    return v if v > 0 else default


def _hit(scope: str, limit: int, window: int = _HOUR) -> bool:
    """Ghi một lượt theo IP người gọi trong cửa sổ trượt `window` giây; True nếu CÒN trong hạn mức.
    Trạng thái ở cache (Redis); cache lỗi -> bản trong tiến trình (vẫn giới hạn, không fail-open)."""
    key = "vita:retail:rl:" + scope + ":" + hashlib.sha256(_client_ip().encode()).hexdigest()[:32]
    t = now().timestamp()
    try:
        raw: Any = frappe.cache().get_value(key)
        stamps = [float(x) for x in raw] if isinstance(raw, list) else []
        stamps = [x for x in stamps if x > t - window]
        if len(stamps) >= limit:
            return False
        frappe.cache().set_value(key, [*stamps, t], expires_in_sec=window)
        return True
    except Exception:
        with _mem_lock:
            stamps = [x for x in _mem_hits.get(key, []) if x > t - window]
            if len(_mem_hits) > 10_000:
                _mem_hits.clear()
            if len(stamps) >= limit:
                _mem_hits[key] = stamps
                return False
            _mem_hits[key] = [*stamps, t]
            return True


def _epoch() -> int:
    return int(now().timestamp())


# ---------------------------------------------------------------- đăng ký (công khai, guest)
def request_otp(mobile: str) -> dict[str, Any]:
    m = pt.normalize_mobile(mobile)
    salt = _salt()  # thiếu cấu hình -> 503 trước khi tốn SMS
    if not _hit("otp-ip", _int_conf("vita_retail_otp_per_ip_per_hour", OTP_PER_IP_HOUR)):
        raise OtpRateLimitError("too many OTP requests from this address, try again later")
    since = now().timestamp() - _HOUR
    issued = len(
        [
            r
            for r in frappe.get_all(OTP, fields=["expires_epoch"], limit_page_length=5000)
            if int(r.expires_epoch or 0) - pt.OTP_TTL_SECONDS >= since
        ]
    )
    if issued >= _int_conf("vita_retail_otp_global_per_hour", OTP_GLOBAL_HOUR):
        raise OtpRateLimitError("OTP service is busy, try again later")
    recent = [
        r
        for r in frappe.get_all(
            OTP, filters={"mobile": m}, fields=["expires_epoch"], limit_page_length=50
        )
        if int(r.expires_epoch or 0) - pt.OTP_TTL_SECONDS >= since
    ]
    if len(recent) >= OTP_PER_HOUR:
        raise OtpRateLimitError("too many OTP requests, try again later")
    code = f"{secrets.randbelow(10**6):06d}"
    frappe.get_doc({
        "doctype": OTP, "mobile": m, "purpose": "register", "code_hash": pt.hash_otp(m, code, salt),
        "expires_epoch": _epoch() + pt.OTP_TTL_SECONDS, "attempts": 0, "used": 0,
    }).insert(ignore_permissions=True)  # fmt: skip
    otp_sender().send(m, code)
    out: dict[str, Any] = {"sent": True, "expires_in": pt.OTP_TTL_SECONDS}
    if frappe.conf.get("vita_retail_otp_echo"):  # chỉ môi trường dev/test, không bật ở production
        out["dev_code"] = code
    return out


def register(
    full_name: str, mobile: str, otp: str, ref: str = "", agreed: bool = False
) -> dict[str, Any]:
    name, m = pt.validate_registration(full_name, mobile, bool(agreed))
    salt = _salt()
    # Khoá dòng OTP (FOR UPDATE): các request song song cho cùng OTP bị tuần tự hoá, không đoán chồng
    # và một OTP không dùng được cho hai đăng ký.
    rows: list[Any] = frappe.db.sql(
        "select name, code_hash, expires_epoch, attempts, used from `tabVita Partner Otp` "
        "where mobile = %s and used = 0 order by creation desc limit 1 for update",
        (m,),
        as_dict=True,
    )
    if not rows:
        raise OtpRejectedError("request an OTP first")
    r = rows[0]
    verdict = pt.otp_verdict(
        stored_hash=r.code_hash or "", now_epoch=_epoch(), expires_epoch=int(r.expires_epoch or 0),
        attempts=int(r.attempts or 0), used=bool(r.used), mobile=m, code=str(otp or ""), salt=salt,
    )  # fmt: skip
    if verdict != "OK":
        if verdict == "MISMATCH":
            # tăng nguyên tử ngay trên DB và COMMIT: ngoại lệ bên dưới sẽ rollback giao dịch của request
            frappe.db.sql(
                "update `tabVita Partner Otp` set attempts = attempts + 1 where name = %s and attempts < %s",
                (r.name, pt.OTP_MAX_ATTEMPTS),
            )
            frappe.db.commit()
        raise OtpRejectedError(f"otp {verdict.lower()}")
    if frappe.db.exists(PARTNER, {"mobile": m}):
        raise PartnerExistsError("mobile already registered")
    referrer = None
    if ref:
        referrer = frappe.db.get_value(
            PARTNER,
            {"referral_code": ref.strip().upper(), "status": pt.ACTIVE},
            ["name", "sale_owner"],
            as_dict=True,
        )
    code = _unique_referral()
    frappe.db.set_value(OTP, r.name, "used", 1)
    doc = frappe.get_doc({
        "doctype": PARTNER, "full_name": name, "mobile": m, "partner_type": pt.CTV, "status": pt.PENDING,
        "referral_code": code, "referred_by": ref.strip().upper() if referrer else "",
        "sale_owner": (referrer.sale_owner if referrer else None), "terms_agreed_at": now(),
        "payout_frequency": pt.FREQ_WEEKLY,
    }).insert(ignore_permissions=True)  # fmt: skip
    return {"name": doc.name, "status": pt.PENDING, "referral_code": code}


def _unique_referral() -> str:
    for _ in range(20):
        c = pt.new_referral_code()
        if not frappe.db.exists(PARTNER, {"referral_code": c}):
            return c
    raise PartnerExistsError("cannot allocate referral code")


def lookup_ref(code: str) -> dict[str, Any]:
    """Công khai: kiểm mã giới thiệu có hiệu lực không (chỉ trả tên hiển thị). Giới hạn tần suất theo IP."""
    if not _hit("lookup-ip", _int_conf("vita_retail_lookup_per_ip_per_hour", LOOKUP_PER_IP_HOUR)):
        raise OtpRateLimitError("too many lookups, try again later")
    row = frappe.db.get_value(
        PARTNER,
        {"referral_code": (code or "").strip().upper(), "status": pt.ACTIVE},
        ["full_name"],
        as_dict=True,
    )
    return {"valid": bool(row), "name": row.full_name if row else ""}


# ---------------------------------------------------------------- quản trị
def _mask(v: str | None) -> str:
    s = v or ""
    return ("*" * max(len(s) - 4, 0) + s[-4:]) if s else ""


def _row(r: Any, full: bool) -> dict[str, Any]:
    d = {k: r.get(k) for k in (
        "name", "full_name", "mobile", "partner_type", "status", "referral_code", "referred_by", "sale_owner",
        "payout_frequency", "payout_min_custom", "tax_id", "pit_request", "tax_commit_year", "tax_commit_limit",
        "bank_name", "bank_account_holder", "terms_agreed_at", "approved_by", "approved_on", "reject_reason", "owner", "modified",
    )}  # fmt: skip
    d["bank_account_no"] = r.get("bank_account_no") if full else _mask(r.get("bank_account_no"))
    return d


def list_partners(status: str = "", search: str = "", limit: int = 200) -> list[dict[str, Any]]:
    check(MODULE, "read")
    flt: dict[str, Any] = {"status": status} if status else {}
    rows = frappe.get_all(
        PARTNER,
        filters=flt,
        fields=["*"],
        order_by="modified desc",
        limit_page_length=min(int(limit), 500),
    )
    needle = search.strip().lower()[:100]
    full = can(MODULE, "approve")
    out = []
    for r in visible(rows):
        if (
            needle
            and needle
            not in f"{r.get('full_name')} {r.get('mobile')} {r.get('referral_code')}".lower()
        ):
            continue
        out.append({**_row(r, full), "balance": str(balance_of(r["name"]))})
    return out


def balance_of(partner: str) -> Decimal:
    rows = frappe.get_all(
        ENTRY,
        filters={"partner": partner, "status": ["in", ["HELD", "PENDING_PAYOUT", "BATCHED"]]},
        fields=["amount"],
        limit_page_length=5000,
    )
    return sum((dec(r.amount) for r in rows), Decimal(0))


def wallet(partner: str) -> dict[str, Any]:
    rows = frappe.get_all(
        ENTRY, filters={"partner": partner}, fields=["name", "posting_date", "role", "amount", "status", "payout_type", "ref_name", "batch", "remarks"],
        order_by="posting_date desc, creation desc", limit_page_length=200,
    )  # fmt: skip
    by: dict[str, Decimal] = {}
    for r in frappe.get_all(
        ENTRY, filters={"partner": partner}, fields=["amount", "status"], limit_page_length=5000
    ):
        by[r.status] = by.get(r.status, Decimal(0)) + dec(r.amount)
    return {
        "held": str(by.get("HELD", 0)), "pending": str(by.get("PENDING_PAYOUT", 0)),
        "batched": str(by.get("BATCHED", 0)), "paid": str(by.get("PAID", 0)),
        "entries": [{**r, "amount": str(dec(r.amount))} for r in rows],
    }  # fmt: skip


def get_partner(name: str) -> dict[str, Any]:
    doc = get_doc(PARTNER, name)
    check(MODULE, "read", record_of_doc(doc))
    return {
        **_row(
            doc.as_dict() if hasattr(doc, "as_dict") else doc,
            can(MODULE, "approve", record_of_doc(doc)),
        ),
        "wallet": wallet(name),
    }


def partner_action(name: str, action: str, reason: str = "") -> dict[str, Any]:
    doc = get_doc(PARTNER, name, lock=True)
    check(MODULE, "approve", record_of_doc(doc))
    if action == "reject" and len(reason.strip()) < 3:
        raise InvalidArgumentError("reason is required to reject")
    to = pt.next_status(doc.status, action)
    doc.status = to
    if action == "approve":
        doc.approved_by, doc.approved_on = frappe.session.user, now()
    if action == "reject":
        doc.reject_reason = reason.strip()[:500]
    doc.save(ignore_permissions=True)
    write_audit(PARTNER, name, action, {"to": to})
    return {"name": name, "status": to}


def update_partner(name: str, fields: dict[str, Any]) -> dict[str, Any]:
    doc = get_doc(PARTNER, name, lock=True)
    check(MODULE, "write", record_of_doc(doc))
    clean: dict[str, Any] = {k: v for k, v in fields.items() if k in EDITABLE}
    if "payout_frequency" in clean and clean["payout_frequency"] not in pt.FREQUENCIES:
        raise InvalidArgumentError("unknown payout_frequency")
    if "sale_owner" in clean:
        check(MODULE, "approve")  # đổi sale phụ trách = quyền duyệt
        if clean["sale_owner"] and not frappe.db.exists("User", clean["sale_owner"]):
            raise InvalidArgumentError("sale_owner not found")
    for k in ("tax_commit_limit", "payout_min_custom"):
        if k in clean and dec(clean[k]) < 0:
            raise InvalidArgumentError(f"{k} must be >= 0")
    for k, v in clean.items():
        doc.set(k, v)
    doc.save(ignore_permissions=True)
    write_audit(PARTNER, name, "update", {"fields": sorted(clean)})
    return {"name": name, "updated": sorted(clean)}


def create_partner(full_name: str, mobile: str, partner_type: str = pt.CTV) -> dict[str, Any]:
    """Nội bộ tạo hồ sơ (đã có điều khoản ngoài hệ thống): vào thẳng PENDING để duyệt."""
    check(MODULE, "create")
    if partner_type not in pt.PARTNER_TYPES:
        raise InvalidArgumentError("unknown partner_type")
    name, m = pt.validate_registration(need(full_name, "full_name"), mobile, True)
    if frappe.db.exists(PARTNER, {"mobile": m}):
        raise PartnerExistsError("mobile already registered")
    doc = frappe.get_doc({
        "doctype": PARTNER, "full_name": name, "mobile": m, "partner_type": partner_type, "status": pt.PENDING,
        "referral_code": _unique_referral(), "sale_owner": frappe.session.user, "payout_frequency": pt.FREQ_WEEKLY,
        "terms_agreed_at": now(), **scope_of(),
    }).insert(ignore_permissions=True)  # fmt: skip
    write_audit(PARTNER, doc.name, "create", {"type": partner_type})
    return {"name": doc.name, "referral_code": doc.referral_code, "status": pt.PENDING}
