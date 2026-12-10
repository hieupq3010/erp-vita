<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseMoneyInput from '../../design-system/BaseMoneyInput.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import {
  RECEIPT_STATUS,
  RESIDUAL_LABEL,
  RESIDUAL_OPTIONS,
  WEBHOOK_PATHS,
  allocationProblem,
  bankEventList,
  receiptAllocate,
  receiptCandidates,
  receiptHoldRemainder,
  receiptList,
  receiptReleaseRemainder,
  receiptUnallocate,
  receiptUpdateAllocation,
  wholeVnd,
  type AllocationRow,
  type BankEvent,
  type Candidate,
  type ReceiptRow,
} from './paymentsApi'

const RECEIPT_COLUMNS = [
  { key: 'name', label: 'Phiếu thu' },
  { key: 'posting_date', label: 'Ngày' },
  { key: 'amount', label: 'Số tiền', align: 'right' as const },
  { key: 'allocated', label: 'Đã đối chiếu', align: 'right' as const },
  { key: 'remaining', label: 'Còn lại', align: 'right' as const },
  { key: 'status', label: 'Trạng thái' },
  { key: 'actions', label: '' },
]
const EVENT_COLUMNS = [
  { key: 'creation', label: 'Nhận lúc' },
  { key: 'provider', label: 'Nhà cung cấp' },
  { key: 'amount', label: 'Số tiền', align: 'right' as const },
  { key: 'content', label: 'Nội dung' },
  { key: 'pay_code', label: 'Mã thanh toán' },
  { key: 'book', label: 'Sổ quỹ' },
]
const FILTERS = [
  { id: '', label: 'Tất cả' },
  { id: 'UNRECONCILED', label: 'Chưa đối chiếu' },
  { id: 'PARTIAL', label: 'Một phần' },
  { id: 'RECONCILED', label: 'Đã đối chiếu' },
] as const

const tab = ref<'receipts' | 'events'>('receipts')
const rows = ref<ReceiptRow[]>([])
const remainingTotal = ref('0')
const events = ref<BankEvent[]>([])
const filter = ref('')
const loading = ref(false)
const busy = ref(false)

const openId = ref<string | null>(null)
const candidates = ref<Candidate[]>([])
const refKind = ref<'Sales Invoice' | 'Sales Order'>('Sales Invoice')
const refName = ref('')
const amount = ref('')
const touched = ref(false)
const editing = ref<string | null>(null)
const editAmount = ref('')
const residual = ref('DEPOSIT')
const residualNote = ref('')

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'write'))
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'create'))
const current = computed(() => rows.value.find((r) => r.name === openId.value) ?? null)
const problem = computed(() => allocationProblem({ ref: refName.value, amount: amount.value, remaining: current.value?.remaining ?? '0' }))

async function load(): Promise<void> {
  loading.value = true
  try {
    if (tab.value === 'receipts') {
      const r = await receiptList('', filter.value)
      rows.value = r.items
      remainingTotal.value = r.remaining_total
    } else {
      events.value = await bankEventList()
    }
  } catch (e) {
    toastError(describeError(e, 'Không tải được dữ liệu.'))
  } finally {
    loading.value = false
  }
}
async function openRow(r: ReceiptRow): Promise<void> {
  openId.value = r.name
  touched.value = false
  refName.value = ''
  amount.value = wholeVnd(r.remaining)
  editing.value = null
  try {
    candidates.value = await receiptCandidates(r.name)
  } catch (e) {
    candidates.value = []
    toastError(describeError(e, 'Không tải được gợi ý chứng từ.'))
  }
}
function pick(c: Candidate): void {
  refKind.value = c.ref_doctype
  refName.value = c.ref_name
  const rest = wholeVnd(c.outstanding)
  const mine = wholeVnd(current.value?.remaining ?? '0')
  amount.value = rest !== '' && mine !== '' ? (BigInt(rest) < BigInt(mine) ? rest : mine) : amount.value
}
async function act(label: string, fn: () => Promise<unknown>): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(label)
    await load()
  } catch (e) {
    toastError(describeError(e, 'Thao tác không thành công.'))
  } finally {
    busy.value = false
  }
}
async function allocate(): Promise<void> {
  touched.value = true
  const r = current.value
  if (r === null || problem.value !== null) return
  await act('Đã đối chiếu', () => receiptAllocate(r.name, refKind.value, refName.value.trim(), amount.value))
  refName.value = ''
  amount.value = wholeVnd(current.value?.remaining ?? '0')
  touched.value = false
}
function startEdit(a: AllocationRow): void {
  editing.value = a.name
  editAmount.value = wholeVnd(a.amount)
}
async function saveEdit(): Promise<void> {
  const name = editing.value
  if (name === null || !/^\d+$/.test(editAmount.value) || BigInt(editAmount.value) <= 0n) return
  await act('Đã sửa đối chiếu', () => receiptUpdateAllocation(name, editAmount.value))
  editing.value = null
}
const remove = (a: AllocationRow): Promise<void> => act('Đã bỏ đối chiếu', () => receiptUnallocate(a.name))
const hold = (r: ReceiptRow): Promise<void> => act('Đã ghi nhận phần dư', () => receiptHoldRemainder(r.name, residual.value, residualNote.value))
const release = (r: ReceiptRow): Promise<void> => act('Đã bỏ xử lý phần dư', () => receiptReleaseRemainder(r.name))

watch([filter, tab], () => void load())
onMounted(() => void load())
</script>

<template>
  <div class="bpage" data-testid="receipts-view">
    <BasePageHeader title="Đối chiếu phiếu thu" subtitle="Gắn từng khoản tiền vào hóa đơn hoặc đơn bán; phần dư giữ làm cọc, treo, hoàn hoặc thu nhập khác. Giao dịch từ SePay/Casso về qua webhook." />

    <div class="bchips" role="group" aria-label="Chế độ xem">
      <button type="button" class="bchip" :aria-pressed="tab === 'receipts'" data-testid="tab-receipts" @click="tab = 'receipts'">Phiếu thu</button>
      <button type="button" class="bchip" :aria-pressed="tab === 'events'" data-testid="tab-events" @click="tab = 'events'">Giao dịch webhook ngân hàng</button>
    </div>

    <template v-if="tab === 'receipts'">
      <dl class="bstats" aria-label="Tổng hợp">
        <div class="bstat"><dt>Phiếu thu hiển thị</dt><dd>{{ rows.length }}</dd></div>
        <div class="bstat"><dt>Tổng còn chưa đối chiếu</dt><dd data-testid="stat-remaining">{{ formatVnd(remainingTotal) }}</dd></div>
      </dl>
      <div class="bchips" role="group" aria-label="Lọc theo trạng thái">
        <button v-for="f in FILTERS" :key="f.id" type="button" class="bchip" :aria-pressed="filter === f.id" @click="filter = f.id">{{ f.label }}</button>
      </div>
      <BaseDataTable :columns="RECEIPT_COLUMNS" :rows="rows" :row-key="(r: ReceiptRow) => r.name" :loading="loading" empty-title="Không có phiếu thu" empty-text="Phiếu thu xuất hiện khi ghi sổ quỹ hoặc khi ngân hàng báo có.">
        <template #cell-name="{ row }"><strong>{{ row.name.length > 22 ? row.name.slice(0, 10) + '…' : row.name }}</strong><span class="hint rc-sub">{{ row.book }}</span></template>
        <template #cell-posting_date="{ row }">{{ formatDate(row.posting_date) }}</template>
        <template #cell-amount="{ row }">{{ formatVnd(row.amount) }}</template>
        <template #cell-allocated="{ row }">{{ formatVnd(row.allocated) }}</template>
        <template #cell-remaining="{ row }">{{ formatVnd(row.remaining) }}<span v-if="row.residual_status" class="hint"> · {{ RESIDUAL_LABEL[row.residual_status as keyof typeof RESIDUAL_LABEL] }}</span></template>
        <template #cell-status="{ row }"><BaseStatusPill :label="RECEIPT_STATUS[row.status as ReceiptRow['status']].label" :tone="RECEIPT_STATUS[row.status as ReceiptRow['status']].tone" /></template>
        <template #cell-actions="{ row }"><button type="button" class="bbtn" data-testid="receipt-open" @click="openRow(row)">Đối chiếu</button></template>
      </BaseDataTable>
    </template>

    <template v-else>
      <p class="bnote" data-testid="webhook-info">
        Khai báo trên SePay: <code>{{ WEBHOOK_PATHS.sepay }}</code> (kiểu xác thực API Key). Trên Casso: <code>{{ WEBHOOK_PATHS.casso }}</code> (chữ ký webhook). Khóa bí mật cấu hình trên máy chủ, không nhập ở đây.
      </p>
      <BaseDataTable :columns="EVENT_COLUMNS" :rows="events" :row-key="(r: BankEvent) => r.name" :loading="loading" empty-title="Chưa nhận giao dịch nào" empty-text="Mỗi giao dịch ngân hàng báo có được ghi sổ đúng một lần.">
        <template #cell-creation="{ row }">{{ formatDate(row.creation, true) }}</template>
        <template #cell-amount="{ row }">{{ formatVnd(row.amount) }}</template>
        <template #cell-pay_code="{ row }">{{ row.pay_code || row.so_name || '—' }}</template>
      </BaseDataTable>
    </template>

    <BaseSlideOverDrawer :open="current !== null" title="Đối chiếu phiếu thu" @close="openId = null">
      <template v-if="current">
        <p class="bnote" aria-live="polite">
          {{ formatVnd(current.amount) }} · đã đối chiếu {{ formatVnd(current.allocated) }} · còn lại <strong data-testid="receipt-remaining">{{ formatVnd(current.remaining) }}</strong>
          <span v-if="current.residual_status"> · {{ RESIDUAL_LABEL[current.residual_status as keyof typeof RESIDUAL_LABEL] }}</span>
        </p>
        <p v-if="current.ref" class="hint">{{ current.ref }}</p>

        <h3 class="rc-h">Các khoản đã đối chiếu</h3>
        <p v-if="current.allocations.length === 0" class="hint">Chưa có khoản nào.</p>
        <ul class="rc-list">
          <li v-for="a in current.allocations" :key="a.name" data-testid="alloc-row">
            <span>{{ a.ref_doctype === 'Sales Invoice' ? 'Hóa đơn' : 'Đơn bán' }} <strong>{{ a.ref_name }}</strong></span>
            <template v-if="editing === a.name">
              <BaseMoneyInput v-model="editAmount" label="Số tiền mới" />
              <button type="button" class="bbtn primary" :disabled="busy" data-testid="alloc-save" @click="saveEdit">Lưu</button>
              <button type="button" class="bbtn" @click="editing = null">Huỷ</button>
            </template>
            <template v-else>
              <span>{{ formatVnd(a.amount) }}</span>
              <span v-if="canWrite" class="rc-actions">
                <button type="button" class="bbtn" data-testid="alloc-edit" @click="startEdit(a)">Sửa</button>
                <button type="button" class="bbtn danger" :disabled="busy" data-testid="alloc-remove" @click="remove(a)">Bỏ</button>
              </span>
            </template>
          </li>
        </ul>

        <template v-if="canCreate && !current.residual_status">
          <h3 class="rc-h">Thêm đối chiếu</h3>
          <div v-if="candidates.length > 0" class="bchips" role="group" aria-label="Gợi ý hóa đơn còn nợ">
            <button v-for="c in candidates" :key="c.ref_name" type="button" class="bchip" :aria-pressed="refName === c.ref_name" @click="pick(c)">{{ c.ref_name }} · {{ formatVnd(c.outstanding) }}</button>
          </div>
          <form class="bform rc-form" novalidate @submit.prevent="allocate">
            <div class="bfield">
              <label for="rc-kind">Loại chứng từ</label>
              <select id="rc-kind" v-model="refKind"><option value="Sales Invoice">Hóa đơn bán</option><option value="Sales Order">Đơn bán</option></select>
            </div>
            <div class="bfield"><label for="rc-ref">Số chứng từ</label><input id="rc-ref" v-model="refName" autocomplete="off" /></div>
            <div class="bfield full"><BaseMoneyInput v-model="amount" label="Số tiền đối chiếu" /></div>
            <p v-if="touched && problem" class="bnote error full" role="alert">{{ problem }}</p>
            <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy" data-testid="alloc-add">Đối chiếu</button></div>
          </form>
        </template>

        <template v-if="canWrite">
          <h3 class="rc-h">Phần dư</h3>
          <div v-if="current.residual_status" class="rc-resid">
            <p class="hint">{{ RESIDUAL_LABEL[current.residual_status as keyof typeof RESIDUAL_LABEL] }}{{ current.residual_note ? ` — ${current.residual_note}` : '' }}</p>
            <button type="button" class="bbtn" :disabled="busy" data-testid="residual-release" @click="release(current)">Bỏ xử lý phần dư</button>
          </div>
          <form v-else class="bform rc-form" novalidate @submit.prevent="hold(current)">
            <div class="bfield">
              <label for="rc-res">Xử lý phần còn lại</label>
              <select id="rc-res" v-model="residual"><option v-for="o in RESIDUAL_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option></select>
            </div>
            <div class="bfield"><label for="rc-note">Ghi chú</label><input id="rc-note" v-model="residualNote" autocomplete="off" /></div>
            <div class="bfield full"><button type="submit" class="bbtn" :disabled="busy || wholeVnd(current.remaining) === '' || BigInt(wholeVnd(current.remaining)) <= 1n" data-testid="residual-hold">Ghi nhận phần dư</button></div>
          </form>
        </template>
      </template>
      <template #footer><button type="button" class="bbtn" @click="openId = null">Đóng</button></template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.rc-sub { display: block; }
.rc-h { margin: var(--space-16) 0 var(--space-8); font-size: var(--font-size-14); font-weight: var(--font-weight-semibold); }
.rc-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.rc-list li { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-8); padding: var(--space-8) var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.rc-actions { display: inline-flex; gap: var(--space-6); }
.rc-form { margin-top: var(--space-8); }
.rc-resid { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-12); }
code { font-size: var(--font-size-12); word-break: break-all; }
</style>
