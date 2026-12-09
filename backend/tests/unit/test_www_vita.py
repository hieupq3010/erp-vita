"""Hàm thuần chọn entry từ manifest Vite (không cần frappe)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from vita_erp.www._entry import ManifestError, find_manifest_path, load_manifest, resolve_entry

MANIFEST = {
    "index.html": {
        "file": "assets/index-abc.js",
        "isEntry": True,
        "css": ["assets/index-abc.css"],
        "imports": ["_vendor.js"],
    },
    "_vendor.js": {"file": "assets/vendor-1.js", "css": ["assets/vendor-1.css"]},
    "src/lazy.ts": {"file": "assets/lazy.js", "isDynamicEntry": True},
}


def test_resolve_entry_collects_js_and_css():
    r = resolve_entry(MANIFEST)
    assert r["js"] == "assets/index-abc.js"
    assert r["css"] == ["assets/index-abc.css", "assets/vendor-1.css"]


def test_resolve_entry_without_css():
    r = resolve_entry({"index.html": {"file": "a.js", "isEntry": True}})
    assert r == {"js": "a.js", "css": []}


def test_resolve_entry_cyclic_imports_terminate():
    m = {
        "index.html": {"file": "a.js", "isEntry": True, "imports": ["x"]},
        "x": {"file": "x.js", "css": ["x.css"], "imports": ["index.html"]},
    }
    assert resolve_entry(m)["css"] == ["x.css"]


def test_resolve_entry_prefers_index_html():
    m = {"a.ts": {"file": "a.js", "isEntry": True}, "index.html": {"file": "i.js", "isEntry": True}}
    assert resolve_entry(m)["js"] == "i.js"


@pytest.mark.parametrize("bad", [{}, {"a": {"file": "a.js"}}, {"index.html": {"isEntry": True}}])
def test_resolve_entry_rejects_bad_manifest(bad):
    with pytest.raises(ManifestError):
        resolve_entry(bad)


def test_load_manifest_missing_returns_none(tmp_path: Path):
    assert load_manifest(tmp_path) is None
    assert find_manifest_path(tmp_path) is None


@pytest.mark.parametrize("rel", [".vite/manifest.json", "manifest.json"])
def test_load_manifest_supports_both_locations(tmp_path: Path, rel: str):
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(MANIFEST), encoding="utf-8")
    assert resolve_entry(load_manifest(tmp_path) or {})["js"] == "assets/index-abc.js"


def test_load_manifest_corrupt_raises(tmp_path: Path):
    (tmp_path / "manifest.json").write_text("{nope", encoding="utf-8")
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


def test_resolve_entry_falls_back_to_style_css_when_css_not_split():
    m = {
        "index.html": {"file": "a.js", "isEntry": True},
        "style.css": {"file": "assets/style-1.css"},
    }
    assert resolve_entry(m) == {"js": "a.js", "css": ["assets/style-1.css"]}
