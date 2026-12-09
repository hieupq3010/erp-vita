"""Khởi động môi trường dev-live: sys.path, SQLite, shim `frappe`, bảng của mọi DocType Vita."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_PARENT = ROOT / "backend" / "apps" / "vita_erp"
LOCAL_DIR = Path(os.environ.get("VITA_DEV_LIVE_DIR") or ROOT / ".local")
DB_PATH = LOCAL_DIR / "vita_dev.sqlite"
USERS_FILE = LOCAL_DIR / "dev_users.json"
SESSIONS_FILE = LOCAL_DIR / "sessions.json"


def reset_files() -> None:
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(DB_PATH) + suffix)
        if p.exists():
            p.unlink()
    if SESSIONS_FILE.exists():
        SESSIONS_FILE.unlink()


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
    for name in meta.vita_doctypes():
        database.ensure_table(name)
    for name in meta.STANDARD:
        if not meta.get_meta(name).issingle:
            database.ensure_table(name)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    from dev_live import ports as dev_ports  # noqa: PLC0415

    dev_ports.install_stock_port()
    return frappe
