"""Render deploy/canary/nginx-canary.conf.tpl (cùng quy tắc với render_nginx trong deploy/canary/lib.sh).

Dùng trong CI để chạy `nginx -t` thật. Chỉ thư viện chuẩn.
  python scripts/render_nginx_conf.py --out-dir /tmp/ngx --percent 10
Ghi <out-dir>/vita-canary.conf (mẫu đã render) và <out-dir>/nginx.conf (bọc events/http + include),
dùng với: nginx -t -p <out-dir> -c <out-dir>/nginx.conf
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TEMPLATE = (
    Path(__file__).resolve().parent.parent
    / "deploy"
    / "canary"
    / "nginx-canary.conf.tpl"
)
_SAFE = re.compile(r"^[A-Za-z0-9._:-]+$")


def render(
    template: str,
    percent: int,
    stable: str = "127.0.0.1:8000",
    canary: str = "127.0.0.1:8001",
    server_name: str = "vita.example.test",
) -> str:
    """Thay các dấu __X__; ở 0% bỏ dòng canary (split_clients không nhận 0%)."""
    for name, value in (
        ("stable", stable),
        ("canary", canary),
        ("server_name", server_name),
    ):
        if not _SAFE.fullmatch(value):
            raise ValueError(f"Giá trị nginx {name} không hợp lệ: {value!r}")
    if not 0 <= percent <= 100:
        raise ValueError(f"Phần trăm canary {percent} không hợp lệ")
    lines = template.splitlines(keepends=True)
    if percent == 0:
        lines = [ln for ln in lines if "__PERCENT__%" not in ln]
    out = "".join(lines)
    for key, val in (
        ("__PERCENT__", str(percent)),
        ("__STABLE_UPSTREAM__", stable),
        ("__CANARY_UPSTREAM__", canary),
        ("__SERVER_NAME__", server_name),
    ):
        out = out.replace(key, val)
    return out


def wrap_main_conf(include_path: str) -> str:
    """nginx.conf tối thiểu để `nginx -t` chạy được trên mẫu cấp http."""
    return (
        "worker_processes 1;\n"
        "pid nginx.pid;\n"
        "error_log error.log;\n"
        "events { worker_connections 16; }\n"
        "http {\n"
        "    access_log off;\n"
        "    client_body_temp_path tmp/body;\n"
        "    proxy_temp_path tmp/proxy;\n"
        "    fastcgi_temp_path tmp/fastcgi;\n"
        "    uwsgi_temp_path tmp/uwsgi;\n"
        "    scgi_temp_path tmp/scgi;\n"
        f"    include {include_path};\n"
        "}\n"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--percent", type=int, default=10)
    ap.add_argument("--stable", default="127.0.0.1:8000")
    ap.add_argument("--canary", default="127.0.0.1:8001")
    ap.add_argument("--server-name", default="vita.example.test")
    ap.add_argument("--template", type=Path, default=TEMPLATE)
    args = ap.parse_args(argv)
    try:
        text = render(
            args.template.read_text(encoding="utf-8"),
            args.percent,
            args.stable,
            args.canary,
            args.server_name,
        )
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    out = args.out_dir.resolve()
    (out / "tmp").mkdir(parents=True, exist_ok=True)
    (out / "vita-canary.conf").write_text(text, encoding="utf-8")
    (out / "nginx.conf").write_text(
        wrap_main_conf(str(out / "vita-canary.conf")), encoding="utf-8"
    )
    print(f"Đã ghi {out / 'nginx.conf'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
