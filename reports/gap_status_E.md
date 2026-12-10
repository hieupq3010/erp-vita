# gap_status_E (Wave 3.1, G072: Thầu và MOQ)

Môi trường kiểm chứng: dev-live thật (API 8010 + Vite 5210), Playwright `frontend/e2e/live-g072.spec.ts` (11 ca, 0 console.error / HTTP >= 400 trên 5 màn, F5 giữ dữ liệu, RBAC, module tắt, chụp 1440/768/390 vào `reports/live_visual_proof/`). Hàm API: `vita_erp.modules.tender_moq.api.{control,replenish,hub,tower,tender_moq}`.

## G072: 5 màn

| Màn | Trạng thái | Route / bằng chứng |
|---|---|---|
| Tháp điều khiển Thầu: 4 KPI, Việc cần xử lý (hành động một chạm), panel AI Copilot thu gọn được, ẩn và không gọi API khi `mod_ai_copilot` tắt | READY_FOR_LIVE_VERIFY | `/vita/tender/dashboard` (TenderDashboardView.vue; domain `control.py`; API `control.overview`, `control.ai_briefing`). Ảnh `tender_dashboard_{1440,768,390}.png` |
| Hợp đồng thầu: danh sách + chi tiết (header dính, huy hiệu Chuẩn Date, SLA, nút "AI Đọc PDF Thầu" qua cổng AI, ẩn/khoá có lý do khi AI tắt, 4 tab) | READY_FOR_LIVE_VERIFY | `/vita/tender/contracts`, `/vita/tender/contracts/:id` (ContractsListView.vue, ContractDetailView.vue; API `control.contract_list`, `control.contract_detail`). Ảnh `tender_contract_{1440,768,390}.png` |
| Đơn gọi hàng chia đôi: AI Bóc tách Công văn, lưới phân bổ tương tác (tồn vật lý và tồn đạt chuẩn tách nhau), Lot Inspector SlideOver, chân dính "Xác nhận Giữ chỗ FEFO và Đẩy phần thiếu" | READY_FOR_LIVE_VERIFY | `/vita/tender/call-offs/:id` (CallOffView.vue, LotInspectorDrawer.vue; domain `allocation.py`, `ai_parse.py`; API `control.call_off_detail`, `control.simulate_allocation`, `control.confirm_allocation`). Ảnh `tender_calloff_{1440,768,390}.png`, `tender_calloff_after_reserve_*.png` |
| Bổ sung hàng: tab hàng đợi nhu cầu hợp nhất (Thủ kho xác nhận tồn, Người mua tạo PO/vào rổ, Air cần người duyệt khác) + tab Min/Max, Lead time, MOQ, AI Gợi ý và Áp dụng | READY_FOR_LIVE_VERIFY | `/vita/tender/replenishment` (ReplenishmentView.vue; domain `demand.py`, `minmax_suggest.py`; API `replenish.*`; scheduler hằng ngày `tender_auto_reorder` ở `hooks.py`). Ảnh `tender_replenishment_{1440,768,390}.png` |
| Gom hàng MOQ: Kanban chỉ qua `BaseKanbanBoard.vue`, thanh tiến độ 4 đoạn, đếm ngược; chi tiết có Thẻ quyết định AI, Sổ mua chung, xác nhận đối tác, Landed Cost Largest Remainder, "Khóa rổ và Sinh PO tổng" | READY_FOR_LIVE_VERIFY | `/vita/tender/moq-pooling`, `/vita/tender/moq-pooling/:batchId` (MoqPoolingView.vue, PoolDetailView.vue, SegBar.vue; domain `pooling.py`; API `hub.*`). Ảnh `tender_moq_{1440,768,390}.png`, `tender_moq_board_*.png` |

## Bất biến đã kiểm

| Bất biến | Bằng chứng |
|---|---|
| Quyền kiểm ở server trước | live: Thủ kho gọi `hub.lock_and_create_po` bị từ chối; Thủ kho gọi `replenish.verify_stock` nhu cầu kho khác bị từ chối; thực tập bị 403 ở mọi API và route tầng Thầu |
| Module tắt = 403 `ERR_MODULE_DISABLED` + ẩn UI, dữ liệu giữ nguyên | live: tắt `mod_tender_moq` (sau khi tắt Kanban phụ thuộc), 5 API đọc + 2 API ghi 403, 4 route hiện mã lỗi, số rổ không đổi, bật lại dùng được |
| AI tắt: ẩn panel/nút, không gọi API AI, API AI trả 409 `ERR_AI_UNAVAILABLE` | live: ca "AI Copilot tắt" (bắt request `/api/method/` chứa ai_*) |
| FEFO, `reserved <= eligible_on_hand`, đủ 100% thì 0 nhu cầu mua | live: đơn đủ hàng FULLY_ALLOCATED, 0 nhu cầu, tồn đạt chuẩn giảm đúng 5; đơn thiếu: tổng giữ + thiếu = cần, giữ <= đạt chuẩn |
| Bấm lại không nhân đôi | `ERR_ALREADY_ALLOCATED` (409); khoá rổ lần 2 trả `existing=true` cùng PO |
| Largest Remainder, tổng phân bổ tuyệt đối | domain `pooling.py` (đã sửa lỗi chia 0 do Hypothesis phát hiện: trọng số mịn hơn `places` bị cắt về 0; nay nhân 1.000.000 trước khi chia), test đơn vị + property |
| `simulate` không ghi DB | `control.simulate_allocation`, `replenish` simulate gợi ý: test Frappe `test_grid_separates_physical_from_eligible_and_simulate_writes_nothing`, `test_suggestion_simulate_writes_nothing_and_apply_updates_rule` |
| Decimal, không float, domain không import frappe | `lint-imports` 5 hợp đồng giữ, ruff, pyright |

## 14 edge-case của `vita_tender_moq.md`

Tầng domain (chạy local, đã xanh): `backend/tests/unit/test_tender_moq.py`. Tầng Frappe thật (Batch, Stock Ledger, MariaDB; chỉ chạy ở CI): `backend/apps/vita_erp/vita_erp/tests/test_tender_moq_frappe_edge_cases.py`. Luồng G072 qua UI/API live: `live-g072.spec.ts` và `test_tender_hub_frappe.py`.

| TC | Nội dung | Domain (local) | Frappe (CI) | Live G072 |
|---|---|---|---|---|
| A1 | FEFO + hạn dùng còn lại, thiếu sinh nhu cầu | `test_tc_a1_fefo_with_shelf_life` | `test_tc_a1_fefo_with_shelf_life`, `..._simulate_does_not_write` | đơn thiếu: giữ + thiếu = cần, nhu cầu `CALL_OFF_SHORTAGE` xuất hiện ở Bổ sung hàng |
| A2 | CQ PENDING bị loại `MISSING_CQ` | `test_tc_a2_cq_pending_rejected` | `test_tc_a2_*` (2 ca) | Lot Inspector hiện lý do loại |
| A3 | Biên ngày giao, không dùng hôm nay | `test_tc_a3_boundary_uses_delivery_date_not_today` | `test_tc_a3_boundary_uses_delivery_date_not_today` | lưới dùng ngày giao của đơn |
| A4 | Thứ tự FEFO, đủ hàng thì 0 MR | `test_tc_a4_fefo_order` | `test_tc_a4_fefo_order_and_no_material_request_when_full` | đơn đủ hàng: `demands == []` |
| B1 | Dự báo chặn đặt lại | `test_tc_b1_forecast_blocks_reorder` | `test_tc_b1_to_b4_forecast_rules_in_same_bench` | nút "Quét Min/Max" |
| B2 | Không đặt trùng phần thiếu của đơn gọi | `test_tc_b2_call_off_mr_not_double_ordered` | cùng ca B1-B4 | hàng đợi gộp một dòng cho mỗi nhu cầu |
| B3 | Idempotent 3 lần | `test_tc_b3_idempotent_three_runs` | cùng ca B1-B4 | scheduler `tender_auto_reorder` |
| B4 | MTO tồn 0 không đặt | `test_tc_b4_mto_never_reorders` | cùng ca B1-B4 | |
| B5 | Đồng thời không bán lố lô cuối | `test_tc_b5_concurrency_model_sequential_serialization` | `TestTenderMoqConcurrency` (4 ca đa luồng MariaDB) | |
| C1 | Biên độ 20%, vượt thì chặn cứng | `test_tc_c1_quota_tolerance_and_hard_block` | `test_tc_c1_*` (3 ca) | thanh dùng hạn mức ở chi tiết hợp đồng |
| C2 | Huỷ đơn nhả giữ chỗ, hoàn hạn mức | `test_tc_c2_cancel_restores_quota` | `test_tc_c2_cancel_call_off_restores_quota` | nút huỷ đơn gọi |
| D1 | Lead time RED đề xuất AIR, cần duyệt | `test_tc_d1_lead_time_red_air` | `test_tc_d1_lead_time_red_recommends_air` | nhánh Xanh/Vàng/Đỏ ở lưới; Air chờ người duyệt khác |
| D2 | Khoá rổ bị chặn tới khi đủ điều kiện, sinh đúng 1 PO | `test_tc_d2_lock_pool_rules` | `test_tc_d2_*`, `test_lock_blocked_until_ready_then_issues_single_po` | ca live "Gom hàng MOQ": rổ chưa đủ bị khoá kèm lý do, 409 `ERR_POOL_STATE`; đủ thì khoá + PO, F5 giữ, bấm lại `existing=true` |
| D3 | Landed Cost Largest Remainder, ExpiryRiskIndex | `test_tc_d3_landed_cost_and_risk` | `test_tc_d3_largest_remainder_and_risk_classes_in_same_bench` | Thẻ quyết định AI (chỉ số rủi ro cận date) |

## Số liệu chạy thật (2026-12-10)

- `python -m pytest -q --tb=short --maxfail=3 backend/tests`: exit 0, 1848 ca thu thập, không lỗi.
- ruff 0.17.6: `check backend` sạch, `format --check` 574 tệp đạt. `pyright` (backend): 0 lỗi. `lint-imports`: 5 hợp đồng giữ, 0 vi phạm. `vulture --min-confidence 90`: sạch.
- Frontend: `vue-tsc --noEmit` exit 0; `eslint . --max-warnings 0` exit 0; `vitest run` 350/350 (40 tệp); `knip` exit 0.
- Playwright mock (`npx playwright test`): 73/73. Live G072: 11/11.
- Mutation (`scripts/mutate.py --only <file> --threshold 80`, `PYTHONUTF8=1`), domain G072: `allocation.py` 36/38 (94,7%), `demand.py` 12/14 (85,7%), `minmax_suggest.py` 39/46 (84,8%), `ai_parse.py` 24/26 (92,3%), `control.py` 42/46 (91,3%, trước 69,6%), `pooling.py` 62/66 (93,9%, trước 74,2%). Survivor còn lại là mutant tương đương (`zip strict`, `_WEIGHT_SCALE`, `>= 0`, hạng severity mặc định, khoá sắp xếp). Chưa có điểm tổng toàn bộ file; 5 file tender cũ (`contract_quota`, `shelf_life_fefo`, `lead_time_sla`, `forecast_minmax`, `moq_copurchase`) vẫn thấp như bản đã commit.

## Giới hạn còn lại

- Test tích hợp Frappe (`test_tender_hub_frappe.py`, 12 ca, và bộ edge-case) chỉ chạy ở CI: local không có bench/docker.
- AI Copilot mặc định tắt (kill-switch `ai_enabled`): đường gọi AI thật (bóc tách công văn, đọc PDF thầu, tóm tắt) chưa chạy với nhà cung cấp thật; đã kiểm đường tắt/ẩn/409 và hợp đồng cổng AI bằng test.
- Mỗi lần chạy live G072 ghi thêm vài rổ/đơn gọi gắn nhãn `G72...` vào SQLite dev (dữ liệu thử, chạy lại được).
