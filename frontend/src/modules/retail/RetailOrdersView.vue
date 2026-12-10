<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { listDocs } from '../../core/api'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { CANCEL_REASONS, NEXT_STAGE, PAY_LABEL, STAGE_LABEL, STAGE_TONE, cleanLines } from './logic'
import * as api from './ops'
import type { Row } from './ops'
import { advanceOrder, markOrderPaid, confirmDelivery, returnOrder, recordDebtPayment, decideOrderEdit } from './ops'

const STAGES = ['', 'NEW', 'CONFIRMED', 'PACKING', 'SHIPPING', 'DELIVERED', 'CANCELLED', 'RETURNED']
const COLS = [
  { key: 'name', label: 'Mã đơn' },
  { key: 'customer', label: 'Khách hàng' },
  { key: 'stage', label: 'Giai đoạn' },
  { key: 'payment_mode', label: 'Thanh toán' },
  { key: 'total', label: 'Tổng tiền', align: 'right' as const },
  { key: 'debt_amount', label: 'Công nợ', align: 'right' as const },
]
const stage = ref('')
const debtOnly = ref(false)
const search = ref('')
const rows = ref<Row[]>([])
const counts = ref<Record<string, number>>({})
const loading = ref(false)
const customers = ref<string[]>([])
const perm = (a: string): boolean => session.data !== null && can(session.data, 'mod_retail', a)
const canCreate = computed(() => perm('create'))

async function load(): Promise<void> {
  loading.value = true
  try {
    ;[rows.value, counts.value] = await Promise.all([api.listOrders(stage.value, search.value.trim(), debtOnly.value), api.stageCounts()])
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách đơn.'))
  } finally {
    loading.value = false
  }
}
watch([stage, debtOnly], () => void load())
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load(), 250)
})

// ---- tạo đơn
const createOpen = ref(false)
const form = reactive({ customer: '', payment_mode: 'COD', shipping_fee: '0', voucher_code: '', partner_ref: '' })
const lines = reactive([{ item: '', qty_tui: '' }])
const sim = ref<Row | null>(null)
const formError = ref('')
const busy = ref(false)
async function simulate(): Promise<void> {
  formError.value = ''
  sim.value = null
  const c = cleanLines(lines)
  if (form.customer.trim() === '' || c.error !== null) {
    formError.value = form.customer.trim() === '' ? 'Chọn khách hàng' : (c.error ?? '')
    return
  }
  try {
    sim.value = await api.simulateOrder(form.customer.trim(), c.lines, form.shipping_fee || '0', form.voucher_code.trim())
  } catch (e) {
    formError.value = describeError(e, 'Không tính được giá.')
  }
}
async function create(): Promise<void> {
  formError.value = ''
  const c = cleanLines(lines)
  if (form.customer.trim() === '' || c.error !== null) {
    formError.value = form.customer.trim() === '' ? 'Chọn khách hàng' : (c.error ?? '')
    return
  }
  busy.value = true
  try {
    const r = await api.createOrder({ ...form, customer: form.customer.trim(), shipping_fee: form.shipping_fee || '0', lines: c.lines })
    toastOk(`Đã tạo đơn ${String(r['name'])}`)
    createOpen.value = false
    Object.assign(form, { customer: '', voucher_code: '', partner_ref: '', shipping_fee: '0' })
    lines.splice(0, lines.length, { item: '', qty_tui: '' })
    sim.value = null
    await load()
  } catch (e) {
    formError.value = describeError(e, 'Không tạo được đơn.')
  } finally {
    busy.value = false
  }
}

// ---- chi tiết + thao tác
const detail = ref<Row | null>(null)
const act = reactive({ collected: '', reason: 'CUSTOMER_CHANGED_MIND', note: '', reorder: false, pay: '', editReason: '', editShip: '', approveNote: '' })
const editLines = reactive<{ item: string; qty_tui: string }[]>([])
const panel = ref<'' | 'cancel' | 'edit' | 'deliver' | 'debt'>('')
const confirmReturn = ref(false)
async function open(name: string): Promise<void> {
  try {
    detail.value = await api.getOrder(name)
    panel.value = ''
    editLines.splice(0, editLines.length, ...(detail.value['lines'] as Row[]).map((l) => ({ item: String(l['item']), qty_tui: String(l['qty_tui']) })))
    act.editShip = String(detail.value['shipping_fee'] ?? '0')
  } catch (e) {
    toastError(describeError(e, 'Không mở được đơn.'))
  }
}
async function run(fn: () => Promise<unknown>, ok: string): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    const n = detail.value?.['name'] as string | undefined
    await load()
    if (n !== undefined) await open(n)
  } catch (e) {
    toastError(describeError(e, 'Thao tác không thành công.'))
  } finally {
    busy.value = false
  }
}
const d = computed(() => detail.value ?? {})
const nextStage = computed(() => NEXT_STAGE[String(d.value['stage'])] ?? '')
const pending = computed(() => d.value['edit_status'] === 'PENDING')
const cancelAndReorder = async (): Promise<void> => {
  const name = String(d.value['name'])
  busy.value = true
  try {
    const r = await api.cancelOrder(name, act.reason, act.note, act.reorder)
    toastOk(act.reorder ? `Đã hủy và lên đơn lại ${String(r['new_order'])}` : 'Đã hủy đơn')
    await load()
    await open(act.reorder ? String(r['new_order']) : name)
  } catch (e) {
    toastError(describeError(e, 'Không hủy được đơn.'))
  } finally {
    busy.value = false
  }
}
async function submitEdit(): Promise<void> {
  const c = cleanLines(editLines)
  if (c.error !== null) return toastError(c.error)
  await run(async () => {
    const r = await api.requestOrderEdit(String(d.value['name']), c.lines, act.editShip, act.editReason)
    toastOk(r['mode'] === 'DIRECT' ? 'Đã cập nhật đơn' : 'Đã gửi đề nghị sửa đơn, chờ duyệt')
  }, 'Xong')
}

if (canCreate.value) usePageAction({ label: 'Lên đơn', run: () => (createOpen.value = true) })
onMounted(() => {
  void load()
  void listDocs<{ name: string }>('Customer').then((r) => (customers.value = r.map((c) => c.name))).catch(() => (customers.value = []))
})
</script>

<template>
  <div class="bpage" data-testid="retail-orders">
    <BasePageHeader title="Đơn bán lẻ" subtitle="Đơn theo giai đoạn: lên đơn, xác nhận, giao, hủy và lên đơn lại, sửa đơn qua duyệt, công nợ." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm mã đơn, khách hàng, CTV…">
      <div class="bchips" role="group" aria-label="Giai đoạn đơn">
        <button v-for="s in STAGES" :key="s" type="button" class="bchip" :aria-pressed="stage === s" @click="stage = s">
          {{ s === '' ? 'Tất cả' : STAGE_LABEL[s] }}<span v-if="s !== '' && counts[s]" class="hint"> {{ counts[s] }}</span>
        </button>
        <button type="button" class="bchip" :aria-pressed="debtOnly" data-testid="debt-filter" @click="debtOnly = !debtOnly">Có công nợ</button>
      </div>
      <template #end><span class="hint">{{ rows.length }} đơn</span></template>
    </BaseFilterBar>
    <BaseDataTable :columns="COLS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="loading" clickable empty-title="Chưa có đơn phù hợp" @row-click="(r: Row) => open(String(r['name']))">
      <template #cell-stage="{ row }"><BaseStatusPill :label="STAGE_LABEL[String(row['stage'])] ?? String(row['stage'])" :tone="STAGE_TONE[String(row['stage'])] ?? 'neutral'" /></template>
      <template #cell-payment_mode="{ row }">{{ PAY_LABEL[String(row['payment_mode'])] ?? row['payment_mode'] }}</template>
      <template #cell-total="{ row }">{{ formatVnd(String(row['total'])) }}</template>
      <template #cell-debt_amount="{ row }">{{ Number(row['debt_amount']) > 0 ? formatVnd(String(row['debt_amount'])) : '—' }}</template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="createOpen" title="Lên đơn bán lẻ" @close="createOpen = false">
      <form id="order-form" class="bform" novalidate @submit.prevent="create">
        <div class="bfield full"><label for="o-c">Khách hàng *</label><input id="o-c" v-model="form.customer" list="o-custs" autocomplete="off" data-field="customer" /><datalist id="o-custs"><option v-for="c in customers" :key="c" :value="c" /></datalist></div>
        <div class="bfield full">
          <span class="hint">Dòng hàng (số lượng tính theo Túi) *</span>
          <div v-for="(l, i) in lines" :key="i" class="bform" style="grid-template-columns: 2fr 1fr auto; gap: 8px; margin-top: 6px">
            <input v-model="l.item" :aria-label="`Mã hàng dòng ${i + 1}`" placeholder="Mã hàng" data-line-item />
            <input v-model="l.qty_tui" inputmode="decimal" :aria-label="`Số Túi dòng ${i + 1}`" placeholder="Số Túi" data-line-qty />
            <button type="button" class="bbtn" :disabled="lines.length === 1" :aria-label="`Xoá dòng ${i + 1}`" @click="lines.splice(i, 1)">Xoá</button>
          </div>
          <button type="button" class="bbtn" style="margin-top: 6px" @click="lines.push({ item: '', qty_tui: '' })">Thêm dòng</button>
        </div>
        <div class="bfield"><label for="o-p">Thanh toán</label><select id="o-p" v-model="form.payment_mode"><option v-for="(v, k) in PAY_LABEL" :key="k" :value="k">{{ v }}</option></select></div>
        <div class="bfield"><label for="o-s">Phí giao (VND)</label><input id="o-s" v-model="form.shipping_fee" inputmode="numeric" /></div>
        <div class="bfield"><label for="o-v">Voucher / thẻ quà tặng</label><input id="o-v" v-model="form.voucher_code" autocomplete="off" data-field="voucher" /></div>
        <div class="bfield"><label for="o-r">Mã giới thiệu CTV</label><input id="o-r" v-model="form.partner_ref" autocomplete="off" /></div>
        <p v-if="formError" class="notice" role="alert" data-testid="order-error">{{ formError }}</p>
        <div v-if="sim" class="notice" data-testid="order-sim">Tạm tính {{ formatVnd(String(sim['subtotal'])) }}, voucher -{{ formatVnd(String(sim['voucher_amount'])) }}, giao {{ formatVnd(String(sim['shipping_fee'])) }}. <strong>Tổng {{ formatVnd(String(sim['total'])) }}</strong></div>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="simulate">Tính thử</button>
        <button type="submit" form="order-form" class="bbtn primary" :disabled="busy">Tạo đơn</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="detail !== null" :title="`Đơn ${String(d['name'] ?? '')}`" @close="detail = null">
      <div v-if="detail" data-testid="order-detail">
        <p>
          <BaseStatusPill :label="STAGE_LABEL[String(d['stage'])] ?? ''" :tone="STAGE_TONE[String(d['stage'])] ?? 'neutral'" />
          {{ d['customer'] }} · {{ PAY_LABEL[String(d['payment_mode'])] }}
        </p>
        <table class="stack-table">
          <thead><tr><th>Mặt hàng</th><th class="num">Túi</th><th class="num">Thành tiền</th></tr></thead>
          <tbody><tr v-for="(l, i) in (d['lines'] as Row[])" :key="i"><td>{{ l['item'] }}</td><td class="num">{{ l['qty_tui'] }}</td><td class="num">{{ formatVnd(String(l['amount'])) }}</td></tr></tbody>
        </table>
        <p class="hint">Tạm tính {{ formatVnd(String(d['subtotal'])) }} · Giao {{ formatVnd(String(d['shipping_fee'])) }} · Voucher -{{ formatVnd(String(d['voucher_amount'])) }}</p>
        <p><strong>Tổng {{ formatVnd(String(d['total'])) }}</strong> · Đã thu {{ formatVnd(String(d['paid_amount'])) }} · <span data-testid="order-debt">Công nợ {{ formatVnd(String(d['debt_amount'])) }}</span></p>
        <p v-if="d['replaces']" class="notice">Lên lại thay cho đơn {{ d['replaces'] }}.</p>
        <p v-if="d['replaced_by']" class="notice">Đã hủy và lên lại thành đơn {{ d['replaced_by'] }}.</p>
        <p v-if="d['cancel_reason']" class="notice">Lý do hủy: {{ CANCEL_REASONS[String(d['cancel_reason'])] ?? d['cancel_reason'] }} {{ d['cancel_note'] }}</p>
        <div v-if="pending" class="notice" data-testid="edit-pending">
          Có đề nghị sửa đơn chờ duyệt (tổng dự kiến {{ formatVnd(String((d['edit_request'] as Row)['preview_total'])) }}): {{ (d['edit_request'] as Row)['reason'] }}
          <div v-if="perm('approve')" style="margin-top: 8px; display: flex; gap: 8px">
            <button type="button" class="bbtn primary" :disabled="busy" @click="run(() => decideOrderEdit(String(d['name']), true, ''), 'Đã duyệt sửa đơn')">Duyệt</button>
            <button type="button" class="bbtn" :disabled="busy" @click="run(() => decideOrderEdit(String(d['name']), false, ''), 'Đã từ chối')">Từ chối</button>
          </div>
        </div>
        <div v-if="perm('write')" style="display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0">
          <button v-if="nextStage" type="button" class="bbtn primary" :disabled="busy || pending" data-testid="advance" @click="run(() => advanceOrder(String(d['name']), nextStage), 'Đã chuyển giai đoạn')">Chuyển: {{ STAGE_LABEL[nextStage] }}</button>
          <button v-if="d['stage'] === 'SHIPPING'" type="button" class="bbtn primary" :disabled="busy || pending" data-testid="deliver" @click="panel = 'deliver'">Xác nhận giao</button>
          <button v-if="d['payment_mode'] === 'PREPAID' && ['NEW', 'CONFIRMED', 'PACKING', 'SHIPPING'].includes(String(d['stage']))" type="button" class="bbtn" :disabled="busy" @click="run(() => markOrderPaid(String(d['name'])), 'Đã ghi nhận thanh toán')">Đã nhận thanh toán</button>
          <button v-if="['NEW', 'CONFIRMED', 'PACKING'].includes(String(d['stage']))" type="button" class="bbtn" data-testid="edit-order" @click="panel = 'edit'">Sửa đơn</button>
          <button v-if="['NEW', 'CONFIRMED', 'PACKING', 'SHIPPING'].includes(String(d['stage']))" type="button" class="bbtn danger" data-testid="cancel-order" @click="panel = 'cancel'">Hủy đơn</button>
          <button v-if="d['stage'] === 'DELIVERED'" type="button" class="bbtn" @click="confirmReturn = true">Hoàn hàng</button>
          <button v-if="d['stage'] === 'DELIVERED' && Number(d['debt_amount']) > 0" type="button" class="bbtn" data-testid="debt-pay" @click="panel = 'debt'">Thu công nợ</button>
        </div>
        <form v-if="panel === 'deliver'" class="bform" @submit.prevent="run(() => confirmDelivery(String(d['name']), act.collected), 'Đã giao hàng')">
          <div v-if="d['payment_mode'] === 'COD'" class="bfield full"><label for="a-col">Số tiền đã thu hộ (để trống = thu đủ)</label><input id="a-col" v-model="act.collected" inputmode="numeric" data-field="collected" /></div>
          <p v-else class="hint">{{ d['payment_mode'] === 'DEBT' ? 'Đơn công nợ: ghi nợ toàn bộ khi giao.' : 'Đơn trả trước: không thu thêm.' }}</p>
          <button type="submit" class="bbtn primary" :disabled="busy" data-testid="deliver-confirm">Xác nhận đã giao</button>
        </form>
        <form v-if="panel === 'cancel'" class="bform" @submit.prevent="cancelAndReorder">
          <div class="bfield full"><label for="a-r">Lý do hủy *</label><select id="a-r" v-model="act.reason" data-field="reason"><option v-for="(v, k) in CANCEL_REASONS" :key="k" :value="k">{{ v }}</option></select></div>
          <div class="bfield full"><label for="a-n">Ghi chú</label><input id="a-n" v-model="act.note" /></div>
          <label class="full"><input v-model="act.reorder" type="checkbox" data-field="reorder" /> Hủy và lên đơn lại (bản sao, giá tính lại)</label>
          <button type="submit" class="bbtn danger" :disabled="busy" data-testid="cancel-confirm">Xác nhận hủy</button>
        </form>
        <form v-if="panel === 'edit'" class="bform" @submit.prevent="submitEdit">
          <p class="hint full">{{ d['edit_mode'] === 'DIRECT' ? 'Đơn mới: sửa trực tiếp.' : 'Đơn đã xác nhận: gửi đề nghị, người có quyền duyệt (khác người đề nghị) sẽ áp dụng.' }}</p>
          <div v-for="(l, i) in editLines" :key="i" class="bfield full" style="display: grid; grid-template-columns: 2fr 1fr; gap: 8px"><input v-model="l.item" :aria-label="`Mã hàng ${i + 1}`" /><input v-model="l.qty_tui" :aria-label="`Số Túi ${i + 1}`" inputmode="decimal" /></div>
          <div class="bfield"><label for="e-s">Phí giao</label><input id="e-s" v-model="act.editShip" inputmode="numeric" /></div>
          <div class="bfield"><label for="e-r">Lý do sửa</label><input id="e-r" v-model="act.editReason" data-field="edit-reason" /></div>
          <button type="submit" class="bbtn primary" :disabled="busy" data-testid="edit-submit">{{ d['edit_mode'] === 'DIRECT' ? 'Lưu đơn' : 'Gửi đề nghị' }}</button>
        </form>
        <form v-if="panel === 'debt'" class="bform" @submit.prevent="run(() => recordDebtPayment(String(d['name']), act.pay), 'Đã ghi nhận thu nợ')">
          <div class="bfield full"><label for="d-p">Số tiền thu (VND)</label><input id="d-p" v-model="act.pay" inputmode="numeric" data-field="debt-amount" /></div>
          <button type="submit" class="bbtn primary" :disabled="busy" data-testid="debt-confirm">Ghi nhận</button>
        </form>
        <h3>Lịch sử</h3>
        <ul class="hint"><li v-for="(h, i) in (d['history'] as Row[])" :key="i">{{ h['at'] }} · {{ h['what'] }} · {{ h['by'] }}</li></ul>
      </div>
    </BaseSlideOverDrawer>
    <BaseConfirmModal :open="confirmReturn" title="Hoàn hàng" message="Hoàn hàng sẽ trả lại voucher, xóa công nợ và bù trừ hoa hồng CTV. Tiếp tục?" confirm-label="Hoàn hàng" danger :busy="busy" @cancel="confirmReturn = false" @confirm="((confirmReturn = false), run(() => returnOrder(String(d['name']), ''), 'Đã hoàn hàng'))" />
  </div>
</template>
