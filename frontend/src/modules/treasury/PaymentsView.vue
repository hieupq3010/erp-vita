<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseBottomSheet from '../../design-system/BaseBottomSheet.vue'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseMoneyInput from '../../design-system/BaseMoneyInput.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import {
  VOUCHER_STATUS,
  voucherCancel,
  voucherCreate,
  voucherDecide,
  voucherList,
  voucherOptions,
  voucherProblem,
  voucherSubmit,
  type VoucherList,
  type VoucherOptions,
  type VoucherRow,
} from './paymentsApi'

const COLUMNS = [
  { key: 'name', label: 'Phiếu' },
  { key: 'payee', label: 'Người nhận' },
  { key: 'book', label: 'Sổ quỹ' },
  { key: 'amount', label: 'Số tiền', align: 'right' as const },
  { key: 'status', label: 'Trạng thái' },
  { key: 'creator', label: 'Người lập' },
  { key: 'actions', label: '' },
]
const FILTERS = [
  { id: '', label: 'Tất cả' },
  { id: 'DRAFT', label: 'Nháp' },
  { id: 'PENDING_APPROVAL', label: 'Chờ duyệt' },
  { id: 'PAID', label: 'Đã chi' },
  { id: 'REJECTED', label: 'Từ chối' },
] as const

const data = ref<VoucherList>({ items: [], summary: { pending_count: 0, pending_amount: '0', paid_count: 0, paid_amount: '0' }, threshold: '0' })
const options = ref<VoucherOptions>({ books: [], threshold: '0' })
const filter = ref('')
const loading = ref(false)
const busy = ref(false)

const creating = ref(false)
const book = ref('')
const payee = ref('')
const amount = ref('')
const category = ref('')
const purpose = ref('')
const shipReimbursed = ref(false)
const touched = ref(false)
const idemKey = ref('')

const rejecting = ref<VoucherRow | null>(null)
const reason = ref('')

const me = computed(() => session.data?.user ?? '')
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'create'))
const canApprove = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'approve'))
const problem = computed(() => voucherProblem({ book: book.value, payee: payee.value, amount: amount.value }))
const needsApproval = computed(() => /^\d+$/.test(amount.value) && BigInt(amount.value) >= BigInt(wholeThreshold.value))
const wholeThreshold = computed(() => (options.value.threshold.split('.')[0] ?? '0') || '0')

async function load(): Promise<void> {
  loading.value = true
  try {
    data.value = await voucherList(filter.value)
  } catch (e) {
    toastError(describeError(e, 'Không tải được phiếu chi.'))
  } finally {
    loading.value = false
  }
}
async function openCreate(): Promise<void> {
  touched.value = false
  try {
    options.value = await voucherOptions()
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách sổ quỹ.'))
    return
  }
  idemKey.value = crypto.randomUUID()
  book.value = options.value.books[0]?.value ?? ''
  creating.value = true
}
async function create(): Promise<void> {
  touched.value = true
  if (problem.value !== null) return
  busy.value = true
  try {
    const r = await voucherCreate({ book: book.value, payee: payee.value, amount: amount.value, purpose: purpose.value, category: category.value, ship_reimbursed: shipReimbursed.value, idempotency_key: idemKey.value })
    toastOk(`Đã lập phiếu ${r.name}`)
    creating.value = false
    payee.value = amount.value = category.value = purpose.value = ''
    shipReimbursed.value = false
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không lập được phiếu chi.'))
  } finally {
    busy.value = false
  }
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
const submitIt = (v: VoucherRow): Promise<void> => act('Đã gửi phiếu', () => voucherSubmit(v.name))
const approveIt = (v: VoucherRow): Promise<void> => act('Đã duyệt và ghi sổ quỹ', () => voucherDecide(v.name, true, ''))
const cancelling = ref<VoucherRow | null>(null)
async function cancelIt(): Promise<void> {
  const v = cancelling.value
  if (v === null) return
  await act('Đã huỷ phiếu', () => voucherCancel(v.name))
  cancelling.value = null
}
async function rejectIt(): Promise<void> {
  const v = rejecting.value
  if (v === null || reason.value.trim() === '') return
  await act('Đã từ chối phiếu', () => voucherDecide(v.name, false, reason.value.trim()))
  rejecting.value = null
  reason.value = ''
}

watch(filter, () => void load())
onMounted(() => void load())
</script>

<template>
  <div class="bpage" data-testid="payments-view">
    <BasePageHeader title="Phiếu chi" subtitle="Lập phiếu chi: dưới ngưỡng chi ngay và ghi sổ quỹ, từ ngưỡng chờ người có quyền duyệt (không tự duyệt phiếu của mình).">
      <template #actions>
        <button v-if="canCreate" type="button" class="bbtn primary" data-testid="voucher-new" @click="openCreate">Lập phiếu chi</button>
      </template>
    </BasePageHeader>

    <dl class="bstats" aria-label="Tổng hợp phiếu chi">
      <div class="bstat"><dt>Chờ duyệt</dt><dd data-testid="stat-pending">{{ data.summary.pending_count }}</dd><span class="hint">{{ formatVnd(data.summary.pending_amount) }}</span></div>
      <div class="bstat"><dt>Đã chi</dt><dd>{{ data.summary.paid_count }}</dd><span class="hint">{{ formatVnd(data.summary.paid_amount) }}</span></div>
      <div class="bstat"><dt>Ngưỡng duyệt</dt><dd>{{ formatVnd(data.threshold) }}</dd><span class="hint">từ mức này phải có người duyệt</span></div>
    </dl>

    <div class="bchips" role="group" aria-label="Lọc theo trạng thái">
      <button v-for="f in FILTERS" :key="f.id" type="button" class="bchip" :aria-pressed="filter === f.id" @click="filter = f.id">{{ f.label }}</button>
    </div>

    <BaseDataTable :columns="COLUMNS" :rows="data.items" :row-key="(r: VoucherRow) => r.name" :loading="loading" empty-title="Chưa có phiếu chi" empty-text="Bấm Lập phiếu chi để tạo phiếu đầu tiên.">
      <template #cell-name="{ row }"><strong>{{ row.name }}</strong><span class="hint pv-sub">{{ formatDate(row.creation) }}</span></template>
      <template #cell-payee="{ row }">{{ row.payee }}<span v-if="row.purpose" class="hint"> · {{ row.purpose }}</span></template>
      <template #cell-amount="{ row }">{{ formatVnd(row.amount) }}</template>
      <template #cell-status="{ row }">
        <BaseStatusPill :label="VOUCHER_STATUS[row.status as VoucherRow['status']].label" :tone="VOUCHER_STATUS[row.status as VoucherRow['status']].tone" />
        <span v-if="row.decision_note" class="hint"> {{ row.decision_note }}</span>
      </template>
      <template #cell-actions="{ row }">
        <button v-if="row.status === 'DRAFT' && row.creator === me" type="button" class="bbtn primary" :disabled="busy" data-testid="voucher-submit" @click="submitIt(row)">Gửi</button>
        <button v-if="row.status === 'PENDING_APPROVAL' && canApprove && row.creator !== me" type="button" class="bbtn primary" :disabled="busy" data-testid="voucher-approve" @click="approveIt(row)">Duyệt</button>
        <button v-if="row.status === 'PENDING_APPROVAL' && canApprove && row.creator !== me" type="button" class="bbtn" :disabled="busy" data-testid="voucher-reject" @click="rejecting = row">Từ chối</button>
        <button v-if="(row.status === 'DRAFT' || row.status === 'PENDING_APPROVAL') && row.creator === me" type="button" class="bbtn danger" :disabled="busy" data-testid="voucher-cancel" @click="cancelling = row">Huỷ</button>
      </template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="creating" title="Lập phiếu chi" @close="creating = false">
      <form class="bform" novalidate @submit.prevent="create">
        <div class="bfield full">
          <label for="pv-book">Sổ quỹ chi</label>
          <select id="pv-book" v-model="book"><option v-for="b in options.books" :key="b.value" :value="b.value">{{ b.label }}</option></select>
        </div>
        <div class="bfield full"><label for="pv-payee">Người nhận</label><input id="pv-payee" v-model="payee" autocomplete="off" /></div>
        <div class="bfield"><BaseMoneyInput v-model="amount" label="Số tiền" /></div>
        <div class="bfield"><label for="pv-cat">Nhóm chi</label><input id="pv-cat" v-model="category" autocomplete="off" /></div>
        <div class="bfield full"><label for="pv-purpose">Nội dung chi</label><textarea id="pv-purpose" v-model="purpose" rows="2" /></div>
        <div class="bfield full">
          <label class="pv-check"><input v-model="shipReimbursed" type="checkbox" /> Khoản này là phí ship đã được hoàn</label>
        </div>
        <p class="bnote full" aria-live="polite">
          {{ needsApproval ? 'Số tiền từ ngưỡng: phiếu sẽ chờ duyệt sau khi gửi.' : 'Dưới ngưỡng: gửi là chi ngay và ghi sổ quỹ.' }}
        </p>
        <p v-if="touched && problem" class="bnote error full" role="alert">{{ problem }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="creating = false">Đóng</button>
        <button type="button" class="bbtn primary" :disabled="busy" data-testid="voucher-save" @click="create">Lưu nháp</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseConfirmModal :open="cancelling !== null" title="Huỷ phiếu chi" :message="cancelling ? `Phiếu ${cancelling.name} (${formatVnd(cancelling.amount)} cho ${cancelling.payee}) sẽ chuyển sang Đã huỷ và không khôi phục được.` : ''" confirm-label="Huỷ phiếu" danger :busy="busy" @confirm="cancelIt" @cancel="cancelling = null" />

    <BaseBottomSheet :open="rejecting !== null" title="Từ chối phiếu chi" @close="rejecting = null">
      <p v-if="rejecting" class="hint">Phiếu {{ rejecting.name }}: {{ formatVnd(rejecting.amount) }} cho {{ rejecting.payee }}.</p>
      <div class="bfield"><label for="pv-reason">Lý do từ chối</label><textarea id="pv-reason" v-model="reason" rows="2" /></div>
      <template #footer>
        <button type="button" class="bbtn" @click="rejecting = null">Đóng</button>
        <button type="button" class="bbtn danger" :disabled="busy || reason.trim() === ''" data-testid="voucher-reject-confirm" @click="rejectIt">Từ chối phiếu</button>
      </template>
    </BaseBottomSheet>
  </div>
</template>

<style scoped>
.pv-sub { display: block; }
.pv-check { display: flex; align-items: center; gap: var(--space-8); font-size: var(--font-size-14); color: var(--color-text-body); }
.pv-check input { width: 16px; height: 16px; min-height: 0; }
</style>
