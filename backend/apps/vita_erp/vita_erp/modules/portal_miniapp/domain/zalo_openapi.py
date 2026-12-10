"""Zalo Open API cho Mini App: dựng yêu cầu và parse phản hồi (thuần, không I/O/frappe).

Danh tính chỉ lấy từ phản hồi của Zalo (`/me`), tuyệt đối không từ dữ liệu client. Mã lỗi theo tài
liệu Zalo; chưa kiểm chứng với tài khoản Zalo thật.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from typing import Any, Final

from .errors import ZaloAuthUnavailableError
from .zalo_auth import PKCE_VERIFIER_RE, ZaloIdentity

PATH_ME: Final = "/v2.0/me"
PATH_CODE: Final = "/v4/access_token"
ME_FIELDS: Final = "id,name"
# Zalo từ chối chính token/code (không phải lỗi hệ thống): trả None, KHÔNG cấp token.
_REJECT_CODES: Final = frozenset({-216, -124, -14014, -14003, -14004, -14005})


def appsecret_proof(app_secret: str, access_token: str) -> str:
    """HMAC-SHA256(app_secret, access_token) hex, do MÁY CHỦ tính (client không gửi)."""
    return hmac.new(app_secret.encode(), access_token.encode(), hashlib.sha256).hexdigest()


def me_headers(app_secret: str, access_token: str) -> dict[str, str]:
    return {
        "access_token": access_token,
        "appsecret_proof": appsecret_proof(app_secret, access_token),
    }


def code_exchange_form(app_id: str, code: str, code_verifier: str) -> dict[str, str]:
    """Đổi `code` lấy access token (PKCE). Verifier sai định dạng -> ValueError (không gọi mạng)."""
    if not app_id or not code or PKCE_VERIFIER_RE.match(code_verifier) is None:
        raise ValueError("code/verifier không hợp lệ")
    return {
        "code": code,
        "app_id": app_id,
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
    }


def code_exchange_headers(app_secret: str) -> dict[str, str]:
    return {"secret_key": app_secret, "Content-Type": "application/x-www-form-urlencoded"}


def _code(obj: Mapping[str, Any]) -> int:
    try:
        return int(obj.get("error") or 0)
    except (TypeError, ValueError):
        return -1


def parse_me(data: Any) -> ZaloIdentity | None:
    """None nếu Zalo từ chối token; ZaloAuthUnavailableError nếu phản hồi lạ/lỗi hệ thống."""
    if not isinstance(data, dict):
        raise ZaloAuthUnavailableError("Phản hồi Zalo sai định dạng")
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    code = _code(obj)
    if code in _REJECT_CODES:
        return None
    if code != 0:
        raise ZaloAuthUnavailableError(f"Zalo trả lỗi {code}")
    zid = str(obj.get("id") or "")
    if not zid:
        return None
    return ZaloIdentity(zalo_id=zid, name=str(obj.get("name") or "")[:120])


def parse_code_exchange(data: Any) -> str | None:
    """Access token từ phản hồi đổi code; None nếu Zalo từ chối code/verifier."""
    if not isinstance(data, dict):
        raise ZaloAuthUnavailableError("Phản hồi Zalo sai định dạng")
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    code = _code(obj)
    if code in _REJECT_CODES:
        return None
    if code != 0:
        raise ZaloAuthUnavailableError(f"Zalo trả lỗi {code}")
    token = str(obj.get("access_token") or "")
    return token or None
