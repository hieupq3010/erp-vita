"""Giả lập Zalo Open API cho dev-live (KHÔNG dùng ở production): adapter xác minh token Zalo mô phỏng.

"Zalo" ở đây là mã giả lập có chữ ký HMAC bằng khoá mô phỏng (`zalo_sim_key`, sinh ngẫu nhiên vào
`.local/dev_secrets.json`). Luồng giống thật: máy chủ tự tính `appsecret_proof` = HMAC-SHA256(app_secret,
access_token) rồi "Zalo" đối chiếu proof + chữ ký token + hạn dùng. Adapter thật (HTTP tới graph.zalo.me)
sẽ thay bằng cách đổi `vita_zalo_miniapp_auth_adapter` trong site_config.

- `access token mô phỏng`: `zsim.<payload b64url {"id","name","exp"}>.<chữ ký>`
- `oauth code mô phỏng`: `zcode.<payload {"id","exp","cc"}>.<chữ ký>`, `cc` = b64url(SHA256(code_verifier)) (PKCE S256)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(sim_key: str, prefix: str, payload: dict[str, Any]) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    mac = _b64(
        hmac.new(sim_key.encode(), f"{prefix}.{body}".encode(), hashlib.sha256).digest()
    )
    return f"{prefix}.{body}.{mac}"


def pkce_challenge(code_verifier: str) -> str:
    return _b64(hashlib.sha256(code_verifier.encode()).digest())


def mint_access_token(
    sim_key: str,
    zalo_id: str,
    *,
    name: str = "",
    ttl: int = 600,
    now: int | None = None,
) -> str:
    exp = int(now if now is not None else time.time()) + ttl
    return _sign(sim_key, "zsim", {"id": zalo_id, "name": name, "exp": exp})


def mint_oauth_code(
    sim_key: str,
    zalo_id: str,
    code_verifier: str,
    *,
    ttl: int = 300,
    now: int | None = None,
) -> str:
    exp = int(now if now is not None else time.time()) + ttl
    return _sign(
        sim_key,
        "zcode",
        {"id": zalo_id, "exp": exp, "cc": pkce_challenge(code_verifier)},
    )


def _open(sim_key: str, prefix: str, token: str) -> dict[str, Any] | None:
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != prefix:
        return None
    mac = _b64(
        hmac.new(
            sim_key.encode(), f"{prefix}.{parts[1]}".encode(), hashlib.sha256
        ).digest()
    )
    if not hmac.compare_digest(mac.encode(), parts[2].encode()):
        return None
    try:
        data = json.loads(_unb64(parts[1]))
    except ValueError:
        return None
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("exp"), int)
        or data["exp"] <= time.time()
    ):
        return None
    return data


class SimulatedZaloAdapter:
    """Cài đặt Port `ZaloMiniAppAuthAdapter` chống lại "Zalo" mô phỏng; không có app_secret/khoá mô phỏng thì đóng."""

    def __init__(self, app_id: str, app_secret: str, sim_key: str) -> None:
        self._app_id, self._app_secret, self._sim_key = app_id, app_secret, sim_key

    def _platform_accepts(self, access_token: str, proof: str) -> bool:
        """Phía "Zalo": proof gửi kèm phải bằng HMAC-SHA256(app_secret của ứng dụng, access_token)."""
        expected = hmac.new(
            self._app_secret.encode(), access_token.encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected.encode(), proof.encode())

    def _require_configured(self) -> None:
        from vita_erp.modules.portal_miniapp.domain.errors import (
            ZaloAuthUnavailableError,
        )  # noqa: PLC0415

        if not self._app_secret or not self._sim_key:
            raise ZaloAuthUnavailableError("Zalo mô phỏng chưa cấu hình")

    def _identity(self, data: dict[str, Any]) -> Any:
        from vita_erp.modules.portal_miniapp.domain.zalo_auth import ZaloIdentity  # noqa: PLC0415

        return ZaloIdentity(
            zalo_id=str(data.get("id", "")), name=str(data.get("name", ""))
        )

    def verify_access_token(self, access_token: str) -> Any:
        self._require_configured()
        from vita_erp.modules.portal_miniapp.domain import gateway as gw  # noqa: PLC0415

        proof = gw.appsecret_proof(
            self._app_secret, access_token
        )  # máy chủ tự tính, client không gửi
        data = _open(self._sim_key, "zsim", access_token)
        if data is None or not self._platform_accepts(access_token, proof):
            return None
        return self._identity(data)

    def exchange_oauth_code(self, code: str, code_verifier: str) -> Any:
        self._require_configured()
        data = _open(self._sim_key, "zcode", code)
        if data is None or not hmac.compare_digest(
            str(data.get("cc", "")).encode(), pkce_challenge(code_verifier).encode()
        ):
            return None
        return self._identity(data)


def build_adapter(*, app_id: str, app_secret: str) -> SimulatedZaloAdapter:
    from .shim import CONF  # noqa: PLC0415

    return SimulatedZaloAdapter(app_id, app_secret, str(CONF.get("zalo_sim_key") or ""))
