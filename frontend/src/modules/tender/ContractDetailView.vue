<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseField from '../../design-system/BaseField.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { addAnnex, addDocument, applyTerms, extractContract, loadContract, recordDelivery, recordPayment, setDocumentStatus, simulateAnnex, type AnnexSimResult } from './hubApi'
import { ALLOCATION, DOC_STATUS, DOC_TYPE, daysText, formatPct, formatQty, LIGHT } from './hubLogic'
import type { AnnexRow, ContractCallOffRow, ContractTerms, DeliveryRow, LegalDoc, TenderItemRow } from './hubTypes'
import { nonNegative, signedNonZero } from './towerLogic'
import UsageMeter from './UsageMeter.vue'

type Tab = 'items' | 'call_offs' | 'legal' | 'delivery'
const TABS: readonly { key: Tab; label: string }[] = [
  { key: 'items', label: 'Danh mục hàng trúng thầu' },
  { key: 'call_offs', label: 'Đơn gọi hàng' },
  { key: 'legal', label: 'Phụ lục và hồ sơ pháp lý' },
  { key: 'delivery', label: 'Theo dõi giao hàng và công nợ thầu' },
]

const route = useRoute()
const router = useRouter()
const name = computed(() => String(route.params['name'] ?? ''))
const load = useAsync(() => loadContract(name.value), 'Không tải được hợp đồng thầu.')
const c = computed(() => load.data.value)
const tab = ref<Tab>('items')
const busy = ref(false)

async function act(fn: () => Promise<unknown>, ok: string, fallback: string): Promise<boolean> {
  busy.value = true
  const done = await runAction(fn, toastError, fallback)
  busy.value = false
  if (done) {
    toastOk(ok)
    await load.reload()
  }
  return done
}

// ---- Cột bảng
const COLS_ITEMS: TableColumn[] = [
  { key: 'item_name', label: 'Mặt hàng' },
  { key: 'won_qty', label: 'SL trúng', align: 'right' },
  { key: 'called_qty', label: 'Đã gọi', align: 'right' },
  { key: 'remaining', label: 'Còn lại', align: 'right' },
  { key: 'unit_price', label: 'Đơn giá', align: 'right' },
  { key: 'value', label: 'Giá trị trúng thầu', align: 'right' },
  { key: 'stock', label: 'Tồn vật lý / đạt chuẩn', align: 'right' },
]
const COLS_CO: TableColumn[] = [
  { key: 'hospital_doc_ref', label: 'Công văn' },
  { key: 'qty', label: 'Số lượng', align: 'right' },
  { key: 'delivery_date', label: 'Ngày giao' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'allocation_status', label: 'Giữ chỗ' },
  { key: 'sla_risk_level', label: 'Lead time' },
]
const COLS_AN: TableColumn[] = [
  { key: 'annex_no', label: 'Số phụ lục' },
  { key: 'delta_qty', label: 'Điều chỉnh SL', align: 'right' },
  { key: 'signed_on', label: 'Ngày ký' },
  { key: 'note', label: 'Nội dung' },
  { key: 'by', label: 'Người nhập' },
]
const COLS_DOC: TableColumn[] = [
  { key: 'title', label: 'Hồ sơ' },
  { key: 'ref_no', label: 'Số hiệu' },
  { key: 'issued_on', label: 'Ngày cấp' },
  { key: 'expires_on', label: 'Hết hạn' },
  { key: 'status', label: 'Xác minh' },
]
const COLS_DL: TableColumn[] = [
  { key: 'invoice_no', label: 'Hoá đơn' },
  { key: 'delivered_on', label: 'Ngày giao' },
  { key: 'qty', label: 'SL giao', align: 'right' },
  { key: 'amount', label: 'Giá trị', align: 'right' },
  { key: 'due_date', label: 'Hạn thanh toán' },
  { key: 'outstanding', label: 'Còn nợ', align: 'right' },
  { key: 'pay', label: 'Ghi nhận thu' },
]

// ---- Phụ lục
const annex = reactive({ annex_no: '', delta: '', signed_on: '', note: '' })
const annexSim = ref<AnnexSimResult | null>(null)
const annexError = ref<string | null>(null)
const confirmAnnex = ref(false)
function resetAnnexSim(): void {
  annexSim.value = null
  annexError.value = null
}
async function simulateAnnexForm(): Promise<void> {
  resetAnnexSim()
  const d = signedNonZero(annex.delta)
  if (annex.annex_no.trim() === '') return void (annexError.value = 'Nhập số phụ lục')
  if (d === null) return void (annexError.value = 'Điều chỉnh phải là số khác 0 (số âm = giảm hạn mức)')
  busy.value = true
  await runAction(async () => (annexSim.value = await simulateAnnex(name.value, d)), (m) => (annexError.value = m), 'Không mô phỏng được phụ lục.')
  busy.value = false
}
async function saveAnnex(): Promise<void> {
  confirmAnnex.value = false
  const ok = await act(() => addAnnex(name.value, annex.annex_no.trim(), annex.delta.trim(), annex.note.trim(), annex.signed_on), 'Đã lưu phụ lục', 'Không lưu được phụ lục.')
  if (ok) {
    Object.assign(annex, { annex_no: '', delta: '', signed_on: '', note: '' })
    annexSim.value = null
  }
}

// ---- Hồ sơ pháp lý
const doc = reactive({ doc_type: 'BID_DECISION', title: '', ref_no: '', issued_on: '', expires_on: '', status: 'PENDING' })
const docError = ref<string | null>(null)
async function saveDoc(): Promise<void> {
  docError.value = doc.title.trim() === '' ? 'Nhập tên hồ sơ' : null
  if (docError.value !== null) return
  const ok = await act(() => addDocument({ tender: name.value, ...doc, title: doc.title.trim(), ref_no: doc.ref_no.trim() }), 'Đã thêm hồ sơ', 'Không thêm được hồ sơ.')
  if (ok) Object.assign(doc, { title: '', ref_no: '', issued_on: '', expires_on: '', status: 'PENDING' })
}
const verifyDoc = (d: LegalDoc): Promise<boolean> => act(() => setDocumentStatus(d.name, 'VERIFIED'), 'Đã xác minh hồ sơ', 'Không xác minh được hồ sơ.')

// ---- Giao hàng và công nợ
const dl = reactive({ call_off: '', qty: '', amount: '', invoice_no: '', due_date: '', delivered_on: '' })
const dlError = ref<string | null>(null)
const pay = reactive<Record<string, string>>({})
async function saveDelivery(): Promise<void> {
  const q = nonNegative(dl.qty)
  const a = nonNegative(dl.amount)
  dlError.value = dl.call_off === '' ? 'Chọn đơn gọi hàng' : q === null || Number(q) <= 0 ? 'Số lượng giao phải lớn hơn 0' : a === null ? 'Giá trị hoá đơn phải là số không âm' : null
  if (dlError.value !== null || q === null || a === null) return
  const ok = await act(() => recordDelivery({ tender: name.value, call_off: dl.call_off, qty: q, amount: a, invoice_no: dl.invoice_no.trim(), due_date: dl.due_date, delivered_on: dl.delivered_on }), 'Đã ghi nhận giao hàng', 'Không ghi nhận được giao hàng.')
  if (ok) Object.assign(dl, { call_off: '', qty: '', amount: '', invoice_no: '', due_date: '', delivered_on: '' })
}
async function savePayment(r: DeliveryRow): Promise<void> {
  const a = nonNegative(pay[r.name] ?? '')
  if (a === null || Number(a) <= 0) return void toastError('Số tiền thu phải lớn hơn 0')
  const ok = await act(() => recordPayment(r.name, a), 'Đã ghi nhận thanh toán', 'Không ghi nhận được thanh toán.')
  if (ok) pay[r.name] = ''
}

// ---- AI Đọc PDF Thầu
const aiOpen = ref(false)
const aiText = ref('')
const aiTerms = ref<ContractTerms | null>(null)
const aiError = ref<string | null>(null)
async function runExtract(): Promise<void> {
  aiError.value = null
  aiTerms.value = null
  busy.value = true
  await runAction(async () => (aiTerms.value = (await extractContract(name.value, aiText.value)).terms), (m) => (aiError.value = m), 'AI không đọc được nội dung.')
  busy.value = false
}
async function applyAi(): Promise<void> {
  const t = aiTerms.value
  if (t === null) return
  const ok = await act(async () => {
    const r = await applyTerms(name.value, t)
    if (r.items_skipped.length > 0) toastError(`Bỏ qua mặt hàng chưa có trong danh mục: ${r.items_skipped.join(', ')}`)
  }, 'Đã áp dụng điều khoản từ AI', 'Không áp dụng được điều khoản.')
  if (ok) {
    aiOpen.value = false
    aiTerms.value = null
    aiText.value = ''
  }
}
const aiCanRun = computed(() => c.value !== null && c.value.ai.module_on)
const stockText = (r: TenderItemRow): string => `${formatQty(r.physical)} / ${formatQty(r.eligible)}`
const lightOf = (r: ContractCallOffRow): string => (r.sla_risk_level === '' ? 'NONE' : r.sla_risk_level)
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage wide" data-testid="contract-detail">
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload()">Thử lại</button></p>
    <p v-if="load.loading.value && !c" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-if="c">
      <header class="chead" data-testid="contract-header">
        <div class="chead-top">
          <div class="chead-id">
            <router-link class="back" to="/vita/tender/contracts"><BaseIcon name="back" :size="16" />Hợp đồng thầu</router-link>
            <h1>{{ c.hospital || c.tender_name }}</h1>
            <p>{{ c.tender_name }}</p>
          </div>
          <div class="chead-actions">
            <button
              v-if="aiCanRun"
              type="button"
              class="bbtn"
              :disabled="!c.ai.available || !c.caps.write"
              data-testid="ai-read-pdf"
              :title="!c.ai.available ? c.ai.reason : !c.caps.write ? 'Bạn chưa có quyền sửa hợp đồng này' : ''"
              @click="aiOpen = true"
            >
              <BaseIcon name="sparkles" :size="16" />AI Đọc PDF Thầu
            </button>
          </div>
        </div>
        <p v-if="aiCanRun && !c.ai.available" class="ai-reason" data-testid="ai-reason">{{ c.ai.reason }}</p>
        <dl class="chead-facts">
          <div><dt>Số hợp đồng</dt><dd>{{ c.contract_no || '—' }}</dd></div>
          <div><dt>Quyết định trúng thầu</dt><dd>{{ c.bid_decision_no || '—' }}</dd></div>
          <div><dt>Thời hạn</dt><dd>{{ formatDate(c.start_date) }} - {{ formatDate(c.end_date) }}<span class="sub" :class="{ warn: c.expiring_soon }">{{ c.days_left === null ? '' : daysText(c.days_left) }}</span></dd></div>
          <div><dt>Giá trị hợp đồng</dt><dd>{{ formatVnd(c.contract_value) }}</dd></div>
        </dl>
        <div class="chead-badges">
          <BaseStatusPill :status="c.status" />
          <BaseStatusPill :label="c.standard_label" tone="info" data-testid="badge-standard" />
          <BaseStatusPill :label="c.sla_label" tone="neutral" data-testid="badge-sla" />
          <BaseStatusPill v-if="c.expiring_soon" label="Sắp hết hạn hợp đồng" tone="warning" />
        </div>
        <div class="chead-progress">
          <UsageMeter :pct="c.quota.usage_pct" :tone="c.tone" :label="`Đã gọi ${formatPct(c.quota.usage_pct)} hạn mức`" />
          <span class="sub">Đã gọi {{ formatQty(c.called_qty) }} / hiệu lực {{ formatQty(c.quota.effective) }} ({{ formatPct(c.quota.usage_pct) }}). Còn gọi được tối đa {{ formatQty(c.quota.remaining_max) }} kể cả dung sai {{ formatQty(c.tolerance_percent) }}%.</span>
        </div>
      </header>

      <div class="btabs" role="tablist" aria-label="Nội dung hợp đồng">
        <button v-for="t in TABS" :id="`ct-${t.key}`" :key="t.key" type="button" class="btab" role="tab" :aria-selected="tab === t.key" :aria-controls="`ctp-${t.key}`" @click="tab = t.key">
          {{ t.label }}
        </button>
      </div>

      <section v-if="tab === 'items'" id="ctp-items" role="tabpanel" aria-labelledby="ct-items">
        <BaseDataTable :columns="COLS_ITEMS" :rows="c.items" :row-key="(r: TenderItemRow) => r.name" empty-title="Chưa có danh mục hàng trúng thầu" empty-text="Dùng AI Đọc PDF Thầu hoặc nhập danh mục khi tạo hợp đồng.">
          <template #cell-item_name="{ row }">{{ row.item_name }}<span class="sub">{{ row.item }}</span></template>
          <template #cell-won_qty="{ row }">{{ formatQty(row.won_qty) }}</template>
          <template #cell-called_qty="{ row }">{{ formatQty(row.called_qty) }}</template>
          <template #cell-remaining="{ row }">{{ formatQty(row.remaining) }}</template>
          <template #cell-unit_price="{ row }">{{ formatVnd(row.unit_price) }}</template>
          <template #cell-value="{ row }">{{ formatVnd(row.value) }}</template>
          <template #cell-stock="{ row }">{{ stockText(row) }}<span v-if="row.eligible_short" class="sub warn">Hàng đạt chuẩn Date không đủ phần còn lại</span></template>
        </BaseDataTable>
      </section>

      <section v-else-if="tab === 'call_offs'" id="ctp-call_offs" role="tabpanel" aria-labelledby="ct-call_offs">
        <div class="tab-actions"><router-link v-if="c.caps.create" class="bbtn primary" to="/vita/tender/call-offs/new"><BaseIcon name="create" :size="16" />Tạo đơn gọi hàng</router-link></div>
        <BaseDataTable :columns="COLS_CO" :rows="c.call_offs" :row-key="(r: ContractCallOffRow) => r.name" clickable empty-title="Chưa có đơn gọi hàng" @row-click="(r: ContractCallOffRow) => router.push(`/vita/tender/call-offs/${r.name}`)">
          <template #cell-hospital_doc_ref="{ row }">{{ row.hospital_doc_ref || row.name }}</template>
          <template #cell-qty="{ row }">{{ formatQty(row.qty) }}<span v-if="Number(row.shortage) > 0" class="sub warn">Thiếu {{ formatQty(row.shortage) }}</span></template>
          <template #cell-delivery_date="{ row }">{{ formatDate(row.delivery_date) }}</template>
          <template #cell-status="{ row }"><BaseStatusPill :status="row.status" /></template>
          <template #cell-allocation_status="{ row }"><BaseStatusPill :label="ALLOCATION[row.allocation_status]?.label ?? row.allocation_status" :tone="ALLOCATION[row.allocation_status]?.tone ?? 'neutral'" /></template>
          <template #cell-sla_risk_level="{ row }"><BaseStatusPill :label="LIGHT[lightOf(row) as keyof typeof LIGHT].label" :tone="LIGHT[lightOf(row) as keyof typeof LIGHT].tone" /></template>
        </BaseDataTable>
      </section>

      <section v-else-if="tab === 'legal'" id="ctp-legal" role="tabpanel" aria-labelledby="ct-legal">
        <span class="blabel first">Phụ lục hợp đồng</span>
        <form v-if="c.caps.write" class="bform annex-form" novalidate @submit.prevent="simulateAnnexForm">
          <BaseField label="Số phụ lục *"><input v-model="annex.annex_no" autocomplete="off" @input="resetAnnexSim" /></BaseField>
          <BaseField label="Điều chỉnh số lượng * (âm = giảm)"><input v-model="annex.delta" inputmode="decimal" autocomplete="off" @input="resetAnnexSim" /></BaseField>
          <BaseField label="Ngày ký"><input v-model="annex.signed_on" type="date" /></BaseField>
          <BaseField label="Nội dung"><input v-model="annex.note" autocomplete="off" /></BaseField>
          <p v-if="annexError" class="bnote error full" role="alert">{{ annexError }}</p>
          <div v-if="annexSim" class="bnote full" role="status" data-testid="annex-sim">
            Sau phụ lục: hiệu lực <strong>{{ formatQty(annexSim.effective) }}</strong>, tối đa <strong>{{ formatQty(annexSim.max_allowed) }}</strong>, còn gọi được <strong>{{ formatQty(annexSim.remaining_max) }}</strong> ({{ formatPct(annexSim.usage_pct) }} đã dùng).
          </div>
          <div class="bfield full row-actions">
            <button type="submit" class="bbtn" :disabled="busy">Mô phỏng</button>
            <button type="button" class="bbtn primary" :disabled="busy || annexSim === null" @click="confirmAnnex = true">Lưu phụ lục</button>
          </div>
        </form>
        <BaseDataTable :columns="COLS_AN" :rows="c.annexes" :row-key="(r: AnnexRow) => r.name" empty-title="Chưa có phụ lục">
          <template #cell-delta_qty="{ row }"><BaseStatusPill :label="(Number(row.delta_qty) > 0 ? '+' : '') + formatQty(row.delta_qty)" :tone="Number(row.delta_qty) > 0 ? 'success' : 'warning'" /></template>
          <template #cell-signed_on="{ row }">{{ formatDate(row.signed_on) }}</template>
        </BaseDataTable>

        <span class="blabel">Hồ sơ pháp lý</span>
        <form v-if="c.caps.write" class="bform doc-form" novalidate @submit.prevent="saveDoc">
          <BaseField label="Loại hồ sơ"><select v-model="doc.doc_type"><option v-for="(t, k) in DOC_TYPE" :key="k" :value="k">{{ t }}</option></select></BaseField>
          <BaseField label="Tên hồ sơ *"><input v-model="doc.title" autocomplete="off" /></BaseField>
          <BaseField label="Số hiệu"><input v-model="doc.ref_no" autocomplete="off" /></BaseField>
          <BaseField label="Tình trạng xác minh"><select v-model="doc.status"><option v-for="(t, k) in DOC_STATUS" :key="k" :value="k">{{ t.label }}</option></select></BaseField>
          <BaseField label="Ngày cấp"><input v-model="doc.issued_on" type="date" /></BaseField>
          <BaseField label="Ngày hết hạn"><input v-model="doc.expires_on" type="date" /></BaseField>
          <p v-if="docError" class="bnote error full" role="alert">{{ docError }}</p>
          <div class="bfield full row-actions"><button type="submit" class="bbtn primary" :disabled="busy">Thêm hồ sơ</button></div>
        </form>
        <BaseDataTable :columns="COLS_DOC" :rows="c.documents" :row-key="(r: LegalDoc) => r.name" empty-title="Chưa có hồ sơ pháp lý">
          <template #cell-title="{ row }">{{ row.title }}<span class="sub">{{ DOC_TYPE[row.doc_type] ?? row.doc_type }}</span></template>
          <template #cell-issued_on="{ row }">{{ formatDate(row.issued_on) }}</template>
          <template #cell-expires_on="{ row }">{{ formatDate(row.expires_on) }}<span v-if="row.expired" class="sub warn">Đã hết hạn</span></template>
          <template #cell-status="{ row }">
            <BaseStatusPill :label="DOC_STATUS[row.status]?.label ?? row.status" :tone="DOC_STATUS[row.status]?.tone ?? 'neutral'" />
            <button v-if="c.caps.write && row.status !== 'VERIFIED'" type="button" class="bbtn ghost" :disabled="busy" :aria-label="`Xác minh hồ sơ ${row.title}`" @click.stop="verifyDoc(row)">Xác minh</button>
          </template>
        </BaseDataTable>
      </section>

      <section v-else id="ctp-delivery" role="tabpanel" aria-labelledby="ct-delivery">
        <dl class="bstats" data-testid="debt-stats">
          <div class="bstat"><dt>Đã giao</dt><dd>{{ formatQty(c.debt.delivered_qty) }}</dd></div>
          <div class="bstat"><dt>Đã xuất hoá đơn</dt><dd class="sm">{{ formatVnd(c.debt.billed) }}</dd></div>
          <div class="bstat"><dt>Đã thu</dt><dd class="sm">{{ formatVnd(c.debt.paid) }}</dd></div>
          <div class="bstat"><dt>Còn nợ</dt><dd class="sm">{{ formatVnd(c.debt.outstanding) }}</dd></div>
          <div class="bstat" :class="{ danger: Number(c.debt.overdue) > 0 }"><dt>Quá hạn</dt><dd class="sm">{{ formatVnd(c.debt.overdue) }}</dd></div>
        </dl>
        <form v-if="c.caps.write" class="bform dl-form" novalidate @submit.prevent="saveDelivery">
          <BaseField label="Đơn gọi hàng *"><select v-model="dl.call_off"><option value="">Chọn đơn</option><option v-for="o in c.call_offs" :key="o.name" :value="o.name">{{ o.hospital_doc_ref || o.name }} ({{ formatQty(o.qty) }})</option></select></BaseField>
          <BaseField label="Số lượng giao *"><input v-model="dl.qty" inputmode="decimal" autocomplete="off" /></BaseField>
          <BaseField label="Giá trị hoá đơn (đồng) *"><input v-model="dl.amount" inputmode="numeric" autocomplete="off" /></BaseField>
          <BaseField label="Số hoá đơn"><input v-model="dl.invoice_no" autocomplete="off" /></BaseField>
          <BaseField label="Ngày giao"><input v-model="dl.delivered_on" type="date" /></BaseField>
          <BaseField label="Hạn thanh toán"><input v-model="dl.due_date" type="date" /></BaseField>
          <p v-if="dlError" class="bnote error full" role="alert">{{ dlError }}</p>
          <div class="bfield full row-actions"><button type="submit" class="bbtn primary" :disabled="busy">Ghi nhận giao hàng</button></div>
        </form>
        <BaseDataTable :columns="COLS_DL" :rows="c.deliveries" :row-key="(r: DeliveryRow) => r.name" empty-title="Chưa ghi nhận lần giao hàng nào">
          <template #cell-invoice_no="{ row }">{{ row.invoice_no || '—' }}</template>
          <template #cell-delivered_on="{ row }">{{ formatDate(row.delivered_on) }}</template>
          <template #cell-qty="{ row }">{{ formatQty(row.qty) }}</template>
          <template #cell-amount="{ row }">{{ formatVnd(row.amount) }}</template>
          <template #cell-due_date="{ row }">{{ formatDate(row.due_date) }}<span v-if="row.overdue_days > 0" class="sub warn">Quá hạn {{ row.overdue_days }} ngày</span></template>
          <template #cell-outstanding="{ row }">{{ formatVnd(row.outstanding) }}</template>
          <template #cell-pay="{ row }">
            <span v-if="Number(row.outstanding) <= 0" class="sub">Đã thanh toán đủ</span>
            <span v-else-if="c.caps.write" class="pay">
              <input v-model="pay[row.name]" inputmode="numeric" :aria-label="`Số tiền thu cho hoá đơn ${row.invoice_no || row.name}`" autocomplete="off" @click.stop />
              <button type="button" class="bbtn" :disabled="busy" @click.stop="savePayment(row)">Ghi thu</button>
            </span>
            <span v-else class="sub">Chỉ xem</span>
          </template>
        </BaseDataTable>
      </section>
    </template>

    <BaseConfirmModal :open="confirmAnnex" title="Lưu phụ lục" :message="`Ghi phụ lục ${annex.annex_no} điều chỉnh ${annex.delta} vào hợp đồng? Hạn mức hiệu lực đổi ngay.`" confirm-label="Lưu phụ lục" :busy="busy" @confirm="saveAnnex" @cancel="confirmAnnex = false" />

    <BaseSlideOverDrawer :open="aiOpen" title="AI Đọc PDF Thầu" @close="aiOpen = false">
      <p class="bnote">AI chỉ đề xuất điều khoản. Bạn xem lại từng dòng rồi mới áp dụng; mặt hàng chưa có trong danh mục sẽ bị bỏ qua.</p>
      <BaseField label="Nội dung văn bản trích từ PDF thầu" full><textarea v-model="aiText" rows="8" placeholder="Dán nội dung hợp đồng hoặc quyết định trúng thầu" /></BaseField>
      <p v-if="aiError" class="bnote error" role="alert">{{ aiError }}</p>
      <div v-if="aiTerms" class="ai-result" data-testid="ai-terms">
        <dl class="bstats">
          <div class="bstat"><dt>Số hợp đồng</dt><dd class="sm">{{ aiTerms.contract_no || '—' }}</dd></div>
          <div class="bstat"><dt>Hiệu lực</dt><dd class="sm">{{ formatDate(aiTerms.start_date) }} - {{ formatDate(aiTerms.end_date) }}</dd></div>
          <div class="bstat"><dt>Date tối thiểu</dt><dd class="sm">{{ aiTerms.min_shelf_life_months || '—' }} tháng, {{ aiTerms.min_shelf_life_ratio || '—' }} vòng đời</dd></div>
          <div class="bstat"><dt>SLA giao</dt><dd class="sm">{{ aiTerms.delivery_sla_days || '—' }} ngày</dd></div>
        </dl>
        <ul class="ai-items"><li v-for="i in aiTerms.items" :key="i.item"><strong>{{ i.item }}</strong> SL {{ formatQty(i.qty) }}, giá {{ formatVnd(i.unit_price) }} <BaseStatusPill :label="i.matched ? 'Có trong danh mục' : 'Chưa có trong danh mục'" :tone="i.matched ? 'success' : 'warning'" /></li></ul>
      </div>
      <template #footer>
        <button type="button" class="bbtn" :disabled="busy || aiText.trim() === ''" data-testid="ai-extract-run" @click="runExtract">Phân tích</button>
        <button type="button" class="bbtn primary" :disabled="busy || aiTerms === null" @click="applyAi">Áp dụng đề xuất</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.chead { position: sticky; top: 0; z-index: 5; display: grid; gap: var(--space-8); padding: var(--space-12) 0 var(--space-12); margin-bottom: var(--space-12); background: var(--v-bg-page); border-bottom: 1px solid var(--color-border-subtle); }
.chead-top { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: var(--space-12); }
.chead-id { min-width: 0; }
.chead-id h1 { margin: 0; font-size: var(--font-size-20); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.chead-id p { margin: 0; color: var(--color-text-muted); font-size: var(--font-size-13); }
.back { display: inline-flex; align-items: center; gap: var(--space-4); font-size: var(--font-size-12); color: var(--color-brand-primary); text-decoration: none; margin-bottom: var(--space-4); }
.back:hover { text-decoration: underline; }
.chead-facts { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-12); margin: 0; }
.chead-facts dt { font-size: var(--font-size-11); text-transform: uppercase; color: var(--color-text-subtle); }
.chead-facts dd { margin: 0; font-size: var(--font-size-14); color: var(--color-text-strong); overflow-wrap: anywhere; }
.chead-badges { display: flex; flex-wrap: wrap; gap: var(--space-6); }
.chead-progress { display: grid; gap: var(--space-4); }
.ai-reason { margin: 0; font-size: var(--font-size-12); color: var(--color-text-muted); }
.sub { display: block; font-size: var(--font-size-12); color: var(--color-text-muted); }
.sub.warn { color: var(--color-semantic-danger-text); }
.sm { font-size: var(--font-size-16); }
.bstat.danger dd { color: var(--color-semantic-danger-text); }
.tab-actions { display: flex; justify-content: flex-end; margin-bottom: var(--space-8); }
.blabel.first { margin-top: 0; }
.annex-form, .doc-form, .dl-form { margin: var(--space-12) 0 var(--space-16); }
.full { grid-column: 1 / -1; }
.row-actions { flex-direction: row; gap: var(--space-8); }
.pay { display: inline-flex; gap: var(--space-6); align-items: center; }
.pay input { width: 120px; font: inherit; font-size: var(--font-size-13); padding: var(--space-4) var(--space-8); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); text-align: right; background: var(--v-bg-page); color: var(--color-text-body); }
.ai-result { display: grid; gap: var(--space-8); margin-top: var(--space-12); }
.ai-items { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-6); font-size: var(--font-size-13); }
.bfield textarea { width: 100%; }
@media (max-width: 768px) { .chead-facts { grid-template-columns: repeat(2, minmax(0, 1fr)); } .chead { position: static; } }
</style>
