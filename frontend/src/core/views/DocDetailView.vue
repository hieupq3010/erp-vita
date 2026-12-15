<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../access'
import { allowedActions, pendingLevelText, t5ReminderText, type ActionDef } from '../actions'
import { callMethod, getDoc, listDocs } from '../api'
import { describeError, isForbidden } from '../apiError'
import { APPROVAL_ACTIONS, approvalFlags, parseAudit, parseFlow } from '../approval'
import AppDialog from '../components/AppDialog.vue'
import ApprovalActionBar from '../components/ApprovalActionBar.vue'
import CellValue from '../components/CellValue.vue'
import ChatterSidebar, { type ChatterEntry } from '../components/ChatterSidebar.vue'
import DocumentDetailShell from '../components/DocumentDetailShell.vue'
import NotesThread from '../components/NotesThread.vue'
import SeenChip from '../components/SeenChip.vue'
import LineItemsTable from '../components/LineItemsTable.vue'
import PrintPreviewModal from '../components/PrintPreviewModal.vue'
import StatusBadge from '../components/StatusBadge.vue'
import { methodPath, type DocConfig } from '../docConfig'
import ForbiddenView from '../ForbiddenView.vue'
import { amountOfRow, errorOfRow, parseLinesJson, summaryRows } from '../lineHelpers'
import { formatVnd } from '../money'
import { session } from '../session'

type Doc = Record<string, unknown>

const props = defineProps<{ config: DocConfig; docName?: string; embedded?: boolean }>()
const route = useRoute()
const name = computed(() => props.docName ?? String(route.params['name'] ?? ''))

const doc = ref<Doc | null>(null)
const approval = ref<Doc | null>(null)
const comments = ref<Doc[]>([])
const bins = ref<Doc[]>([])
const reservations = ref<Doc[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const toast = ref('')
const actionError = ref<string | null>(null)
const tab = ref('info')
const confirming = ref<ActionDef | null>(null)
const printing = ref(false)
let seq = 0

const user = computed(() => session.data?.user ?? '')
const status = computed(() => String(doc.value?.['status'] ?? ''))
const threshold = computed(() => session.data?.settings?.['purchase_approval_threshold'] ?? null)
const flow = computed(() => (approval.value ? parseFlow(approval.value['flow_json']) : null))
const flags = computed(() => approvalFlags(flow.value, String(approval.value?.['status'] ?? ''), user.value))
const lineRows = computed(() => {
  const lc = props.config.lines
  if (!lc || !doc.value) return []
  const parsed = parseLinesJson(doc.value[lc.jsonField])
  return lc.fromServer ? parsed.map(lc.fromServer) : parsed
})
const title = computed(() => String(doc.value?.[props.config.titleKey ?? 'title'] ?? doc.value?.['customer'] ?? doc.value?.['name'] ?? ''))
const taxInclusive = computed(() => Number(doc.value?.['tax_inclusive'] ?? 0) === 1)

const actions = computed<ActionDef[]>(() => {
  const b = session.data
  if (!b || !doc.value) return []
  const own = props.config.isApproval ? [] : allowedActions(props.config.actions, b, props.config.module, status.value)
  const appr = approval.value ? allowedActions(APPROVAL_ACTIONS, b, props.config.module, String(approval.value['status']), flags.value) : []
  return [...own, ...appr]
})
const progress = computed(() => {
  const a = approval.value
  const f = flow.value
  if (!a || !f) return null
  return pendingLevelText({ status: String(a['status']), currentLevel: Number(a['current_level'] ?? 0), totalLevels: f.levels.length })
})
const reminder = computed(() => (approval.value ? t5ReminderText(String(approval.value['status']), (approval.value['sla_deadline'] as string | null) ?? null, new Date()) : null))
const notes = computed(() => {
  const out = props.config.notices ? props.config.notices({ doc: doc.value, threshold: threshold.value }) : []
  const a = approval.value
  if (a && flags.value.is_requester && ['PENDING', 'PENDING_CEO_T5'].includes(String(a['status']))) {
    out.push('Bạn là người tạo chứng từ này nên không được duyệt chính nó. Cần người duyệt khác.')
  }
  return out
})
const tabs = computed(() => {
  const t = [{ id: 'info', label: 'Thông tin' }]
  if (props.config.lines) t.push({ id: 'lines', label: 'Dòng hàng' })
  if (props.config.showStock) t.push({ id: 'stock', label: 'Tồn kho và giữ chỗ' })
  for (const x of props.config.tables ?? []) t.push({ id: x.id, label: x.label })
  return t
})
const timeline = computed<ChatterEntry[]>(() => {
  if (props.config.isApproval && doc.value) {
    return parseAudit(doc.value['audit_json']).map((a) => ({
      at: a.at,
      actor: a.actor,
      text: `${a.approve ? 'duyệt' : 'từ chối'}${a.via_delegation ? ` (thay ${a.acted_for} theo ủy quyền)` : ''}`,
    }))
  }
  return comments.value.map((c) => ({ at: String(c['creation']), actor: String(c['owner']), text: String(c['content']) }))
})
const stockRows = computed(() => {
  const items = new Set(lineRows.value.map((r) => r['item'] ?? ''))
  return bins.value
    .filter((b) => items.has(String(b['item_code'])))
    .map((b) => ({
      item: String(b['item_code']),
      label: String(b['item_name']),
      actual: Number(b['actual_qty']),
      reserved: Number(b['reserved_qty']),
      available: Number(b['actual_qty']) - Number(b['reserved_qty']),
    }))
})
const canPrint = computed(() => session.data !== null && can(session.data, props.config.module, 'print'))
const summary = computed(() => (props.config.lines ? summaryRows(props.config.lines.mode, lineRows.value, taxInclusive.value) : []))

async function load(): Promise<void> {
  const mine = ++seq
  loading.value = true
  error.value = null
  forbidden.value = null
  try {
    const d = await getDoc<Doc>(props.config.doctype, name.value)
    let a: Doc | null = null
    if (props.config.isApproval) a = d
    else if (props.config.linkedApproval) {
      a = (await listDocs<Doc>('Vita Approval Request', { ref_doctype: props.config.doctype, ref_name: name.value }).catch(() => []))[0] ?? null
    }
    const c = props.config.isApproval ? [] : await listDocs<Doc>('Comment', { reference_doctype: props.config.doctype, reference_name: name.value }).catch(() => [])
    const stock = props.config.showStock
    const [b, r] = stock
      ? await Promise.all([listDocs<Doc>('Bin').catch(() => []), listDocs<Doc>('Vita Stock Reservation', { reserved_for: name.value }).catch(() => [])])
      : [[], []]
    if (mine !== seq) return
    doc.value = props.config.derive ? { ...d, ...props.config.derive(d) } : d
    approval.value = a
    comments.value = [...c].sort((x, y) => Number(x['seq'] ?? 0) - Number(y['seq'] ?? 0))
    bins.value = b
    reservations.value = r
  } catch (e) {
    if (mine !== seq) return
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được chứng từ.')
  } finally {
    if (mine === seq) loading.value = false
  }
}

watch([() => props.config.slug, name], () => {
  tab.value = 'info'
  toast.value = ''
  doc.value = null
  void load()
}, { immediate: true })

function run(a: ActionDef): void {
  if (a.confirm) confirming.value = a
  else void exec(a)
}

async function exec(a: ActionDef): Promise<void> {
  confirming.value = null
  if (!a.method) return
  const target = a.target === 'approval' ? String(approval.value?.['name'] ?? '') : name.value
  busy.value = true
  actionError.value = null
  toast.value = ''
  try {
    const args = a.args && doc.value ? a.args(doc.value) : { name: target }
    await callMethod(methodPath(a.module ?? props.config.module, a.method), args)
    toast.value = a.successMessage ?? 'Đã thực hiện'
    await load()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else actionError.value = describeError(e, 'Thao tác thất bại.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else-if="loading && !doc" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>
  <div v-else-if="error" class="state error" role="alert" data-testid="detail-error">
    <p>{{ error }}</p>
    <button type="button" class="btn" @click="load">Thử lại</button>
  </div>
  <DocumentDetailShell
    v-else-if="doc"
    v-model:active-tab="tab"
    :title="title"
    :subtitle="String(doc['name'])"
    :status="status"
    :back-to="config.basePath"
    :back-label="config.title"
    :tabs="tabs"
    :embedded="embedded"
  >
    <template #toolbar>
      <button v-if="canPrint" type="button" class="btn" data-testid="print-btn" @click="printing = true">In</button>
    </template>
    <template #actions>
      <p v-if="toast" class="toast" role="status" data-testid="toast">{{ toast }}</p>
      <p v-if="actionError" class="state error" role="alert" data-testid="action-error">{{ actionError }}</p>
      <ApprovalActionBar :actions="actions" :busy="busy" :progress="progress" :approval-status="approval ? String(approval['status']) : null" :reminder="reminder" :notes="notes" @run="run" />
      <router-link v-if="!config.isApproval && approval && session.data && can(session.data, 'mod_approvals', 'read')" :to="`/vita/approvals/${String(approval['name'])}`" class="hint" data-testid="approval-link">
        Xem phiếu duyệt {{ approval['name'] }}
      </router-link>
    </template>

    <template #tab-info>
      <dl class="fields">
        <div v-for="f in config.fields" :key="f.key">
          <dt>{{ f.label }}</dt>
          <dd><CellValue :column="f" :row="doc" /></dd>
        </div>
      </dl>
    </template>
    <template #tab-lines>
      <LineItemsTable
        v-if="config.lines"
        :model-value="lineRows"
        :columns="config.lines.columns"
        readonly
        :item-options="[]"
        :amount-of="amountOfRow"
        :error-of="errorOfRow"
      >
        <template #totals>
          <div class="totals" data-testid="totals">
            <div v-for="s in summary" :key="s.key" :class="{ grand: s.key === 'total' }"><span>{{ s.label }}</span><strong :data-total="s.key">{{ formatVnd(s.value) }}</strong></div>
          </div>
        </template>
      </LineItemsTable>
    </template>
    <template #tab-stock>
      <h2 class="visually-hidden">Tồn kho và giữ chỗ</h2>
      <table class="stack-table" data-testid="stock-table">
        <thead><tr><th scope="col">Mặt hàng</th><th scope="col" class="num">Tồn thực</th><th scope="col" class="num">Đang giữ chỗ</th><th scope="col" class="num">Khả dụng</th></tr></thead>
        <tbody>
          <tr v-for="s in stockRows" :key="s.item" :data-testid="`stock-${s.item}`" :data-available="s.available">
            <td data-label="Mặt hàng">{{ s.label }}</td><td class="num" data-label="Tồn thực">{{ s.actual }}</td><td class="num" data-label="Đang giữ chỗ">{{ s.reserved }}</td><td class="num" data-label="Khả dụng">{{ s.available }}</td>
          </tr>
        </tbody>
      </table>
      <h3>Giữ chỗ của chứng từ này</h3>
      <p v-if="reservations.length === 0" class="hint" data-testid="no-reservation">Chưa có giữ chỗ.</p>
      <ul v-else class="timeline" data-testid="reservations">
        <li v-for="r in reservations" :key="String(r['name'])" data-testid="reservation">
          {{ r['name'] }}: {{ r['item'] }} x {{ r['qty'] }} <StatusBadge :status="String(r['status'])" />
        </li>
      </ul>
    </template>
    <template v-for="x in config.tables ?? []" :key="x.id" #[`tab-${x.id}`]>
      <h2 class="visually-hidden">{{ x.label }}</h2>
      <p v-if="x.rows(doc).length === 0" class="hint" :data-testid="`${x.id}-empty`">{{ x.emptyText }}</p>
      <table v-else class="stack-table" :data-testid="`${x.id}-table`">
        <thead><tr><th v-for="c in x.columns" :key="c.key" scope="col" :class="{ num: c.format === 'money' || c.format === 'number' }">{{ c.label }}</th></tr></thead>
        <tbody>
          <tr v-for="(r, i) in x.rows(doc)" :key="i" :data-testid="`${x.id}-row`">
            <td v-for="c in x.columns" :key="c.key" :data-label="c.label" :class="{ num: c.format === 'money' || c.format === 'number' }"><CellValue :column="c" :row="r" /></td>
          </tr>
        </tbody>
      </table>
    </template>
    <template #side>
      <SeenChip v-if="config.doctype.startsWith('Vita ')" :ref-doctype="config.doctype" :ref-name="name" />
      <NotesThread v-if="!config.isApproval && config.notes !== false" :ref-doctype="config.doctype" :ref-name="name" />
      <ChatterSidebar :entries="timeline" />
    </template>
  </DocumentDetailShell>

  <AppDialog v-if="confirming" title="Xác nhận thao tác" @close="confirming = null">
    <p data-testid="confirm-text">{{ confirming.confirm }}</p>
    <template #actions>
      <button type="button" class="btn" data-testid="confirm-no" @click="confirming = null">Không</button>
      <button type="button" class="btn" :class="confirming.tone ?? 'primary'" data-autofocus data-testid="confirm-yes" @click="exec(confirming)">{{ confirming.label }}</button>
    </template>
  </AppDialog>

  <PrintPreviewModal v-if="printing && doc" :title="String(doc['name'])" @close="printing = false">
    <h3>{{ config.singular }} {{ doc['name'] }}</h3>
    <dl class="fields">
      <div v-for="f in config.fields" :key="f.key"><dt>{{ f.label }}</dt><dd><CellValue :column="f" :row="doc" /></dd></div>
    </dl>
    <LineItemsTable v-if="config.lines" :model-value="lineRows" :columns="config.lines.columns" readonly :item-options="[]" :amount-of="amountOfRow" :error-of="errorOfRow">
      <template #totals>
        <div class="totals"><div v-for="s in summary" :key="s.key" :class="{ grand: s.key === 'total' }"><span>{{ s.label }}</span><strong>{{ formatVnd(s.value) }}</strong></div></div>
      </template>
    </LineItemsTable>
  </PrintPreviewModal>
</template>
