"""Tìm file vào (entry) của webapp từ manifest do Vite sinh.

Module thuần: không import frappe, để test và script build dùng chung.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Vite 5 ghi .vite/manifest.json, bản cũ ghi manifest.json ở gốc thư mục build.
MANIFEST_CANDIDATES = (".vite/manifest.json", "manifest.json")


class ManifestError(ValueError):
    """Manifest không dùng được (thiếu entry, sai cấu trúc)."""


def find_manifest_path(build_dir: Path) -> Path | None:
    for rel in MANIFEST_CANDIDATES:
        p = build_dir / rel
        if p.is_file():
            return p
    return None


def load_manifest(build_dir: Path) -> dict[str, Any] | None:
    """Đọc manifest; trả None nếu chưa build. Ném ManifestError nếu file hỏng."""
    p = find_manifest_path(build_dir)
    if p is None:
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"manifest không đọc được: {p}") from exc
    if not isinstance(data, dict):
        raise ManifestError("manifest phải là object JSON")
    return data


def _collect_css(manifest: dict[str, Any], key: str, seen: set[str], out: list[str]) -> None:
    if key in seen:
        return
    seen.add(key)
    chunk = manifest.get(key)
    if not isinstance(chunk, dict):
        return
    for css in chunk.get("css", []) or []:
        if css not in out:
            out.append(css)
    for dep in chunk.get("imports", []) or []:
        _collect_css(manifest, dep, seen, out)


def resolve_entry(manifest: dict[str, Any]) -> dict[str, Any]:
    """Trả {"js": str, "css": list[str]} cho chunk có isEntry (ưu tiên index.html)."""
    entries = [k for k, v in manifest.items() if isinstance(v, dict) and v.get("isEntry")]
    if not entries:
        raise ManifestError("manifest không có chunk isEntry")
    key = "index.html" if "index.html" in entries else sorted(entries)[0]
    js = manifest[key].get("file")
    if not isinstance(js, str) or not js:
        raise ManifestError(f"chunk {key} thiếu trường file")
    css: list[str] = []
    _collect_css(manifest, key, set(), css)
    # Khi tắt cssCodeSplit, Vite gom CSS vào khoá "style.css" riêng thay vì gắn vào chunk entry.
    extra = manifest.get("style.css")
    if not css and isinstance(extra, dict) and isinstance(extra.get("file"), str):
        css.append(extra["file"])
    return {"js": js, "css": css}
