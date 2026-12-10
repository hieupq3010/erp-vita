<div align="center">

# VITA ERP v2

### Modular ERPNext + VITA Webapp

Một hệ ERP thống nhất cho Novamed: bán lẻ, nhân sự, đấu thầu y tế, mua hàng, bán hàng, hợp đồng, kho và kế toán. Mỗi phân hệ bật hoặc tắt độc lập khi chạy, phân quyền theo vị trí công việc.

[![Frappe](https://img.shields.io/badge/Frappe%2FERPNext-v16--0089ff)](https://frappeframework.com)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white)](backend/pyproject.toml)
[![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178c6?logo=typescript&logoColor=white)](frontend/tsconfig.json)
[![Z3](https://img.shields.io/badge/Z3-29%2F29%20proved-8b5cf6)](formal/z3_verify.py)
[![Mutation](https://img.shields.io/badge/mutation-85.4%25-22c55e)](reports/mutation.json)
[![E2E](https://img.shields.io/badge/Playwright-127%20passed-2ead33?logo=playwright&logoColor=white)](frontend/tests/e2e)
[![Canary](https://img.shields.io/badge/canary-dry--run%20tested-f97316)](deploy/canary)

[Kiến trúc](#kiến-trúc) · [Module](#22-module-bật-tắt-độc-lập-10-lõi--12-parity) · [Chất lượng](#7-lớp-đảm-bảo-chất-lượng) · [Cài đặt](#cài-đặt-local) · [Triển khai](#triển-khai-canary-và-rollback)

</div>

---

## Tổng quan

VITA ERP v2 dựng lại sạch từ hai hệ cũ theo kiểu Modular Monolith trên Frappe v16:

- **`erp-hynozen`** (bán lẻ): bảng giá, chồng khuyến mại, bậc tích luỹ theo "Túi", hoa hồng.
- **`erp-novamed`** (nhân sự, đấu thầu): chấm công theo geofence, phép năm, hạn mức hợp đồng thầu, FEFO theo hạn dùng, mua chung đạt MOQ.

Bốn phân hệ mới được thêm vào: **Approvals**, **Purchase**, **Sales**, **Contracts**. Các phân hệ vệ tinh gồm kho (FEFO, CO/CQ), kế toán và công nợ, chatter, in ấn. Giao diện theo design system `base-account-to-vita`. Webapp dự kiến chạy tại <https://vita.novamed.vn/>.

Điểm nổi bật:

| Điểm nổi bật | Chi tiết |
|---|---|
| Cô lập module | Module tắt trả HTTP 403 `ERR_MODULE_DISABLED`, UI tự ẩn menu và chặn route, không xoá dữ liệu |
| Phân quyền theo vị trí | Ma trận Vị trí x Module x Hành động, 5 phạm vi dữ liệu, mặc định từ chối |
| Logic nghiệp vụ thuần | `domain/` không import `frappe`, tiền và số lượng dùng `Decimal`, cấm `float` |
| Chứng minh hình thức | Z3 cho RBAC, duyệt nhiều cấp, phân bổ Largest Remainder, FEFO, hoàn trả giữ chỗ khi huỷ |
| Duyệt cấp CEO an toàn | Không tự duyệt khi quá SLA, chỉ ủy quyền có thời hạn và có nhật ký |

## Kiến trúc

```mermaid
flowchart TB
    W["VITA Webapp<br/>Vue 3 + TypeScript strict"] -->|"/api/method, bootstrap"| C
    subgraph C["vita_core"]
        R["Module Registry<br/>bật/tắt, phụ thuộc cứng"]
        G["Position RBAC Guard<br/>module_guard + require_permission"]
        P["Ports và Events<br/>Protocol + null-object"]
    end
    C --> M
    subgraph M["22 module (domain / services / api)"]
        direction LR
        M1["approvals"] --- M2["purchase"] --- M3["sales"] --- M4["contracts"]
        M5["inventory"] --- M6["accounting"] --- M7["retail"] --- M8["hrm"] --- M9["tender_moq"]
    end
    M --> E["ERPNext / Frappe core"]
```

Quy tắc ranh giới (kiểm bằng `import-linter` và `dependency-cruiser`, vi phạm là lỗi build):

- Mỗi module có 3 lớp: `domain/` (hàm thuần), `services/` (ORM Frappe), `api/` (controller mỏng).
- Module không import module khác. Giao tiếp qua `vita_core.contracts` (Port) và events, có null-object khi module đích tắt.
- `vita_core` không import `modules.*`.

## 22 module bật tắt độc lập (10 lõi + 12 parity)

| Module | Vai trò | Phụ thuộc cứng |
|---|---|---|
| `mod_core` | Registry, RBAC, cờ module (luôn bật, không tắt được) | không |
| `mod_approvals` | Duyệt nhiều cấp, SLA, ủy quyền, phiếu công tác `BUSINESS_TRIP` | không |
| `mod_purchase` | Đề nghị mua hàng, ngưỡng duyệt cấu hình được | không |
| `mod_sales` | Báo giá, xác nhận đơn, giữ và nhả tồn | không |
| `mod_contracts` | Vòng đời hợp đồng, hết hạn tự động | không |
| `mod_inventory` | Giữ chỗ FEFO, trạng thái RESERVED / CONSUMED / RELEASED | không |
| `mod_accounting` | Hoá đơn nháp, phân bổ thanh toán FIFO, công nợ | không |
| `mod_retail` | Bảng giá, chồng khuyến mại, bậc tích luỹ, hoa hồng | `mod_inventory` |
| `mod_hrm` | Chấm công geofence offline, phép năm theo BLLĐ 2019 | không |
| `mod_tender_moq` | Hạn mức hợp đồng thầu, FEFO có hạn dùng và CO/CQ, mua chung MOQ | `mod_inventory` |
| `mod_crm` | Pipeline Lead/Deal, khách hàng 360°, chuyển đổi Lead→Deal→Báo giá/Hợp đồng | không (bật mặc định) |
| `mod_omnichannel` | Hộp thư hợp nhất + adapter Zalo, Facebook, Webchat, Tổng đài | không (tắt mặc định) |
| `mod_portal_miniapp` | Cổng tri thức công khai, API gateway Mini App cô lập | không (tắt mặc định) |
| `mod_treasury` | Sổ quỹ, quỹ tiền kho, import sao kê, webhook PayOS | `mod_accounting` |
| `mod_einvoice` | Hóa đơn điện tử qua Provider Adapter (dry-run mặc định) | `mod_accounting` (tắt mặc định) |
| `mod_accounting_reports` | Công nợ, doanh thu-chi phí, dòng tiền, sổ quỹ, export | `mod_accounting` |
| `mod_inventory_ops` | Nhập, xuất, điều chuyển, soạn gộp, kiểm kê, việc kho | `mod_inventory` |
| `mod_tender_kanban` | Kanban gói thầu qua Port của `mod_tender_moq` | `mod_tender_moq` |
| `mod_hrm_comp` | Bảng công tháng, chính sách có phiên bản, lương thưởng | `mod_hrm` |
| `mod_projects` | Dự án, bảng việc Kanban/List/Calendar | không |
| `mod_collab` | Chat nội bộ, cuộc họp, lịch dùng chung | không |
| `mod_ai_copilot` | Cổng AI/Copilot: kill-switch, ngân sách, che PII | không (tắt mặc định) |

Phạm vi dữ liệu của RBAC: `OWN_ONLY`, `DEPARTMENT`, `APPROVER_QUEUE`, `BRANCH_WAREHOUSE`, `COMPANY_ALL`. Hành động: read, create, write, delete, submit, cancel, approve, export, print, view_cost_margin, override_price, lock_unlock. Người tạo chứng từ không được duyệt cấp cuối của chính nó (đã chứng minh bằng Z3).

## 7 lớp đảm bảo chất lượng

Số liệu lấy từ lần chạy `scripts/verify_all.py` ngày 2026-12-09 sau khi nối 12 module parity (`reports/eval_summary.json`; mutation chạy riêng vì ~52 phút). Kết luận chung: **PARTIAL**, không gate nào fail, một gate bị bỏ qua vì môi trường.

| # | Lớp | Công cụ | Kết quả |
|---|---|---|---|
| 1 | Lint tĩnh và ranh giới | ruff, pyright, import-linter, vulture, vue-tsc, eslint, knip, dependency-cruiser | PASS |
| 2 | Chứng minh hình thức | Z3 (`formal/z3_verify.py`) | PASS, 29/29 mệnh đề lõi + 23/23 mệnh đề parity (`formal/z3_parity_verify.py`: đóng phụ thuộc/toggle, bảo toàn sổ quỹ, cô lập portal). TLA+ có file và job CI `tla`, chưa chạy TLC ở máy local (thiếu Java) |
| 3 | Unit và property | pytest + Hypothesis, vitest + fast-check | PASS, 1428 test Python, 205 test vitest |
| 4 | Mutation có chọn lọc | `scripts/mutate.py` trên `domain/` trọng yếu | PASS, 89.9%, ngưỡng 80% (lần chạy đầy đủ sau khi nối parity, exit 0) |
| 5 | Tích hợp Frappe | FrappeTestCase, ma trận RBAC | PASS trên CI (job `frappe-integration`: 156 test FrappeTestCase trên MariaDB 11.8 + Redis + bench thật, kèm 2 test E2E live). Ở máy local không có bench/docker nên SKIPPED |
| 6 | Build và E2E | vite build, Playwright (chế độ mock) | PASS, 68 test (mock) + 38 test parity (harness riêng) |
| 7 | Canary và rollback | `deploy/canary/*.sh` | Đã chạy dry-run và kiểm cú pháp; chưa triển khai thật |

Giới hạn cần biết: lớp Frappe (services, api, hook, DocType JSON) mới được lint, chưa chạy với bench thật. E2E chạy trên mock có cùng luật nghiệp vụ, chưa chạy với backend thật.

## Cấu trúc thư mục

```text
backend/apps/vita_erp/vita_erp/
  vita_core/      registry, rbac, contracts (Port), settings, doctype/
  modules/<mod>/  domain/ (thuần)  services/ (ORM)  api/ (whitelist)
  setup/          custom field tự tạo (idempotent)
  hooks.py        phân quyền, scheduler, doc_events
frontend/src/
  core/           router guard, api, components dùng chung, mock
  design-system/  tokens, components.css
  modules/<mod>/  cấu hình từng module
formal/           Z3 và TLA+
scripts/          verify_all.py, mutate.py
deploy/canary/    rollout.sh, rollback.sh
```

## Cài đặt local

Yêu cầu: Python 3.11+ (job Frappe CI dùng 3.14), Node 22+ (Frappe v16 dùng Node 24). Máy local không cần bench: logic thuần và giao diện chạy được ở chế độ mock.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r backend\requirements-dev.txt
cd frontend; npm ci; cd ..
cp .env.example .env
```

Chạy giao diện ở chế độ mock: `cd frontend; $env:VITE_MOCK="1"; npm run dev`.

Biến môi trường mẫu nằm ở [`.env.example`](.env.example), không chứa secret. Cấu hình nghiệp vụ nằm trong DocType `Vita ERP Settings`, rơi về `site_config.json`, rồi về mặc định an toàn trong mã.

## Kiểm chứng

Ghi chú trạng thái (2026-12-10): `verify_all --skip-mutation` local = VERDICT PARTIAL (failed=[]); mutation đầy đủ và Frappe integration chạy ở CI. Parity với hệ thống nguồn chưa đạt 100%, xem `reports/PARITY_NOVAMED_HYNOZEN_100.md`.

```powershell
.venv\Scripts\python scripts\verify_all.py
```

Lệnh chạy toàn bộ 6 gate cục bộ và ghi `reports/eval_summary.json`. Thêm `--skip-mutation` để chạy nhanh. Gate tích hợp Frappe chạy ở CI.

## Triển khai canary và rollback

```bash
# Chạy thử (mặc định): in các lệnh sẽ chạy, không đổi gì trên server
DEPLOY_SSH=user@host DEPLOY_PATH=/path/bench DEPLOY_SITE=site GIT_REMOTE=... RELEASE_REF=main deploy/canary/rollout.sh
# Rollback: đưa mã về commit trước, giữ nguyên DB trừ khi RESTORE_DB=yes
deploy/canary/rollback.sh
```

Chạy thật cần `CONFIRM_CUTOVER=yes`. Rollout luôn sao lưu DB trước, tăng lưu lượng theo bước 5%, 25%, 100% và tự rollback nếu health check hỏng.

## Tài liệu

[`ARCHITECTURE_PLAN.md`](ARCHITECTURE_PLAN.md) (kế hoạch kiến trúc) · [`PROGRESS.md`](PROGRESS.md) (tiến độ và quyết định nghiệp vụ) · [`CLAUDE.md`](CLAUDE.md) (quy tắc làm việc trong repo)

## Bản quyền

Phần mềm nội bộ Novamed, giấy phép Proprietary.
