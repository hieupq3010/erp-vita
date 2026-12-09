<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { can } from '../../core/access'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseField from '../../design-system/BaseField.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import LotInspectorDrawer from './LotInspectorDrawer.vue'
import { explainLots, loadWorkspace, reserveStock } from './towerApi'
import { nonNegative, requirementOf } from './towerLogic'
import type { CallOffRow, LotExplain, LotRow } from './towerTypes'

const load = useAsync(loadWorkspace, 'Không tải được danh sách đơn gọi hàng.')
const form = reactive({ item: '', qty: '', delivery_date: '', min_months: '', min_ratio: '', full: true })
const picked = ref<string | null>(null)
const result = ref<LotExplain | null>(null)
const inspected = ref<LotRow | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
const confirm = ref(false)
const canReserve = computed(() => session.data !== null && can(session.data, 'mod_tender_moq', 'create'))

const COLS_L: TableColumn[] = [
  { key: 'lot', label: 'Lô / kho' },
  { key: 'expiry', label: 'Hạn dùng' },
  { key: 'available', label: 'Khả dụng', align: 'right' },
  { key: 'allocated', label: 'Giữ', align: 'right' },
  { key: 'verdict', label: 'Kết quả' },
]
const lotKey = (r: LotRow): string => r.lot

function pick(c: CallOffRow): void {
  picked.value = c.name
  form.qty = c.qty
  form.delivery_date = c.delivery_date
  result.value = null
}

function fail(msg: string): null {
  error.value = msg
  return null
}

function args(): { qty: string; req: Record<string, unknown> } | null {
  error.value = null
  const q = nonNegative(form.qty)
  if (form.item === '') return fail('Chọn mặt hàng')
  if (q === null || Number(q) <= 0) return fail('Số lượng phải lớn hơn 0')
  if (form.delivery_date === '') return fail('Chọn ngày giao')
  const r = requirementOf(form.min_months, form.min_ratio, form.full)
  if (r.value === null) return fail(r.error ?? 'Yêu cầu hạn dùng không hợp lệ')
  return { qty: q, req: r.value }
}

async function inspect(): Promise<void> {
  const a = args()
  if (a === null) return
  busy.value = true
  await runAction(async () => (result.value = await explainLots(form.item, a.qty, form.delivery_date, a.req)), (m) => (error.value = m), 'Không kiểm tra được lô.')
  busy.value = false
}

async function reserve(): Promise<void> {
  confirm.value = false
  const a = args()
  if (a === null) return
  busy.value = true
  const ok = await runAction(() => reserveStock(form.item, a.qty, form.delivery_date, a.req), (m) => toastError(m), 'Không giữ chỗ được.')
  busy.value = false
  if (ok) {
    toastOk('Đã giữ chỗ theo FEFO')
    await inspect()
  }
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage wide" data-testid="calloff-workspace">
    <BasePageHeader eyebrow="Thầu & MOQ" title="Đơn gọi hàng" subtitle="Chọn đơn gọi bên trái, kiểm tra lô nào đủ điều kiện giữ chỗ bên phải" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <div class="split">
      <aside class="pane list" aria-label="Danh sách đơn gọi hàng">
        <span class="blabel first">Đơn gọi hàng ({{ load.data.value?.call_offs.length ?? 0 }})</span>
        <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
        <p v-else-if="(load.data.value?.call_offs.length ?? 0) === 0" class="bnote">Chưa có đơn gọi hàng.</p>
        <ul class="calls">
          <li v-for="c in load.data.value?.call_offs ?? []" :key="c.name">
            <button type="button" class="call" :aria-pressed="picked === c.name" @click="pick(c)">
              <strong>{{ c.tender_name }}</strong>
              <span class="meta">SL {{ c.qty }} - giao {{ formatDate(c.delivery_date) }}</span>
              <BaseStatusPill :status="c.status" />
            </button>
          </li>
        </ul>
      </aside>

      <section class="pane work" aria-label="Kiểm tra lô">
        <form class="bform" novalidate @submit.prevent="inspect">
          <BaseField label="Mặt hàng *">
            <select v-model="form.item"><option value="">Chọn mặt hàng</option><option v-for="i in load.data.value?.items ?? []" :key="i" :value="i">{{ i }}</option></select>
          </BaseField>
          <BaseField label="Số lượng *"><input v-model="form.qty" inputmode="decimal" autocomplete="off" /></BaseField>
          <BaseField label="Ngày giao *"><input v-model="form.delivery_date" type="date" /></BaseField>
          <BaseField label="Hạn dùng còn tối thiểu (tháng)"><input v-model="form.min_months" inputmode="decimal" autocomplete="off" /></BaseField>
          <BaseField label="Hạn dùng còn tối thiểu (% vòng đời)"><input v-model="form.min_ratio" inputmode="decimal" autocomplete="off" /></BaseField>
          <label class="bcheck"><input v-model="form.full" type="checkbox" /> Bắt buộc đủ CO, CQ và số đăng ký</label>
          <p v-if="error" class="bnote error full" role="alert">{{ error }}</p>
          <div class="bfield full actions">
            <button type="submit" class="bbtn primary" :disabled="busy">Kiểm tra lô</button>
            <button v-if="canReserve" type="button" class="bbtn" :disabled="busy || result === null || result.lots.length === 0" @click="confirm = true">Giữ chỗ FEFO</button>
          </div>
        </form>

        <template v-if="result">
          <dl class="bstats" data-testid="explain-summary">
            <div class="bstat"><dt>Cần</dt><dd>{{ result.qty }}</dd></div>
            <div class="bstat"><dt>Giữ được</dt><dd>{{ result.reserved_qty }}</dd></div>
            <div class="bstat"><dt>Thiếu</dt><dd>{{ result.shortage }}</dd></div>
          </dl>
          <BaseDataTable :columns="COLS_L" :rows="result.lots" :row-key="lotKey" clickable empty-title="Mặt hàng chưa có lô nào" @row-click="(r: LotRow) => (inspected = r)">
            <template #cell-lot="{ row }">{{ String(row['lot']).split('|')[0] }} <span class="meta">{{ String(row['lot']).split('|')[1] }}</span></template>
            <template #cell-expiry="{ row }">{{ formatDate(row['expiry']) }}</template>
            <template #cell-verdict="{ row }">
              <BaseStatusPill :label="(row as LotRow).eligible ? 'Đạt chuẩn' : 'Bị loại'" :tone="(row as LotRow).eligible ? 'success' : 'danger'" />
              <span v-if="!(row as LotRow).eligible" class="meta"> {{ (row as LotRow).reasons.length }} lý do</span>
            </template>
          </BaseDataTable>
          <p class="meta hint">Bấm vào một lô để xem vì sao lô được giữ hoặc bị loại.</p>
        </template>
      </section>
    </div>

    <LotInspectorDrawer :lot="inspected" :delivery-date="form.delivery_date" @close="inspected = null" />
    <BaseConfirmModal :open="confirm" title="Giữ chỗ theo FEFO" :message="`Giữ ${form.qty} ${form.item} giao ${formatDate(form.delivery_date)}? Hệ thống chọn lô hết hạn sớm nhất trong các lô đạt chuẩn.`" confirm-label="Giữ chỗ" :busy="busy" @confirm="reserve" @cancel="confirm = false" />
  </div>
</template>

<style scoped>
.wide { max-width: 1280px; }
.split { display: grid; grid-template-columns: minmax(260px, 340px) minmax(0, 1fr); gap: var(--space-16); align-items: start; }
.pane { min-width: 0; }
.first { margin-top: 0; }
.calls { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.call { width: 100%; text-align: left; display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-10) var(--space-12); background: var(--v-bg-page); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); font: inherit; color: var(--color-text-body); cursor: pointer; }
.call:hover { border-color: var(--color-border-medium); }
.call[aria-pressed='true'] { border-color: var(--color-brand-primary); background: var(--color-brand-primary-tint10); }
.call:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: 1px; }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.hint { margin-top: var(--space-8); }
.full { grid-column: 1 / -1; }
.actions { flex-direction: row; gap: var(--space-8); }
@media (max-width: 1280px) { .split { grid-template-columns: minmax(220px, 280px) minmax(0, 1fr); } }
@media (max-width: 768px) { .split { grid-template-columns: minmax(0, 1fr); } }
</style>
