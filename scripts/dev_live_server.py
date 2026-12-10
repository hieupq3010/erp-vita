"""Máy chủ dev local chạy mã THẬT của vita_erp trên shim `frappe` + SQLite (không bench/docker).

    .venv\\Scripts\\python.exe scripts/dev_live_server.py [--port 8000] [--reset] [--seed]

Xem scripts/dev_live/README.md. Không chứa nghiệp vụ: chỉ shim, bộ định tuyến HTTP và dữ liệu mẫu.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dev_live import boot  # noqa: E402


def _migrate(frappe: object) -> None:
    """Như `bench migrate` (post_model_sync): vá idempotent cho DB dev tạo trước khi có action mới."""
    from vita_erp.patches import grant_comment_action  # noqa: PLC0415

    frappe.set_user("Administrator")  # type: ignore[attr-defined]
    grant_comment_action.execute()
    frappe.db.commit()  # type: ignore[attr-defined]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Vita ERP dev-live server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument(
        "--reset", action="store_true", help="xoá DB SQLite + phiên rồi seed lại"
    )
    ap.add_argument(
        "--seed", action="store_true", help="chỉ seed (idempotent) rồi thoát"
    )
    ap.add_argument(
        "--no-seed", action="store_true", help="không seed tự động khi DB trống"
    )
    ns = ap.parse_args(argv)

    if ns.reset:
        boot.reset_files()
    frappe = boot.init()
    from dev_live import seed, server  # noqa: PLC0415

    empty = frappe.db.count("User") == 0  # type: ignore[attr-defined]
    if ns.seed or (empty and not ns.no_seed):
        seed.run()
        print(
            "seed xong; người dùng/mật khẩu thử: .local/dev_users.json", file=sys.stderr
        )
    _migrate(frappe)
    if ns.seed:
        return 0
    server.serve(ns.host, ns.port, boot.USERS_FILE, boot.SESSIONS_FILE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
