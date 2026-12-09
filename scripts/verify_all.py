"""Cổng kiểm chứng duy nhất. Chạy: python scripts/verify_all.py [--skip-mutation] [--keep-going]

6 cổng tuần tự, fail-fast. Ghi reports/eval_summary.json. Cổng không chạy được trên máy này
được ghi là SKIPPED (kèm lý do) - KHÔNG BAO GIỜ tính là PASS.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
PY = sys.executable
VENV_SCRIPTS = Path(PY).parent
NPX = shutil.which("npx") or "npx"
NPM = shutil.which("npm") or "npm"


@dataclass
class Step:
    name: str
    exit_code: int
    seconds: float
    detail: str = ""


@dataclass
class Gate:
    name: str
    status: str = "PASS"  # PASS | FAIL | SKIPPED
    steps: list[Step] = field(default_factory=list)
    note: str = ""


def run(cmd: list[str], cwd: Path, env_extra: dict[str, str] | None = None) -> Step:
    import os

    env = {**os.environ, **(env_extra or {})}
    t = time.time()
    p = subprocess.run(  # noqa: S603
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
        errors="replace",
        check=False,
    )
    out = (p.stdout + p.stderr).strip().splitlines()
    tail = " | ".join(line.strip() for line in out[-3:] if line.strip())
    return Step(" ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd)), p.returncode,
                round(time.time() - t, 1), tail[:300])  # fmt: skip


def gate_static() -> Gate:
    g = Gate("1_static_and_boundary_lint")
    bin_ = lambda n: str(VENV_SCRIPTS / n)  # noqa: E731
    be_env = {"PYTHONPATH": str(BACKEND / "apps" / "vita_erp")}
    g.steps += [
        run([bin_("ruff"), "check", "--output-format=concise", "."], BACKEND),
        run([bin_("ruff"), "format", "--check", "."], BACKEND),
        run([bin_("pyright")], BACKEND),
        run([bin_("lint-imports")], BACKEND, be_env),
        run([bin_("vulture"), "apps/vita_erp", "--min-confidence", "90"], BACKEND),
        run([NPX, "vue-tsc", "--noEmit"], FRONTEND),
        run([NPX, "eslint", ".", "--max-warnings", "0"], FRONTEND),
        run([NPX, "knip"], FRONTEND),
        run([NPX, "depcruise", "src", "--config", ".dependency-cruiser.cjs"], FRONTEND),
    ]
    return g


def gate_formal() -> Gate:
    g = Gate("2_formal_z3")
    s = run([PY, str(ROOT / "formal" / "z3_verify.py")], ROOT)
    g.steps.append(s)
    tla = ROOT / "formal" / "VitaCoreInvariants.tla"
    g.note = ("TLA+: file có mặt nhưng KHÔNG chạy TLC (máy này thiếu Java) - chưa được kiểm" if tla.exists()
              else "TLA+ chưa có")  # fmt: skip
    return g


def gate_unit_property() -> Gate:
    g = Gate("3_unit_and_property")
    g.steps.append(
        run([PY, "-m", "pytest", "-q", "--tb=short", "--maxfail=3"], BACKEND)
    )
    g.steps.append(run([NPX, "vitest", "run"], FRONTEND))
    return g


def gate_mutation(skip: bool) -> Gate:
    g = Gate("4_targeted_mutation")
    if skip:
        g.status, g.note = "SKIPPED", "--skip-mutation"
        return g
    g.steps.append(
        run([PY, str(ROOT / "scripts" / "mutate.py"), "--threshold", "80"], ROOT)
    )
    return g


def gate_integration() -> Gate:
    g = Gate("5_integration_frappe")
    has_bench = shutil.which("bench") is not None
    if not has_bench:
        g.status = "SKIPPED"
        g.note = (
            "không có bench/docker trên máy này; FrappeTestCase chạy trong CI container"
        )
    return g


def gate_build_e2e() -> Gate:
    g = Gate("6_build_and_e2e")
    g.steps.append(run([NPM, "run", "build"], FRONTEND))
    g.steps.append(run([NPX, "playwright", "test", "--reporter=dot"], FRONTEND))
    return g


def finish(g: Gate) -> Gate:
    if g.status != "SKIPPED":
        g.status = "PASS" if all(s.exit_code == 0 for s in g.steps) else "FAIL"
    return g


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-mutation", action="store_true")
    ap.add_argument("--keep-going", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    gates: list[Gate] = []
    for fn in (gate_static, gate_formal, gate_unit_property, lambda: gate_mutation(a.skip_mutation),
               gate_integration, gate_build_e2e):  # fmt: skip
        g = finish(fn())
        gates.append(g)
        print(f"[{g.status}] {g.name} {g.note}")
        for s in g.steps:
            print(
                f"    exit={s.exit_code} {s.seconds}s {s.name}"
                + (f"  :: {s.detail}" if s.exit_code else "")
            )
        if g.status == "FAIL" and not a.keep_going:
            break
    failed = [g.name for g in gates if g.status == "FAIL"]
    skipped = [g.name for g in gates if g.status == "SKIPPED"]
    complete = len(gates) == 6
    verdict = "FAIL" if failed else ("PARTIAL" if skipped or not complete else "PASS")
    mut = ROOT / "reports" / "mutation.json"
    summary = {
        "verdict": verdict,
        "failed": failed,
        "skipped": skipped,
        "mutation_score": json.loads(mut.read_text())["score"]
        if mut.exists() and not a.skip_mutation
        else None,
        "gates": [asdict(g) for g in gates],
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "eval_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"VERDICT {verdict}  failed={failed} skipped={skipped}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
