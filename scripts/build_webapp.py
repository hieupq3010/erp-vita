"""Build webapp Vita (Vue) vào public/vita của app Frappe, có kiểm tra manifest. Chạy được trên Windows và Linux.

Dùng: python scripts/build_webapp.py [--no-install]
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
APP = ROOT / "backend" / "apps" / "vita_erp" / "vita_erp"
BUILD_DIR = APP / "public" / "vita"
BASE = "/assets/vita_erp/vita/"


def _load_entry_module():
    """Nạp www/_entry.py theo đường dẫn file để dùng đúng hàm thuần mà server dùng, không cần cài app."""
    path = APP / "www" / "_entry.py"
    spec = importlib.util.spec_from_file_location("vita_www_entry", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"không nạp được {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _run(cmd: list[str], env: dict[str, str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=FRONTEND, env=env, check=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-install", action="store_true", help="bỏ qua npm ci")
    args = ap.parse_args(argv)
    for stream in (
        sys.stdout,
        sys.stderr,
    ):  # console Windows mặc định cp1252 không in được tiếng Việt
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    npm = shutil.which("npm")
    if npm is None:
        print("LỖI: không tìm thấy npm trong PATH", file=sys.stderr)
        return 2
    env = {**os.environ, "VITA_BASE": BASE}
    env.pop("VITE_MOCK", None)  # bản build thật không được bật mock

    try:
        if not args.no_install:
            _run([npm, "ci"], env)
        _run([npm, "run", "build"], env)
    except subprocess.CalledProcessError as exc:
        print(f"LỖI: lệnh thất bại (exit {exc.returncode})", file=sys.stderr)
        return exc.returncode or 1

    entry_mod = _load_entry_module()
    try:
        manifest = entry_mod.load_manifest(BUILD_DIR)
        if manifest is None:
            print(f"LỖI: không thấy manifest.json trong {BUILD_DIR}", file=sys.stderr)
            return 1
        entry = entry_mod.resolve_entry(manifest)
    except entry_mod.ManifestError as exc:
        print(f"LỖI: {exc}", file=sys.stderr)
        return 1

    missing = [f for f in [entry["js"], *entry["css"]] if not (BUILD_DIR / f).is_file()]
    if missing:
        print(f"LỖI: manifest trỏ tới file không tồn tại: {missing}", file=sys.stderr)
        return 1

    total = sum(f.stat().st_size for f in BUILD_DIR.rglob("*") if f.is_file())
    print(
        f"OK: entry js={entry['js']} css={entry['css']} base={BASE} tổng {total / 1024:.0f} KiB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
