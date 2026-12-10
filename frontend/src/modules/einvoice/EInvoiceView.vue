<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { adjustInvoice, cancelInvoice, createInvoice, fetchInvoice, fetchInvoices, issueInvoice, renderInvoice, replaceInvoice, resendTax } from './api'
import { usePageAction } from '../../design-system/shellState'
import { openBase64, saveBase64 } from '../../core/download'
import InvoiceForm from './InvoiceForm.vue'
import { ACTION_LABEL, ADJUST_LABEL, classifyAdjustment, emptyCustomer, emptyLine, logActionLabel, sameCustomer, sameLines, STATUS_LABEL, statusText, STATUS_TONE, TAX_LABEL, TAX_TONE, totalsOf, validateCancelWithMinutes, validateDocument, vnd } from './logic'
import type { AdjustKind, Customer, InvoiceAction, InvoiceDetail, InvoiceListRow, InvoiceStatus, LineInput } from './types'

type Mode = 'view' | 'create' | 'adjust' | 'replace' | 'cancel'
const COLUMNS: TableColumn[] = [
  { key: 'numberText', label: 'Số hóa đơn' },
  { key: 'customer_name', label: 'Người mua' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'tax_status', label: 'Gửi CQT' },
  { key: 'grand_total', label: 'Tổng thanh toán', align: 'right' },
  { key: 'issued_at', label: 'Ngày phát hành' },
]
const FILTERS: readonly (InvoiceStatus | 'ALL')[] = ['ALL', 'DRAFT', 'ISSUED', 'ADJUSTED', 'REPLACED', 'CANCELLED', 'ERROR']
const ACTION_ICON: Readonly<Record<InvoiceAction, 'send' | 'edit' | 'refresh' | 'block'>> = { issue: 'send', adjust: 'edit', replace: 'refresh', cancel: 'block' }
const today = (): string => new Date().toISOString().slice(0, 10)
const newKey = (): string => `ui-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`

const rows = ref<InvoiceListRow[]>([])
const loading = ref(true)
const filter = ref<InvoiceStatus | 'ALL'>('ALL')
const q = ref('')
const forbidden = ref<string | null>(null)
const error = ref('')
const busy = ref(false)

const drawer = ref(false)
const mode = ref<Mode>('view')
const detail = ref<InvoiceDetail | null>(null)
const customer = ref<Customer>(emptyCustomer())
const lines = ref<LineInput[]>([emptyLine()])
const sourceDoc = ref('')
const reason = ref('')
const cancelDate = ref(today())
const agreementNo = ref('')
const showErrors = ref(false)
const formError = ref('')
const formKey = ref(newKey())

const arr = <T,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : [])
const may = (action: string): boolean => session.data !== null && can(session.data, 'mod_einvoice', action)
const tableRows = computed(() =>
  rows.value.map((r) => ({
    ...r,
    numberText: r.number ? `${r.series}-${r.number}` : `Nháp ${r.name}`,
    grand_total: formatVnd(r.grand_total),
    issued_at: r.issued_at.slice(0, 10),
  })),
)
const countOf = (s: InvoiceStatus | 'ALL'): number => (s === 'ALL' ? rows.value.length : rows.value.filter((r) => r.status === s).length)
const visible = computed(() => (filter.value === 'ALL' ? tableRows.value : tableRows.value.filter((r) => r.status === filter.value)))
const taxLogs = computed(() => detail.value?.logs.filter((l) => l.channel === 'TAX_AUTHORITY') ?? [])
const providerLogs = computed(() => detail.value?.logs.filter((l) => l.channel !== 'TAX_AUTHORITY') ?? [])
const allowed = computed<InvoiceAction[]>(() => detail.value?.allowed_actions ?? [])
const oldGrand = computed(() => (detail.value ? totalsOfDocument(detail.value) : null))
const nextTotals = computed(() => totalsOf(lines.value))
const adjustKind = computed<AdjustKind | null>(() => {
  if (mode.value !== 'adjust' || detail.value === null || nextTotals.value === null || oldGrand.value === null) return null
  const base = linesOf(detail.value)
  return classifyAdjustment(oldGrand.value, nextTotals.value.grand, sameLines(base, lines.value), sameCustomer(detail.value.document.customer, customer.value))
})

function totalsOfDocument(d: InvoiceDetail): bigint | null {
  const t = totalsOf(linesOf(d))
  return t === null ? null : t.grand
}
const linesOf = (d: InvoiceDetail): LineInput[] => d.document.lines.map((l) => ({ name: l.name, qty: l.qty, net_rate: l.unit_price, vat_rate: l.vat_rate }))

async function guard<T>(fn: () => Promise<T>, fallback: string): Promise<T | null> {
  busy.value = true
  error.value = ''
  try {
    return await fn()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else {
      error.value = describeError(e, fallback)
      formError.value = error.value
      toastError(error.value)
    }
    return null
  } finally {
    busy.value = false
  }
}

async function load(): Promise<void> {
  loading.value = true
  const r = await guard(() => fetchInvoices(undefined, q.value.trim() || undefined), 'Không tải được danh sách hóa đơn.')
  if (r !== null) rows.value = arr<InvoiceListRow>(r)
  loading.value = false
}
if (may('create')) usePageAction({ label: 'Lập hóa đơn', run: startCreate })
onMounted(() => void load())

async function openDetail(name: string): Promise<void> {
  const d = await guard(() => fetchInvoice(name), 'Không tải được hóa đơn.')
  if (d === null) return
  detail.value = d
  mode.value = 'view'
  formError.value = ''
  drawer.value = true
}

function startCreate(): void {
  detail.value = null
  customer.value = emptyCustomer()
  lines.value = [emptyLine()]
  sourceDoc.value = ''
  showErrors.value = false
  formError.value = ''
  formKey.value = newKey()
  mode.value = 'create'
  drawer.value = true
}

function startAction(a: InvoiceAction): void {
  const d = detail.value
  if (d === null) return
  formError.value = ''
  showErrors.value = false
  formKey.value = newKey()
  if (a === 'adjust' || a === 'replace') {
    customer.value = { ...d.document.customer }
    lines.value = linesOf(d)
    reason.value = ''
    mode.value = a
  } else if (a === 'cancel') {
    reason.value = ''
    cancelDate.value = today()
    agreementNo.value = ''
    mode.value = 'cancel'
  }
}

async function afterWrite(name: string, msg: string): Promise<void> {
  toastOk(msg)
  await load()
  await openDetail(name)
}

async function doCreate(issueNow: boolean): Promise<void> {
  showErrors.value = true
  const e = validateDocument(customer.value, lines.value)
  if (e.customer || e.taxCode || e.email || e.lines) return void (formError.value = 'Kiểm tra lại người mua và dòng hàng.')
  const r = await guard(() => createInvoice({ source_doc: sourceDoc.value, customer: customer.value, lines: lines.value, idempotency_key: formKey.value, issue_now: issueNow }), 'Không lập được hóa đơn.')
  if (r !== null) await afterWrite(r.name, issueNow ? 'Đã lập và phát hành hóa đơn.' : 'Đã lưu hóa đơn nháp.')
}

async function doIssue(): Promise<void> {
  const d = detail.value
  if (d === null) return
  const r = await guard(() => issueInvoice(d.name), 'Không phát hành được hóa đơn.')
  if (r !== null) await afterWrite(d.name, r.status === 'ISSUED' ? `Đã phát hành hóa đơn ${r.series}-${r.number}.` : 'Phát hành chưa thành công, xem lỗi trong chi tiết.')
}

async function doAdjust(): Promise<void> {
  const d = detail.value
  const kind = adjustKind.value
  showErrors.value = true
  if (d === null) return
  const e = validateDocument(customer.value, lines.value)
  if (e.customer || e.taxCode || e.email || e.lines) return void (formError.value = 'Kiểm tra lại người mua và dòng hàng.')
  if (kind === null) return void (formError.value = 'Chưa có thay đổi nào so với hóa đơn hiện hành.')
  if (reason.value.trim() === '') return void (formError.value = 'Bắt buộc nhập lý do điều chỉnh.')
  const r = await guard(() => adjustInvoice({ name: d.name, kind, reason: reason.value.trim(), customer: customer.value, lines: lines.value, idempotency_key: formKey.value }), 'Không điều chỉnh được hóa đơn.')
  if (r !== null) await afterWrite(d.name, `Đã ${ADJUST_LABEL[kind].toLowerCase()} và gửi cơ quan thuế.`)
}

async function doReplace(): Promise<void> {
  const d = detail.value
  showErrors.value = true
  if (d === null) return
  const e = validateDocument(customer.value, lines.value)
  if (e.customer || e.taxCode || e.email || e.lines) return void (formError.value = 'Kiểm tra lại người mua và dòng hàng.')
  if (reason.value.trim() === '') return void (formError.value = 'Bắt buộc nhập lý do thay thế.')
  const r = await guard(() => replaceInvoice({ name: d.name, reason: reason.value.trim(), customer: customer.value, lines: lines.value, idempotency_key: formKey.value }), 'Không thay thế được hóa đơn.')
  if (r !== null) await afterWrite(r.replacement ?? d.name, 'Đã phát hành hóa đơn thay thế, hóa đơn gốc chuyển sang Đã thay thế.')
}

async function doCancel(): Promise<void> {
  const d = detail.value
  if (d === null) return
  const needMinutes = d.status !== 'DRAFT'
  const problem = needMinutes ? validateCancelWithMinutes(reason.value, cancelDate.value, agreementNo.value) : validateCancelWithMinutes(reason.value, cancelDate.value, agreementNo.value || 'N/A')
  if (problem !== null) return void (formError.value = problem)
  const r = await guard(() => cancelInvoice(d.name, reason.value.trim(), cancelDate.value, agreementNo.value.trim() || 'N/A'), 'Không hủy được hóa đơn.')
  if (r !== null) await afterWrite(d.name, 'Đã hủy hóa đơn.')
}

async function doResend(): Promise<void> {
  const d = detail.value
  if (d === null) return
  const r = await guard(() => resendTax(d.name), 'Không gửi lại được cơ quan thuế.')
  if (r !== null) await afterWrite(d.name, 'Đã gửi lại cơ quan thuế.')
}

async function doFile(fmt: 'pdf' | 'xml', download: boolean): Promise<void> {
  const d = detail.value
  if (d === null) return
  const f = await guard(() => renderInvoice(d.name, fmt), 'Không tạo được tệp hóa đơn.')
  if (f === null) return
  if (download) saveBase64(f.filename, f.mime, f.content_base64)
  else openBase64(f.mime, f.content_base64)
}

const titleOf = computed(() => {
  if (mode.value === 'create') return 'Lập hóa đơn mới'
  const d = detail.value
  if (d === null) return 'Hóa đơn'
  const id = d.number ? `${d.series}-${d.number}` : `nháp ${d.name}`
  return mode.value === 'view' ? `Hóa đơn ${id}` : `${mode.value === 'adjust' ? 'Điều chỉnh' : mode.value === 'replace' ? 'Thay thế' : 'Hủy'} hóa đơn ${id}`
})
const canAct = (a: InvoiceAction): boolean => allowed.value.includes(a)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="einvoice">
    <BasePageHeader eyebrow="Kế toán" title="Hóa đơn điện tử" subtitle="Lập, phát hành, điều chỉnh, thay thế và hủy hóa đơn. Chế độ chạy thử: không gửi ra ngoài, nhật ký truyền nhận cơ quan thuế được mô phỏng." />
    <p v-if="error && !drawer" class="bnote error" role="alert" data-testid="einvoice-error">{{ error }}</p>
    <BaseFilterBar v-model:search="q" placeholder="Tìm theo số, người mua, chứng từ…" @keydown.enter="load" />
    <div class="bchips" role="group" aria-label="Lọc theo trạng thái">
      <button v-for="f in FILTERS" :key="f" type="button" class="bchip" :aria-pressed="filter === f" @click="filter = f">{{ f === 'ALL' ? 'Tất cả' : STATUS_LABEL[f] }} ({{ countOf(f) }})</button>
    </div>
    <BaseDataTable :columns="COLUMNS" :rows="visible" :row-key="(r) => r.name" :loading="loading" clickable empty-title="Chưa có hóa đơn nào" empty-text="Bấm Lập hóa đơn để tạo hóa đơn đầu tiên." @row-click="(r) => openDetail(r.name)">
      <template #cell-status="{ row }"><BaseStatusPill :label="STATUS_LABEL[row.status as InvoiceStatus]" :tone="STATUS_TONE[row.status as InvoiceStatus]" /></template>
      <template #cell-tax_status="{ row }"><BaseStatusPill :label="TAX_LABEL[row.tax_status]" :tone="TAX_TONE[row.tax_status]" /></template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="drawer" :title="titleOf" @close="drawer = false">
      <p v-if="formError" class="bnote error" role="alert" data-testid="inv-form-error">{{ formError }}</p>

      <!-- Lập mới -->
      <template v-if="mode === 'create'">
        <div class="bform"><div class="bfield full"><label for="inv-src">Chứng từ gốc (tùy chọn)</label><input id="inv-src" v-model="sourceDoc" autocomplete="off" placeholder="VD: SO-0001" spellcheck="false" data-testid="inv-source" /></div></div>
        <InvoiceForm v-model:customer="customer" v-model:lines="lines" :show-errors="showErrors" />
      </template>

      <!-- Điều chỉnh / Thay thế -->
      <template v-else-if="mode === 'adjust' || mode === 'replace'">
        <p class="bnote">{{ mode === 'adjust' ? 'Sửa nội dung rồi nhập lý do. Loại điều chỉnh (tăng, giảm, thông tin) được xác định theo thay đổi tổng thanh toán.' : 'Hóa đơn gốc chuyển sang Đã thay thế; hóa đơn mới liên kết về hóa đơn gốc (original_invoice_id).' }}</p>
        <InvoiceForm v-model:customer="customer" v-model:lines="lines" :show-errors="showErrors" />
        <div v-if="mode === 'adjust'" class="kind" data-testid="adjust-kind">
          <span>Loại điều chỉnh</span>
          <strong v-if="adjustKind">{{ ADJUST_LABEL[adjustKind] }}<template v-if="oldGrand !== null && nextTotals"> ({{ nextTotals.grand >= oldGrand ? '+' : '-' }}{{ vnd(nextTotals.grand >= oldGrand ? nextTotals.grand - oldGrand : oldGrand - nextTotals.grand) }})</template></strong>
          <strong v-else>Chưa có thay đổi</strong>
        </div>
        <div class="bform"><div class="bfield full"><label for="inv-reason">Lý do {{ mode === 'adjust' ? 'điều chỉnh' : 'thay thế' }}</label><input id="inv-reason" v-model="reason" autocomplete="off" data-testid="inv-reason" /></div></div>
      </template>

      <!-- Hủy -->
      <template v-else-if="mode === 'cancel' && detail">
        <p class="bnote warn">Hủy không hoàn tác. Hóa đơn đã phát hành cần có biên bản thỏa thuận hủy giữa hai bên và được báo cơ quan thuế.</p>
        <div class="bform">
          <div class="bfield full"><label for="inv-creason">Lý do hủy</label><input id="inv-creason" v-model="reason" autocomplete="off" data-testid="cancel-reason" /></div>
          <div class="bfield"><label for="inv-cdate">Ngày hủy</label><input id="inv-cdate" v-model="cancelDate" type="date" data-testid="cancel-date" /></div>
          <div v-if="detail.status !== 'DRAFT'" class="bfield"><label for="inv-cmin">Số biên bản thỏa thuận hủy</label><input id="inv-cmin" v-model="agreementNo" autocomplete="off" data-testid="cancel-minutes" /></div>
        </div>
      </template>

      <!-- Xem chi tiết -->
      <template v-else-if="detail">
        <div data-testid="einvoice-detail">
          <div class="head">
            <BaseStatusPill :label="STATUS_LABEL[detail.status]" :tone="STATUS_TONE[detail.status]" />
            <BaseStatusPill :label="TAX_LABEL[detail.tax_status]" :tone="TAX_TONE[detail.tax_status]" />
            <span v-if="detail.invoice_kind === 'REPLACEMENT'" class="tag">Hóa đơn thay thế</span>
            <span class="tag mute">Nhà cung cấp: {{ detail.provider === 'dryrun' ? 'chạy thử (offline)' : detail.provider }}</span>
          </div>
          <dl class="bstats">
            <div class="bstat"><dt>Ký hiệu / Số</dt><dd class="sm">{{ detail.series || '—' }} / {{ detail.number || '—' }}</dd></div>
            <div class="bstat"><dt>Tổng thanh toán</dt><dd class="sm" data-testid="detail-grand">{{ formatVnd(detail.document.grand_total) }}</dd></div>
            <div class="bstat"><dt>Người mua</dt><dd class="sm">{{ detail.document.customer.name }}</dd></div>
            <div class="bstat"><dt>Mã số thuế</dt><dd class="sm">{{ detail.document.customer.tax_code || '—' }}</dd></div>
          </dl>
          <p v-if="detail.last_error" class="bnote error" role="alert">Lỗi gần nhất: {{ detail.last_error }}</p>
          <p v-if="detail.original" class="bnote">Thay thế cho hóa đơn <button type="button" class="linkbtn" @click="openDetail(detail.original.name)">{{ detail.original.series }}-{{ detail.original.number }}</button> (mã gốc {{ detail.original_invoice_id }}).</p>
          <p v-if="detail.replacement" class="bnote">Đã được thay thế bằng hóa đơn <button type="button" class="linkbtn" @click="openDetail(detail.replacement.name)">{{ detail.replacement.series }}-{{ detail.replacement.number }}</button>.</p>
          <p v-if="detail.status === 'CANCELLED'" class="bnote">Đã hủy ngày {{ detail.cancel.date }}. {{ detail.cancel.minutes_no ? `Biên bản số ${detail.cancel.minutes_no}.` : '' }} Lý do: {{ detail.cancel.reason }}</p>

          <h3 class="blabel">Nội dung hóa đơn</h3>
          <ul class="doclines" data-testid="doc-lines">
            <li v-for="(l, i) in detail.document.lines" :key="i">
              <strong>{{ l.name }}</strong>
              <span>{{ l.qty }} × {{ formatVnd(l.unit_price) }} · thuế {{ l.vat_rate }}%</span>
              <em>{{ formatVnd(l.net_amount) }}</em>
            </li>
          </ul>
          <p class="sum">Cộng tiền hàng {{ formatVnd(detail.document.net_total) }} · Thuế GTGT {{ formatVnd(detail.document.tax_total) }} · Tổng {{ formatVnd(detail.document.grand_total) }}</p>
          <p v-if="detail.document.amount_in_words" class="words">Bằng chữ: {{ detail.document.amount_in_words }}</p>

          <div v-if="detail.number" class="files">
            <button type="button" class="bbtn" :disabled="busy" data-testid="file-pdf" @click="doFile('pdf', false)"><BaseIcon name="view" :size="16" />Xem PDF</button>
            <button type="button" class="bbtn" :disabled="busy" @click="doFile('pdf', true)"><BaseIcon name="download" :size="16" />Tải PDF</button>
            <button type="button" class="bbtn" :disabled="busy" data-testid="file-xml" @click="doFile('xml', true)"><BaseIcon name="fileCode" :size="16" />Tải XML</button>
          </div>

          <h3 class="blabel">Nhật ký truyền nhận cơ quan thuế</h3>
          <ol v-if="taxLogs.length" class="timeline" data-testid="tax-log">
            <li v-for="(l, i) in taxLogs" :key="i">
              <BaseStatusPill :label="TAX_LABEL[l.tax_status]" :tone="TAX_TONE[l.tax_status]" />
              <span>{{ logActionLabel(l.action) }}{{ l.tax_ref ? ` · ${l.tax_ref}` : '' }}</span>
              <small>{{ l.at.slice(0, 16).replace('T', ' ') }}{{ l.message ? ` · ${l.message}` : '' }}</small>
            </li>
          </ol>
          <p v-else class="bnote">Chưa có lần truyền nào. Phát hành hóa đơn để gửi cơ quan thuế.</p>
          <button v-if="detail.number && (detail.tax_status === 'REJECTED' || detail.tax_status === 'PENDING') && may('submit')" type="button" class="bbtn" :disabled="busy" data-testid="tax-resend" @click="doResend"><BaseIcon name="refresh" :size="16" />Gửi lại cơ quan thuế</button>

          <template v-if="detail.adjust_history.length">
            <h3 class="blabel">Lịch sử điều chỉnh</h3>
            <ol class="timeline" data-testid="adjust-history">
              <li v-for="(h, i) in detail.adjust_history" :key="i"><strong>{{ ADJUST_LABEL[h.kind] }}</strong><span>{{ formatVnd(h.before_total) }} → {{ formatVnd(h.after_total) }}</span><small>{{ h.reason }} · {{ h.at.slice(0, 16).replace('T', ' ') }}</small></li>
            </ol>
          </template>

          <h3 class="blabel">Nhật ký xử lý</h3>
          <ol v-if="providerLogs.length" class="timeline">
            <li v-for="(l, i) in providerLogs" :key="i"><strong>{{ logActionLabel(l.action) }}</strong><span>{{ statusText(l.from_status) }} → {{ statusText(l.to_status) }}</span><small>{{ l.actor }} · {{ l.at.slice(0, 16).replace('T', ' ') }}{{ l.message ? ` · ${l.message}` : '' }}</small></li>
          </ol>
          <p v-else class="bnote">Chưa có thao tác nào.</p>
          <p class="hint" data-testid="allowed-actions">Thao tác hợp lệ: {{ allowed.map((a) => ACTION_LABEL[a]).join(', ') || 'không có' }}</p>
        </div>
      </template>

      <template #footer>
        <template v-if="mode === 'create'">
          <button type="button" class="bbtn" @click="drawer = false">Đóng</button>
          <button type="button" class="bbtn" :disabled="busy" data-testid="inv-save-draft" @click="doCreate(false)"><BaseIcon name="save" :size="16" />Lưu nháp</button>
          <button v-if="may('submit')" type="button" class="bbtn primary" :disabled="busy" data-testid="inv-create-issue" @click="doCreate(true)"><BaseIcon name="send" :size="16" />Lập và phát hành</button>
        </template>
        <template v-else-if="mode === 'adjust'">
          <button type="button" class="bbtn" @click="mode = 'view'"><BaseIcon name="back" :size="16" />Quay lại</button>
          <button type="button" class="bbtn primary" :disabled="busy" data-testid="inv-adjust-go" @click="doAdjust"><BaseIcon name="edit" :size="16" />Điều chỉnh</button>
        </template>
        <template v-else-if="mode === 'replace'">
          <button type="button" class="bbtn" @click="mode = 'view'"><BaseIcon name="back" :size="16" />Quay lại</button>
          <button type="button" class="bbtn primary" :disabled="busy" data-testid="inv-replace-go" @click="doReplace"><BaseIcon name="refresh" :size="16" />Phát hành hóa đơn thay thế</button>
        </template>
        <template v-else-if="mode === 'cancel'">
          <button type="button" class="bbtn" @click="mode = 'view'"><BaseIcon name="back" :size="16" />Quay lại</button>
          <button type="button" class="bbtn danger" :disabled="busy" data-testid="act-cancel" @click="doCancel"><BaseIcon name="block" :size="16" />Xác nhận hủy</button>
        </template>
        <template v-else-if="detail">
          <button type="button" class="bbtn" @click="drawer = false">Đóng</button>
          <button v-if="canAct('cancel')" type="button" class="bbtn danger" data-testid="inv-cancel" @click="startAction('cancel')"><BaseIcon :name="ACTION_ICON.cancel" :size="16" />{{ ACTION_LABEL.cancel }}</button>
          <button v-if="canAct('replace')" type="button" class="bbtn" data-testid="inv-replace" @click="startAction('replace')"><BaseIcon :name="ACTION_ICON.replace" :size="16" />{{ ACTION_LABEL.replace }}</button>
          <button v-if="canAct('adjust')" type="button" class="bbtn" data-testid="inv-adjust" @click="startAction('adjust')"><BaseIcon :name="ACTION_ICON.adjust" :size="16" />{{ ACTION_LABEL.adjust }}</button>
          <button v-if="canAct('issue')" type="button" class="bbtn primary" :disabled="busy" data-testid="act-issue" @click="doIssue"><BaseIcon :name="ACTION_ICON.issue" :size="16" />{{ ACTION_LABEL.issue }}</button>
        </template>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.head { display: flex; flex-wrap: wrap; gap: var(--space-6); align-items: center; margin-bottom: var(--space-12); }
.tag { display: inline-flex; align-items: center; height: 22px; padding: 0 var(--space-8); border-radius: var(--radius-tag); background: var(--color-brand-primary-tint10); color: var(--color-brand-primary); font-size: var(--font-size-12); }
.tag.mute { background: var(--color-surface-chip); color: var(--color-text-tertiary); }
.bstats dd.sm { font-size: var(--font-size-14); overflow-wrap: anywhere; }
.doclines { list-style: none; margin: 0; padding: 0; border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.doclines li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--space-2) var(--space-12); padding: var(--space-8) var(--space-12); font-size: var(--font-size-13); }
.doclines li + li { border-top: 1px solid var(--color-border-subtle); }
.doclines strong { font-weight: var(--font-weight-medium); color: var(--color-text-strong); overflow-wrap: anywhere; }
.doclines span { grid-column: 1; color: var(--color-text-muted); font-size: var(--font-size-12); }
.doclines em { grid-row: 1 / span 2; grid-column: 2; align-self: center; font-style: normal; font-variant-numeric: tabular-nums; }
.sum, .words { margin: var(--space-8) 0 0; font-size: var(--font-size-13); color: var(--color-text-secondary); }
.words { font-style: italic; }
.files { display: flex; flex-wrap: wrap; gap: var(--space-6); margin: var(--space-12) 0; }
.timeline { list-style: none; margin: 0 0 var(--space-12); padding: 0; display: flex; flex-direction: column; gap: var(--space-8); }
.timeline li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); padding-left: var(--space-12); border-left: 2px solid var(--color-border-medium); font-size: var(--font-size-13); }
.timeline small { flex-basis: 100%; color: var(--color-text-muted); font-size: var(--font-size-12); }
.kind { display: flex; justify-content: space-between; gap: var(--space-8); margin: var(--space-12) 0; padding: var(--space-8) var(--space-12); border-radius: var(--radius-card); background: var(--color-surface-muted); font-size: var(--font-size-13); }
.linkbtn { background: none; border: 0; padding: 0; font: inherit; color: var(--color-brand-primary); text-decoration: underline; cursor: pointer; }
.linkbtn:hover { color: var(--color-brand-cta-hover); }
.linkbtn:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 2px; }
.hint { color: var(--color-text-muted); font-size: var(--font-size-12); }
.bchips { margin: var(--space-8) 0 var(--space-12); }
</style>
