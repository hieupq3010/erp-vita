"""Khởi động môi trường dev-live: sys.path, SQLite, shim `frappe`, bảng của mọi DocType Vita."""

from __future__ import annotations

import json
import logging
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_PARENT = ROOT / "backend" / "apps" / "vita_erp"
LOCAL_DIR = Path(os.environ.get("VITA_DEV_LIVE_DIR") or ROOT / ".local")
DB_PATH = LOCAL_DIR / "vita_dev.sqlite"
USERS_FILE = LOCAL_DIR / "dev_users.json"
SESSIONS_FILE = LOCAL_DIR / "sessions.json"
SECRETS_FILE = (
    LOCAL_DIR / "dev_secrets.json"
)  # bí mật mô phỏng, sinh ngẫu nhiên; .local/ bị gitignore
_SECRET_KEYS = (
    "portal_token_secret",
    "zalo_app_secret",
    "zalo_sim_key",
    "webchat_widget_token",
)
WEBCHAT_ORIGINS = "http://127.0.0.1:5210,http://localhost:5210,http://127.0.0.1:8010"


def reset_files() -> None:
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(DB_PATH) + suffix)
        if p.exists():
            p.unlink()
    if SESSIONS_FILE.exists():
        SESSIONS_FILE.unlink()


def dev_secrets() -> dict[str, str]:
    """Bí mật dev-live (token portal, app secret Zalo mô phỏng, widget token webchat): tạo lần đầu, giữ qua lần chạy sau."""
    try:
        have: dict[str, str] = json.loads(SECRETS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = {}
    missing = [k for k in _SECRET_KEYS if not have.get(k)]
    if missing:
        have.update({k: secrets.token_urlsafe(24) for k in missing})
        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        SECRETS_FILE.write_text(json.dumps(have, indent=2), encoding="utf-8")
    return have


def dev_vapid() -> dict[str, object]:
    """Khoá Web Push dev: đọc `.local/vapid_dev.env` (sinh bằng scripts/generate_vapid_keys.py --write-dev).

    Có khoá thì bật push và cho endpoint loopback (cờ dev) để thử với receiver cục bộ; không có thì để trống (push tắt).
    """
    try:
        lines = (LOCAL_DIR / "vapid_dev.env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    env = dict(ln.split("=", 1) for ln in lines if "=" in ln and not ln.startswith("#"))
    if not env.get("VAPID_PUBLIC_KEY") or not env.get("VAPID_PRIVATE_KEY"):
        return {}
    return {
        "vita_push_vapid_public_key": env["VAPID_PUBLIC_KEY"].strip(),
        "vita_push_vapid_private_key": env["VAPID_PRIVATE_KEY"].strip(),
        "vita_push_vapid_subject": env.get("VAPID_SUBJECT", "").strip(),
        "vita_push_allow_local_endpoint": True,
    }


def init(db_path: Path | None = None) -> object:
    """Trả về module frappe (shim) đã gắn DB. Gọi trước mọi import vita_erp."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    for p in (str(ROOT / "scripts"), str(APP_PARENT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    from dev_live import meta, shim  # noqa: PLC0415
    from dev_live.store import Database  # noqa: PLC0415

    database = Database(db_path or DB_PATH)
    frappe = shim.install(database)
    shim.CONF.update(
        {
            **dev_secrets(),
            **dev_vapid(),
            # Zalo mô phỏng (adapter thật thay bằng đường dẫn khác ở site_config production)
            "vita_zalo_miniapp_auth_adapter": "dev_live.zalo_sim.build_adapter",
            "omni_webchat_allowed_origins": WEBCHAT_ORIGINS,
            "vita_retail_otp_echo": True,  # dev-live: trả mã OTP trong phản hồi (không gọi mạng gửi SMS)
            # Webhook ngân hàng dev (khóa thử cục bộ, không phải khóa thật)
            "vita_sepay_api_key": "dev-sepay-key",
            "vita_casso_secret": "dev-casso-secret",
        }
    )
    for name in meta.vita_doctypes():
        database.ensure_table(name)
    for name in meta.STANDARD:
        if not meta.get_meta(name).issingle:
            database.ensure_table(name)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
    )
    return frappe
