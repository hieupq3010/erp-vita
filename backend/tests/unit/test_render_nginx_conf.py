from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[3] / "scripts" / "render_nginx_conf.py"
_spec = importlib.util.spec_from_file_location("render_nginx_conf", _PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

TPL = mod.TEMPLATE.read_text(encoding="utf-8")


def test_no_placeholder_left() -> None:
    out = mod.render(TPL, 10)
    assert not re.search(r"__[A-Z_]+__", out.replace("# ", "#").split("upstream vita_stable")[1])
    assert "10% vita_canary;" in out
    assert "server 127.0.0.1:8001;" in out
    assert "server_name vita.example.test;" in out


def test_zero_percent_drops_canary_line() -> None:
    out = mod.render(TPL, 0)
    assert "vita_canary;" not in out
    assert "* vita_stable;" in out


@pytest.mark.parametrize("bad", ["a b", "x;y", "h/p", ""])
def test_unsafe_value_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        mod.render(TPL, 5, stable=bad)


@pytest.mark.parametrize("pct", [-1, 101])
def test_percent_range(pct: int) -> None:
    with pytest.raises(ValueError):
        mod.render(TPL, pct)


def test_cli_writes_files(tmp_path: Path) -> None:
    assert mod.main(["--out-dir", str(tmp_path), "--percent", "25"]) == 0
    main_conf = (tmp_path / "nginx.conf").read_text(encoding="utf-8")
    assert "events" in main_conf and "vita-canary.conf" in main_conf
    assert "25% vita_canary;" in (tmp_path / "vita-canary.conf").read_text(encoding="utf-8")
    assert mod.main(["--out-dir", str(tmp_path), "--stable", "bad host"]) == 2
