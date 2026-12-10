"""Sinh cặp khoá VAPID (ECDSA P-256) cho Web Push của Vita ERP.

    python scripts/generate_vapid_keys.py --write-dev          # ghi .local/vapid_dev.env (dev-live đọc)
    python scripts/generate_vapid_keys.py --subject mailto:it@congty.vn   # in cặp khoá để đặt vào site_config

Định dạng (chuẩn Web Push / RFC 8292):
  VAPID_PUBLIC_KEY   điểm không nén 65 byte (0x04 || X || Y), base64url không đệm: đưa cho `applicationServerKey`.
  VAPID_PRIVATE_KEY  số vô hướng 32 byte, base64url không đệm: pywebpush/py-vapid nhận trực tiếp.
  VAPID_SUBJECT      mailto: hoặc https: liên hệ quản trị, dịch vụ đẩy dùng khi cần báo lỗi.

Khoá riêng là bí mật: không commit, không dán vào chat/ticket. `--write-dev` không in khoá ra màn hình.
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).resolve().parents[1]
DEV_FILE = ROOT / ".local" / "vapid_dev.env"
DEFAULT_SUBJECT = "mailto:dev@vita.example"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def generate_keypair() -> tuple[str, str]:
    """(public, private) base64url: public là điểm không nén 65 byte, private là số 32 byte."""
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    private = key.private_numbers().private_value.to_bytes(32, "big")
    return _b64url(public), _b64url(private)


def valid_subject(subject: str) -> bool:
    return subject.startswith(("mailto:", "https://")) and len(subject) > 9


def env_text(public: str, private: str, subject: str) -> str:
    return f"VAPID_PUBLIC_KEY={public}\nVAPID_PRIVATE_KEY={private}\nVAPID_SUBJECT={subject}\n"


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _git_ignored(path: Path) -> bool:
    gi = ROOT / ".gitignore"
    if not gi.exists():
        return False
    lines = {ln.strip() for ln in gi.read_text(encoding="utf-8").splitlines()}
    return ".local/" in lines or ".local" in lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sinh cặp khoá VAPID cho Web Push")
    ap.add_argument(
        "--subject", default=DEFAULT_SUBJECT, help="mailto:... hoặc https://..."
    )
    ap.add_argument(
        "--write-dev", action="store_true", help=f"ghi vào {DEV_FILE.relative_to(ROOT)}"
    )
    ap.add_argument(
        "--force",
        action="store_true",
        help="ghi đè file dev đã có (khoá cũ mất hiệu lực)",
    )
    ns = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # console Windows mặc định cp1252
    if not valid_subject(ns.subject):
        print("--subject phải là mailto:<email> hoặc https://<url>", file=sys.stderr)
        return 2
    public, private = generate_keypair()

    if ns.write_dev:
        if not _git_ignored(DEV_FILE):
            print(
                ".gitignore chưa có `.local/`: từ chối ghi khoá riêng.", file=sys.stderr
            )
            return 3
        if DEV_FILE.exists() and not ns.force:
            print(
                f"{DEV_FILE.relative_to(ROOT)} đã có, giữ nguyên (thêm --force để sinh lại)."
            )
            return 0
        _write_private(DEV_FILE, env_text(public, private, ns.subject))
        print(
            f"Đã ghi {DEV_FILE.relative_to(ROOT)} (khoá riêng không in ra). dev-live tự đọc file này khi khởi động."
        )
        return 0

    print(env_text(public, private, ns.subject), end="")
    print(
        "\n# Đưa vào site_config.json của site production (khoá riêng chỉ ở đây hoặc biến môi trường):\n"
        '#   "vita_push_vapid_public_key":  <VAPID_PUBLIC_KEY>,\n'
        '#   "vita_push_vapid_private_key": <VAPID_PRIVATE_KEY>,\n'
        '#   "vita_push_vapid_subject":     <VAPID_SUBJECT>\n'
        "# hoặc bench set-config -g vita_push_vapid_private_key <...> (rồi khởi động lại worker).\n"
        "# Khoá công khai cũng đặt được ở Vita ERP Settings. KHÔNG đặt khoá riêng vào DB/Git.\n"
        "# Đổi khoá = mọi thiết bị đã đăng ký phải bật lại thông báo (khoá cũ bị dịch vụ đẩy từ chối).",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
