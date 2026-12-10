<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseField from '../../design-system/BaseField.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { applySuggestion, loadDemands, loadRules, runAutoReorder, runDemandAction, saveRule } from './hubApi'
import { ACTION_DONE, ACTION_LABEL, DEMAND_STATUS, DEMAND_WAIT, formatQty, leadNote, LIGHT, SOURCE } from './hubLogic'
import type { DemandAction, DemandRow, RuleInput, RuleRow } from './hubTypes'
import { nonNegative } from './towerLogic'

type Tab = 'queue' | 'rules'
const tab = ref<Tab>('queue')
const demands = useAsync(loadDemands, 'Không tải được hàng đợi nhu cầu.')
const rules = useAsync(loadRules, 'Không tải được cấu hình Min/Max.')
const dq = computed(() => demands.data.value)
const rb = computed(() => rules.data.value)
const busy = ref(false)
const verifyQty = reactive<Record<string, string>>({})

const WAITING: Readonly<Record<string, string>> = {
  VERIFY_STOCK: 'Chờ Thủ kho xác nhận tồn thực tế',
  CREATE_PO: 'Chờ Người mua xử lý',
  ADD_TO_POOL: 'Chờ Người mua xử lý',
  SUBMIT_AIR: 'Chờ Người mua trình duyệt Air',
  APPROVE_AIR: 'Chờ Người duyệt (không tự duyệt)',
}

async function refreshAll(): Promise<void> {
  await Promise.all([demands.reload(), rules.reload()])
}
async function act(fn: () => Promise<unknown>, ok: string, fallback: string): Promise<boolean> {
  busy.value = true
  const done = await runAction(fn, toastError, fallback)
  busy.value = false
  if (done) {
    toastOk(ok)
    await refreshAll()
  }
  return done
}

function waitingText(d: DemandRow): string {
  const first = d.actions[0]
  return first === undefined ? '' : (WAITING[first.key] ?? '')
}
const allowedActions = (d: DemandRow): DemandAction[] => d.actions.filter((a) => a.allowed)

async function runDemand(d: DemandRow, a: DemandAction): Promise<void> {
  let qty: string | undefined
  if (a.key === 'VERIFY_STOCK') {
    const raw = (verifyQty[d.name] ?? '').trim()
    if (raw !== '') {
      const n = nonNegative(raw)
      if (n === null) return void toastError('Tồn thực tế phải là số không âm')
      qty = n
    }
  }
  await act(() => runDemandAction(a.key, d.name, qty), ACTION_DONE[a.key] ?? 'Đã thực hiện', 'Không thực hiện được thao tác.')
}

async function scan(): Promise<void> {
  await act(runAutoReorder, 'Đã quét Min/Max và tạo nhu cầu còn thiếu', 'Không quét được Min/Max.')
}

// ---- Áp dụng gợi ý
const applyRule = ref<RuleRow | null>(null)
async function doApply(): Promise<void> {
  const r = applyRule.value
  applyRule.value = null
  if (r !== null) await act(() => applySuggestion(r.name), 'Đã áp dụng Min/Max gợi ý', 'Không áp dụng được gợi ý.')
}

// ---- Sửa / thêm cấu hình
const editOpen = ref(false)
const form = reactive<RuleInput>(emptyRule())
const formError = ref<string | null>(null)
function emptyRule(): RuleInput {
  return { item: '', warehouse: '', strategy: 'MTS_MIN_MAX', reorder_level: '0', max_qty: '0', lead_production: '0', lead_transit_sea: '0', lead_transit_air: '0', lead_customs_qc: '0', lead_buffer: '0', required_date: '', moq_qty: '0', supplier: '', service_level_z: '1.65' }
}
function openEdit(r: RuleRow | null): void {
  formError.value = null
  Object.assign(form, emptyRule())
  if (r !== null) {
    Object.assign(form, {
      item: r.item,
      warehouse: r.warehouse,
      strategy: r.strategy,
      reorder_level: r.min_qty,
      max_qty: r.max_qty,
      lead_production: String(r.lead.production),
      lead_transit_sea: String(r.lead.transit_sea),
      lead_transit_air: String(r.lead.transit_air),
      lead_customs_qc: String(r.lead.customs_qc),
      lead_buffer: String(r.lead.buffer),
      required_date: r.required_date ?? '',
      moq_qty: r.moq_qty,
      supplier: r.supplier,
      service_level_z: r.service_level_z,
    })
  }
  editOpen.value = true
}
async function submitRule(): Promise<void> {
  const numeric: (keyof RuleInput)[] = ['reorder_level', 'max_qty', 'lead_production', 'lead_transit_sea', 'lead_transit_air', 'lead_customs_qc', 'lead_buffer', 'moq_qty', 'service_level_z']
  if (form.item === '') return void (formError.value = 'Chọn mặt hàng')
  if (numeric.some((k) => nonNegative(form[k]) === null)) return void (formError.value = 'Min, Max, lead time, MOQ và hệ số phục vụ phải là số không âm')
  if (Number(form.max_qty) > 0 && Number(form.max_qty) < Number(form.reorder_level)) return void (formError.value = 'Max phải lớn hơn hoặc bằng Min')
  formError.value = null
  const ok = await act(() => saveRule({ ...form }), 'Đã lưu cấu hình Min/Max', 'Không lưu được cấu hình.')
  if (ok) editOpen.value = false
}
const itemChoices = computed(() => {
  const have = new Set((rb.value?.rules ?? []).map((r) => r.item))
  const extra = (rb.value?.candidates ?? []).filter((c) => !have.has(c.item))
  return form.item !== '' && have.has(form.item) ? [...(rb.value?.rules ?? []).filter((r) => r.item === form.item).map((r) => ({ item: r.item, item_name: r.item_name }))] : extra
})
const leadText = (r: RuleRow): string => `${r.lead.total_sea} ngày biển, ${r.lead.total_air} ngày air`
</script>

<template>
  <ForbiddenView v-if="demands.forbidden.value" :code="demands.forbidden.value" />
  <div v-else class="bpage wide" data-testid="replenishment">
    <div class="topline">
      <div class="btabs" role="tablist" aria-label="Bổ sung hàng">
        <button id="rp-queue" type="button" class="btab" role="tab" :aria-selected="tab === 'queue'" aria-controls="rpp-queue" @click="tab = 'queue'">Hàng đợi nhu cầu mua <span v-if="dq">({{ dq.rows.length }})</span></button>
        <button id="rp-rules" type="button" class="btab" role="tab" :aria-selected="tab === 'rules'" aria-controls="rpp-rules" @click="tab = 'rules'">Cấu hình Min/Max và Lead time</button>
      </div>
      <div class="bpage-actions">
        <button v-if="dq?.caps.buyer && tab === 'queue'" type="button" class="bbtn" :disabled="busy" data-testid="run-scan" @click="scan"><BaseIcon name="packageSearch" :size="16" />Quét Min/Max ngay</button>
        <button type="button" class="bbtn" :disabled="demands.loading.value" @click="refreshAll"><BaseIcon name="refresh" :size="16" />Làm mới</button>
      </div>
    </div>
    <p v-if="demands.error.value" class="bnote error" role="alert">{{ demands.error.value }}</p>
    <p v-if="demands.loading.value && !dq" class="bnote" aria-busy="true">Đang tải…</p>

    <section v-if="tab === 'queue' && dq" id="rpp-queue" role="tabpanel" aria-labelledby="rp-queue">
      <dl class="bstats">
        <div class="bstat"><dt>Chờ kho xác nhận</dt><dd>{{ dq.counts.open }}</dd></div>
        <div class="bstat"><dt>Chờ người mua</dt><dd>{{ dq.counts.verified }}</dd></div>
        <div class="bstat"><dt>Chờ duyệt Air</dt><dd>{{ dq.counts.air }}</dd></div>
        <div class="bstat"><dt>Từ đơn gọi hàng</dt><dd>{{ dq.counts.call_off }}</dd></div>
        <div class="bstat"><dt>Từ Min/Max</dt><dd>{{ dq.counts.min_max }}</dd></div>
      </dl>
      <p v-if="dq.rows.length === 0" class="bempty" data-testid="demand-empty"><strong>Không có nhu cầu mua nào đang mở</strong>Phần thiếu từ đơn gọi hàng và cảnh báo Min/Max sẽ hiện ở đây.</p>
      <div v-else class="btable-wrap">
        <table class="btable" data-testid="demand-queue">
          <thead><tr><th>Nguồn</th><th>Mặt hàng</th><th class="num">Số lượng</th><th>Cần trước</th><th>Lead time</th><th>Trạng thái</th><th>Việc của bạn</th></tr></thead>
          <tbody>
            <tr v-for="d in dq.rows" :key="d.name" :data-source="d.source" :data-status="d.status">
              <td>
                <BaseStatusPill :label="SOURCE[d.source]?.label ?? d.source" :tone="SOURCE[d.source]?.tone ?? 'neutral'" />
                <router-link v-if="d.call_off" class="sub" :to="`/vita/tender/call-offs/${d.call_off}`">Mở đơn gọi</router-link>
              </td>
              <td>{{ d.item_name }}<span class="sub">{{ d.item }} - {{ d.warehouse }}</span></td>
              <td class="num">{{ formatQty(d.qty) }}<span v-if="d.warehouse_verified" class="sub">Tồn thực tế: {{ formatQty(d.verified_qty) }}</span><span v-if="Number(d.moq) > 0" class="sub">MOQ {{ formatQty(d.moq) }}</span></td>
              <td>{{ formatDate(d.required_date) }}</td>
              <td>
                <BaseStatusPill :label="LIGHT[d.light].label" :tone="LIGHT[d.light].tone" />
                <span v-if="d.light !== 'NONE'" class="sub">{{ leadNote(d.mode, d.latest_po_sea) }}</span>
              </td>
              <td><BaseStatusPill :label="DEMAND_STATUS[d.status]?.label ?? d.status" :tone="DEMAND_STATUS[d.status]?.tone ?? 'neutral'" /><span v-if="d.po_reference" class="sub">PO {{ d.po_reference }}</span></td>
              <td>
                <div class="acts">
                  <input
                    v-if="allowedActions(d).some((a) => a.key === 'VERIFY_STOCK')"
                    v-model="verifyQty[d.name]"
                    inputmode="decimal"
                    class="qty"
                    placeholder="Tồn thực tế"
                    :aria-label="`Tồn thực tế của ${d.item}`"
                    autocomplete="off"
                  />
                  <button v-for="a in allowedActions(d)" :key="a.key" type="button" class="bbtn primary" :disabled="busy" :data-action="a.key" :aria-label="`${ACTION_LABEL[a.key]}: ${d.item}`" @click="runDemand(d, a)">{{ ACTION_LABEL[a.key] }}</button>
                  <span v-if="allowedActions(d).length === 0" class="sub" data-testid="waiting">{{ waitingText(d) || DEMAND_WAIT[d.status] || 'Không có việc cho bạn' }}</span>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-else-if="tab === 'rules' && rb" id="rpp-rules" role="tabpanel" aria-labelledby="rp-rules">
      <div v-if="rb.caps.write" class="tab-actions"><button type="button" class="bbtn primary" :disabled="itemChoices.length === 0 && rb.candidates.length === 0" @click="openEdit(null)"><BaseIcon name="create" :size="16" />Thêm quy tắc</button></div>
      <p v-if="rb.rules.length === 0" class="bempty"><strong>Chưa có cấu hình Min/Max</strong>Thêm quy tắc để hệ thống tự cảnh báo khi tồn đạt chuẩn xuống dưới Min.</p>
      <div v-else class="btable-wrap">
        <table class="btable" data-testid="rules-table">
          <thead>
            <tr><th>Mặt hàng</th><th class="num">Min</th><th class="num">Max</th><th class="num">MOQ</th><th>Lead time</th><th class="num">Đạt chuẩn / dự báo</th><th>AI Gợi ý Min/Max</th><th><span class="visually-hidden">Thao tác</span></th></tr>
          </thead>
          <tbody>
            <tr v-for="r in rb.rules" :key="r.name" :data-item="r.item">
              <td>{{ r.item_name }}<span class="sub">{{ r.item }} - {{ r.warehouse }}</span></td>
              <td class="num">{{ formatQty(r.min_qty) }}</td>
              <td class="num">{{ formatQty(r.max_qty) }}</td>
              <td class="num">{{ formatQty(r.moq_qty) }}</td>
              <td>{{ leadText(r) }}<span v-if="r.lead.default" class="sub warn">Đang dùng lead time mặc định</span><BaseStatusPill :label="LIGHT[r.light].label" :tone="LIGHT[r.light].tone" /></td>
              <td class="num">{{ formatQty(r.eligible) }} / {{ formatQty(r.forecast) }}<span v-if="r.below_min" class="sub warn">Dưới Min</span></td>
              <td>
                <template v-if="r.suggestion">
                  <strong>Min {{ formatQty(r.suggestion.min_qty) }} / Max {{ formatQty(r.suggestion.max_qty) }}</strong>
                  <span class="sub">TB {{ formatQty(r.suggestion.mean_weekly) }}/tuần, độ lệch {{ formatQty(r.suggestion.sigma_weekly) }}, {{ r.suggestion.weeks }} tuần dữ liệu</span>
                </template>
                <span v-else class="sub" data-testid="no-suggestion">{{ r.suggestion_note || 'Chưa đủ dữ liệu để gợi ý' }}</span>
              </td>
              <td>
                <div class="acts">
                  <button v-if="r.suggestion && r.can_write" type="button" class="bbtn primary" :disabled="busy || !r.suggestion.changed" :data-apply="r.item" @click="applyRule = r">{{ r.suggestion.changed ? 'Áp dụng' : 'Đã khớp' }}</button>
                  <button v-if="r.can_write" type="button" class="bbtn" @click="openEdit(r)">Sửa</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <BaseConfirmModal
      :open="applyRule !== null"
      title="Áp dụng Min/Max gợi ý"
      :message="applyRule && applyRule.suggestion ? `Đặt ${applyRule.item_name}: Min ${formatQty(applyRule.suggestion.min_qty)}, Max ${formatQty(applyRule.suggestion.max_qty)} (hiện ${formatQty(applyRule.min_qty)} / ${formatQty(applyRule.max_qty)}). Server tính lại từ dữ liệu bán thực tế khi áp dụng.` : ''"
      confirm-label="Áp dụng"
      :busy="busy"
      @confirm="doApply"
      @cancel="applyRule = null"
    />

    <BaseSlideOverDrawer :open="editOpen" title="Cấu hình Min/Max và Lead time" @close="editOpen = false">
      <form class="bform" novalidate @submit.prevent="submitRule">
        <BaseField label="Mặt hàng *" full>
          <select v-model="form.item"><option value="">Chọn mặt hàng</option><option v-for="c in itemChoices" :key="c.item" :value="c.item">{{ c.item_name }} ({{ c.item }})</option></select>
        </BaseField>
        <BaseField label="Kho"><input v-model="form.warehouse" autocomplete="off" /></BaseField>
        <BaseField label="Nhà cung cấp"><input v-model="form.supplier" autocomplete="off" /></BaseField>
        <BaseField label="Chiến lược"><select v-model="form.strategy"><option value="MTS_MIN_MAX">Tồn kho Min/Max</option><option value="MTO_TENDER">Mua theo thầu</option></select></BaseField>
        <BaseField label="Ngày cần hàng"><input v-model="form.required_date" type="date" /></BaseField>
        <BaseField label="Min (điểm đặt hàng)"><input v-model="form.reorder_level" inputmode="decimal" autocomplete="off" /></BaseField>
        <BaseField label="Max"><input v-model="form.max_qty" inputmode="decimal" autocomplete="off" /></BaseField>
        <BaseField label="MOQ nhà cung cấp"><input v-model="form.moq_qty" inputmode="decimal" autocomplete="off" /></BaseField>
        <BaseField label="Hệ số phục vụ Z"><input v-model="form.service_level_z" inputmode="decimal" autocomplete="off" /></BaseField>
        <BaseField label="Lead time sản xuất (ngày)"><input v-model="form.lead_production" inputmode="numeric" autocomplete="off" /></BaseField>
        <BaseField label="Vận chuyển biển (ngày)"><input v-model="form.lead_transit_sea" inputmode="numeric" autocomplete="off" /></BaseField>
        <BaseField label="Vận chuyển air (ngày)"><input v-model="form.lead_transit_air" inputmode="numeric" autocomplete="off" /></BaseField>
        <BaseField label="Hải quan và kiểm định (ngày)"><input v-model="form.lead_customs_qc" inputmode="numeric" autocomplete="off" /></BaseField>
        <BaseField label="Dự phòng (ngày)"><input v-model="form.lead_buffer" inputmode="numeric" autocomplete="off" /></BaseField>
        <p v-if="formError" class="bnote error full" role="alert">{{ formError }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="editOpen = false">Huỷ</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="submitRule">Lưu cấu hình</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.topline { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: var(--space-8) var(--space-16); }
.topline .btabs { margin-bottom: var(--space-12); flex: 1 1 auto; }
.topline .bpage-actions { margin-bottom: var(--space-12); }
.tab-actions { display: flex; justify-content: flex-end; margin-bottom: var(--space-8); }
.sub { display: block; font-size: var(--font-size-12); color: var(--color-text-muted); }
.sub.warn { color: var(--color-semantic-danger-text); }
a.sub { color: var(--color-brand-primary); text-decoration: none; }
a.sub:hover { text-decoration: underline; }
.acts { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-6); }
.qty { width: 110px; font: inherit; font-size: var(--font-size-13); padding: var(--space-4) var(--space-8); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); text-align: right; background: var(--v-bg-page); color: var(--color-text-body); }
.full { grid-column: 1 / -1; }
</style>
