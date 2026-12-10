"""Cổng kiểm chứng duy nhất. Chạy: python scripts/verify_all.py [--skip-mutation] [--keep-going] [--strict]

6 cổng tuần tự, fail-fast. Ghi reports/eval_summary.json. Cổng không chạy được trên máy này
được ghi là SKIPPED (kèm lý do) - KHÔNG BAO GIỜ tính là PASS.
"""

from __future__ import annotations

import argparse
import json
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
if not any((VENV_SCRIPTS / n).exists() for n in ("ruff", "ruff.exe")):
    VENV_SCRIPTS = (
        VENV_SCRIPTS / "Scripts"
    )  # Python hệ thống trên Windows: công cụ nằm ở Scripts/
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


def run_counted_tests(cmd: list[str], cwd: Path) -> Step:
    """Chạy lệnh test Frappe và coi "0 test chạy" là LỖI (exit 0 mà không có test nào là vô nghĩa)."""
    import os
    import re

    t = time.time()
    p = subprocess.run(  # noqa: S603
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
        errors="replace",
        check=False,
    )
    out = p.stdout + p.stderr
    m = re.search(r"Ran (\d+) tests?", out)
    code, detail = (
        p.returncode,
        " | ".join(ln.strip() for ln in out.strip().splitlines()[-3:] if ln.strip())[
            :300
        ],
    )
    if code == 0 and (m is None or int(m.group(1)) == 0):
        code, detail = 1, "zero tests ran (không thấy 'Ran N tests' với N > 0)"
    return Step(" ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd)), code,
                round(time.time() - t, 1), detail)  # fmt: skip


def gate_integration() -> Gate:
    """Tự dò môi trường: (1) bench + VITA_TEST_SITE, (2) docker compose, (3) SKIPPED kèm lý do."""
    import os

    g = Gate("5_integration_frappe")
    bench = shutil.which("bench")
    site = os.environ.get("VITA_TEST_SITE")
    docker = shutil.which("docker")
    compose = ROOT / "deploy" / "test" / "docker-compose.frappe-test.yml"
    ci_job = os.environ.get(
        "VITA_GATE5_CI_JOB", ""
    )  # kết quả job frappe-integration (needs.<job>.result) trong CI
    if ci_job:
        g.note = f"chạy ở CI job frappe-integration, kết quả: {ci_job}"
        if ci_job != "success":
            g.steps.append(
                Step("ci job frappe-integration", 1, 0.0, f"job result = {ci_job}")
            )
    elif bench and site:
        bench_dir = Path(os.environ.get("VITA_BENCH_DIR", "."))
        g.steps.append(
            run_counted_tests(
                [bench, "--site", site, "run-tests", "--app", "vita_erp"], bench_dir
            )
        )
        g.note = f"bench site {site}"
    elif docker and compose.exists():
        # run-tests.sh trong container đã tự fail khi 0 test chạy; exit code của `tests` được truyền ra
        g.steps.append(run([docker, "compose", "-f", str(compose), "up", "--build", "--abort-on-container-exit",
                            "--exit-code-from", "tests"], ROOT))  # fmt: skip
        g.note = "docker compose (deploy/test)"
    else:
        g.status = "SKIPPED"
        g.note = (
            "không có (bench + VITA_TEST_SITE) cũng không có docker + deploy/test/docker-compose.frappe-test.yml; "
            "FrappeTestCase chạy trong CI job frappe-integration"
        )
    return g


def gate_build_e2e() -> Gate:
    g = Gate("6_build_and_e2e")
    g.steps.append(run([NPM, "run", "build"], FRONTEND))
    g.steps.append(run([NPX, "playwright", "test", "--reporter=dot"], FRONTEND))
    g.steps.append(
        run(
            [
                NPX,
                "playwright",
                "test",
                "-c",
                "playwright.parity.config.ts",
                "--reporter=dot",
            ],
            FRONTEND,
        )
    )
    return g


def finish(g: Gate) -> Gate:
    if g.status != "SKIPPED":
        g.status = "PASS" if all(s.exit_code == 0 for s in g.steps) else "FAIL"
    return g


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-mutation", action="store_true")
    ap.add_argument("--keep-going", action="store_true")
    ap.add_argument(
        "--strict", action=argparse.BooleanOptionalAction, default=None,
        help="cổng 5 SKIPPED => exit khác 0. Mặc định BẬT khi env CI=true, TẮT khi chạy local (PARTIAL).",
    )  # fmt: skip
    a = ap.parse_args()
    import os

    strict = (
        a.strict if a.strict is not None else os.environ.get("CI", "").lower() == "true"
    )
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
    # strict: cổng 5 bị bỏ qua nghĩa là chưa chứng minh được gì ở Frappe thật => không được xanh
    strict_fail = strict and "5_integration_frappe" in skipped
    verdict = (
        "FAIL"
        if failed or strict_fail
        else ("PARTIAL" if skipped or not complete else "PASS")
    )
    mut = ROOT / "reports" / "mutation.json"
    summary = {
        "verdict": verdict,
        "strict": strict,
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
    print(f"VERDICT {verdict}  strict={strict} failed={failed} skipped={skipped}")
    return 1 if failed or strict_fail else 0


if __name__ == "__main__":
    sys.exit(main())
