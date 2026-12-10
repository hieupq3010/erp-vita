"""Cổng kiểm chứng phần PARITY (12 module). Chạy: python scripts/parity_eval.py

Chạy thật từng bước bằng subprocess, ghi reports/parity_eval_summary.json với exit code và số
passed/failed đọc từ junitxml/JSON (không tin tóm tắt của wrapper). `ok` chỉ true khi MỌI bước đã
chạy có exit code 0. Frontend (tsc/vitest/playwright) do bước riêng ghi
reports/parity_frontend_result.json: nếu có thì được gộp vào, nếu chưa có thì `frontend` = NOT_RUN
và `complete` = false (ok vẫn chỉ xét các bước đã chạy).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import sysconfig
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
REPORTS = ROOT / "reports"
PY = sys.executable
PARITY_MODULES = (
    "crm", "omnichannel", "portal_miniapp", "treasury", "einvoice", "accounting_reports",
    "inventory_ops", "tender_kanban", "hrm_comp", "projects", "collab", "ai_copilot",
)  # fmt: skip
MOD_ROOT = "apps/vita_erp/vita_erp/modules"
RUFF_TARGETS = [
    *(f"{MOD_ROOT}/{m}" for m in PARITY_MODULES),
    "apps/vita_erp/vita_erp/vita_core/parity_registry.py",
    "tests/parity",
]
JUNIT = REPORTS / "parity_pytest_junit.xml"


def _run(
    cmd: list[str], cwd: Path, env: dict[str, str] | None = None
) -> tuple[int, str, float]:
    import os

    t = time.time()
    p = subprocess.run(  # noqa: S603
        cmd, cwd=cwd, capture_output=True, text=True, errors="replace", check=False,
        env={**os.environ, **(env or {})},
    )  # fmt: skip
    return p.returncode, p.stdout + p.stderr, round(time.time() - t, 1)


def _step(name: str, code: int, secs: float, **extra: Any) -> dict[str, Any]:
    return {"name": name, "exit_code": code, "seconds": secs, **extra}


def step_ruff() -> dict[str, Any]:
    code, out, secs = _run(
        [PY, "-m", "ruff", "check", "--output-format=concise", *RUFF_TARGETS], BACKEND
    )
    m = re.search(r"Found (\d+) errors?", out)
    return _step(
        "ruff (parity paths)", code, secs, violations=int(m.group(1)) if m else 0
    )


def step_pyright() -> dict[str, Any]:
    code, out, secs = _run([PY, "-m", "pyright", "--outputjson"], BACKEND)
    try:
        s = json.loads(out[out.index("{") :])["summary"]
        extra = {
            "errors": s["errorCount"],
            "warnings": s["warningCount"],
            "files": s["filesAnalyzed"],
        }
    except (ValueError, KeyError):
        extra = {"errors": None, "note": out[-200:]}
    return _step("pyright (strict, project config)", code, secs, **extra)


def step_importlinter() -> dict[str, Any]:
    found = shutil.which("lint-imports") or shutil.which(
        "lint-imports", path=sysconfig.get_path("scripts")
    )
    if not found:
        return _step(
            "import-linter parity",
            127,
            0.0,
            kept=None,
            broken=None,
            note="lint-imports missing",
        )
    base = [found]
    code, out, secs = _run(
        [*base, "--config", ".importlinter.parity"], BACKEND,
        {"PYTHONPATH": str(BACKEND / "apps" / "vita_erp")},
    )  # fmt: skip
    m = re.search(r"Contracts: (\d+) kept, (\d+) broken", out)
    kept, broken = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    return _step("import-linter parity", code, secs, kept=kept, broken=broken)


def step_z3() -> dict[str, Any]:
    code, out, secs = _run([PY, "formal/z3_parity_verify.py"], ROOT)
    m = re.search(r"(\d+)/(\d+) proved", out)
    proved, total = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    return _step("z3 parity proofs", code, secs, proved=proved, total=total)


def step_pytest() -> dict[str, Any]:
    REPORTS.mkdir(exist_ok=True)
    JUNIT.unlink(missing_ok=True)
    snippet = (
        "import pytest,sys; sys.exit(pytest.main(['tests/parity','-q','--tb=short',"
        f"'-p','no:cacheprovider','--junitxml={JUNIT.as_posix()}']))"
    )
    code, out, secs = _run([PY, "-c", snippet], BACKEND)
    extra: dict[str, Any] = {"passed": None, "failed": None}
    try:
        suite = ET.parse(JUNIT).getroot()
        suite = suite if suite.tag == "testsuite" else suite[0]
        tests, fails, errs, skips = (
            int(suite.get(k, 0)) for k in ("tests", "failures", "errors", "skipped")
        )
        extra = {"passed": tests - fails - errs - skips, "failed": fails + errs, "skipped": skips,
                 "total": tests}  # fmt: skip
    except (OSError, ET.ParseError, IndexError):
        extra["note"] = out[-300:]
    return _step("pytest backend/tests/parity", code, secs, **extra)


def read_frontend() -> dict[str, Any]:
    f = REPORTS / "parity_frontend_result.json"
    if not f.exists():
        return {"status": "NOT_RUN"}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return {"status": "INVALID", "exit_code": 1}
    code = data.get("exit_code")
    if code is None:
        code = 0 if data.get("ok") else 1
    return {"status": "PASS" if code == 0 else "FAIL", "exit_code": code, **data}


def main() -> int:
    steps = [step_ruff(), step_pyright(), step_importlinter(), step_z3(), step_pytest()]
    frontend = read_frontend()
    codes = [s["exit_code"] for s in steps]
    if frontend["status"] != "NOT_RUN":
        codes.append(int(frontend["exit_code"]))
    ok = all(c == 0 for c in codes)
    summary = {
        "ok": ok,
        "complete": frontend["status"] != "NOT_RUN",
        "steps": steps,
        "frontend": frontend,
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "parity_eval_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    for s in steps:
        print(f"{'PASS' if s['exit_code'] == 0 else 'FAIL'}  {s['name']}  exit={s['exit_code']}  "
              f"{ {k: v for k, v in s.items() if k not in ('name', 'exit_code', 'seconds')} }")  # fmt: skip
    print(f"frontend: {frontend['status']}")
    print(f"ok={ok} complete={summary['complete']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
