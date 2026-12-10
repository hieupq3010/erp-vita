"""Mutation testing có chọn lọc cho domain trọng yếu (thay mutmut: mutmut 3 không chạy trên Windows).

Chạy: python scripts/mutate.py [--threshold 80] [--limit N]
Mỗi mutant = đổi 1 toán tử/hằng trong file đích rồi chạy bộ test nhanh; mutant "sống" = test không bắt được.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
APP = BACKEND / "apps" / "vita_erp"
TARGETS = [
    "vita_erp/vita_core/money.py",
    "vita_erp/vita_core/registry.py",
    "vita_erp/vita_core/rbac.py",
    "vita_erp/modules/approvals/domain/engine.py",
    "vita_erp/vita_core/fefo.py",
    "vita_erp/modules/tender_moq/domain/contract_quota.py",
    "vita_erp/modules/tender_moq/domain/shelf_life_fefo.py",
    "vita_erp/modules/tender_moq/domain/forecast_minmax.py",
    "vita_erp/modules/tender_moq/domain/lead_time_sla.py",
    "vita_erp/modules/tender_moq/domain/moq_copurchase.py",
    # G072: lưới phân bổ, hàng đợi nhu cầu, gợi ý Min/Max, tháp điều khiển, gom MOQ, parser AI.
    "vita_erp/modules/tender_moq/domain/allocation.py",
    "vita_erp/modules/tender_moq/domain/demand.py",
    "vita_erp/modules/tender_moq/domain/minmax_suggest.py",
    "vita_erp/modules/tender_moq/domain/control.py",
    "vita_erp/modules/tender_moq/domain/pooling.py",
    "vita_erp/modules/tender_moq/domain/ai_parse.py",
    "vita_erp/modules/retail/domain/commission.py",
    "vita_erp/modules/accounting/domain/invoicing.py",
    "vita_erp/modules/approvals/domain/delegation.py",
    "vita_erp/modules/retail/domain/promo_stack.py",
    "vita_erp/modules/retail/domain/accumulation.py",
    "vita_erp/modules/hrm/domain/leave_balance.py",
    "vita_erp/modules/inventory/domain/reservation_state.py",
    # Tệp thuần mới (có test sắc riêng ở tests/unit/test_mutation_*.py); chỉ giữ khi điểm tệp >= 80%.
    "vita_erp/modules/purchase/domain/request.py",
    "vita_erp/modules/contracts/domain/lifecycle.py",
    "vita_erp/modules/approvals/domain/serialization.py",
    "vita_erp/www/_entry.py",
    "vita_erp/vita_core/metrics.py",
    "vita_erp/vita_core/canary.py",
    "vita_erp/vita_core/matrix_admin.py",
    "vita_erp/vita_core/locking.py",
    "vita_erp/vita_core/audit.py",
    "vita_erp/vita_core/observability.py",
    # Wave 2 bảo mật: hạn mức webhook guest, kiểm origin/token, xác minh Zalo trước khi cấp token.
    "vita_erp/modules/omnichannel/domain/ratelimit.py",
    "vita_erp/modules/omnichannel/domain/guard.py",
    "vita_erp/modules/portal_miniapp/domain/zalo_auth.py",
    # Wave 4.2: tích hợp ngoài (chính sách, Zalo OA, Meta Graph, Zalo Open API, PayOS, Vietinvoice).
    "vita_erp/vita_core/integration_policy.py",
    "vita_erp/modules/omnichannel/domain/zalo_oa.py",
    "vita_erp/modules/omnichannel/domain/meta_graph.py",
    "vita_erp/modules/portal_miniapp/domain/zalo_openapi.py",
    "vita_erp/modules/treasury/domain/payos_api.py",
    "vita_erp/modules/einvoice/domain/vietinvoice.py",
]
TESTS = [
    "tests/unit/test_core_domain.py",
    "tests/unit/test_review_fixes.py",
    "tests/unit/test_tender_moq.py",
    "tests/unit/test_tender_hub_domain.py",
    "tests/unit/test_retail_hrm.py",
    "tests/unit/test_accounting_ports.py",
    "tests/unit/test_decisions_2026_12.py",
    "tests/unit/test_hrm_trip_exempt.py",
    "tests/unit/test_reservation_state.py",
    "tests/unit/test_mutation_core.py",
    "tests/unit/test_mutation_purchase.py",
    "tests/unit/test_mutation_approvals.py",
    "tests/unit/test_mutation_vita_core.py",
    "tests/unit/test_mutation_misc.py",
    "tests/unit/test_wave2_security.py",
    "tests/unit/test_integrations_domain.py",
    "tests/property",
]
# Tệp thuần mới: chỉ đưa vào khi CẢ tệp đích lẫn tệp test của nó đã tồn tại (không có test thì 100% mutant sống,
# làm điểm số vô nghĩa). Khoá = tệp đích, giá trị = tệp test.
OPTIONAL_PAIRS = {
    "vita_erp/vita_core/canary.py": "tests/unit/test_canary.py",
    "vita_erp/vita_core/matrix_admin.py": "tests/unit/test_matrix_admin.py",
}
for _target, _test in OPTIONAL_PAIRS.items():
    if (APP / _target).exists() and (BACKEND / _test).exists():
        if _target not in TARGETS:
            TARGETS.append(_target)
        if _test not in TESTS:
            TESTS.insert(-1, _test)

CMP = {
    ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}  # fmt: skip
BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div}


class _Mutator(ast.NodeTransformer):
    def __init__(self, target: int | None) -> None:
        self.target, self.count = target, 0

    where = 0

    def _hit(self, node: ast.AST) -> bool:
        self.count += 1
        if self.target == self.count - 1:
            self.where = getattr(node, "lineno", 0)
            return True
        return False

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self.generic_visit(node)
        for i, op in enumerate(node.ops):
            if type(op) in CMP and self._hit(node):
                node.ops[i] = CMP[type(op)]()
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        if type(node.op) in BIN and self._hit(node):
            node.op = BIN[type(node.op)]()
        return node

    def visit_BoolOp(self, node: ast.BoolOp) -> ast.AST:
        self.generic_visit(node)
        if self._hit(node):
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        return node

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.op, ast.Not) and self._hit(node):
            return node.operand
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if isinstance(node.value, bool):
            if self._hit(node):
                return ast.copy_location(ast.Constant(not node.value), node)
        elif isinstance(node.value, int) and self._hit(node):
            return ast.copy_location(ast.Constant(node.value + 1), node)
        return node


def count_sites(tree: ast.AST) -> int:
    m = _Mutator(None)
    m.visit(copy.deepcopy(tree))
    return m.count


def mutate(tree: ast.AST, idx: int) -> tuple[str, int]:
    m = _Mutator(idx)
    new = m.visit(copy.deepcopy(tree))
    ast.fix_missing_locations(new)
    return ast.unparse(new), m.where


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=80.0)
    ap.add_argument(
        "--limit", type=int, default=0, help="giới hạn mutant mỗi file (0 = hết)"
    )
    ap.add_argument(
        "--only",
        default="",
        help="chỉ đột biến các tệp đích có chuỗi này trong đường dẫn",
    )
    ap.add_argument(
        "--tests",
        default="",
        help="chỉ để lặp nhanh: danh sách tệp test cách nhau bằng dấu phẩy, thay cho TESTS",
    )
    args = ap.parse_args()
    tests = [t for t in args.tests.split(",") if t] or TESTS
    targets = [t for t in TARGETS if args.only in t]
    tmp = Path(tempfile.mkdtemp(prefix="vita_mut_"))
    shutil.copytree(APP, tmp / "apps", ignore=shutil.ignore_patterns("__pycache__"))
    # ini riêng: pythonpath trỏ vào bản sao đã đột biến, KHÔNG dùng pyproject (sẽ che bản đột biến)
    ini = "[pytest]" + chr(10) + f"pythonpath = {(tmp / 'apps').as_posix()}" + chr(10)
    (tmp / "pytest.ini").write_text(ini, encoding="utf-8")
    base = subprocess.run(  # noqa: S603  kiểm soát: bản gốc PHẢI xanh, nếu không điểm số vô nghĩa
        [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider",
         "-c", str(tmp / "pytest.ini"), "--rootdir", str(BACKEND), *tests],
        cwd=BACKEND, capture_output=True, text=True, timeout=300,
    )  # fmt: skip
    if base.returncode != 0:
        print("BASELINE FAILED - mutation score invalid\n" + base.stdout[-800:])
        shutil.rmtree(tmp, ignore_errors=True)
        return 2
    report: dict[str, dict[str, int]] = {}
    survivors: list[str] = []
    try:
        for rel in targets:
            path = tmp / "apps" / rel
            original = path.read_text(encoding="utf-8")
            tree = ast.parse(original)
            n = count_sites(tree)
            sites = range(n if not args.limit else min(n, args.limit))
            killed = 0
            for i in sites:
                src, line = mutate(tree, i)
                path.write_text(src, encoding="utf-8")
                r = subprocess.run(  # noqa: S603
                    [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider",
                     "-c", str(tmp / "pytest.ini"), "--rootdir", str(BACKEND), *tests],
                    cwd=BACKEND, capture_output=True, text=True, timeout=300,
                )  # fmt: skip
                if r.returncode != 0:
                    killed += 1
                else:
                    survivors.append(f"{rel}:{line}")
            path.write_text(original, encoding="utf-8")
            total = len(sites)
            report[rel] = {"mutants": total, "killed": killed}
            print(f"{rel}: {killed}/{total} killed", flush=True)
            for sv in survivors:
                if sv.startswith(rel + ":"):
                    print(f"  survivor {sv[len(rel) + 1 :]}", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    tot = sum(v["mutants"] for v in report.values())
    kil = sum(v["killed"] for v in report.values())
    score = 100.0 * kil / tot if tot else 0.0
    out = {
        "score": round(score, 1),
        "mutants": tot,
        "killed": kil,
        "survivors": survivors,
        "files": report,
    }
    if (
        not args.only and not args.tests
    ):  # chạy một phần không được ghi đè báo cáo đầy đủ
        (ROOT / "reports").mkdir(exist_ok=True)
        (ROOT / "reports" / "mutation.json").write_text(json.dumps(out, indent=2))
    print(f"mutation score {score:.1f}% ({kil}/{tot}); threshold {args.threshold}%")
    return 0 if score >= args.threshold else 1


if __name__ == "__main__":
    sys.exit(main())
