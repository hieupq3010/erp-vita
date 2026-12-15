<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { fold } from '../../core/format'
import { formatVnd, parseDec, sumLines } from '../../core/money'
import { session } from '../../core/session'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BaseKanbanBoard, { type KanbanColumn, type KanbanMove } from '../../design-system/BaseKanbanBoard.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { usePromiseGate } from '../../design-system/usePromiseGate'
import { dealBoard, moveDeal } from './api'
import { PIPELINES, canDropDeal, columnTotal, needsLostReason, slaLabel, slaTone } from './logic'
import type { DealBoard, DealCard } from './types'
import { createCustomerInline, listProvinces } from './opsApi'
import { createDeal, listCustomers } from './wapi'
import type { CustomerRow } from './wtypes'

const router = useRouter()
const route = useRoute()
const pipeline = ref<string>(PIPELINES[0])
const search = ref('')
const board = ref<DealBoard | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_crm', 'write'))
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_crm', 'create'))

const visibleDeals = (c: DealBoard['columns'][number]): DealCard[] => {
  const needle = fold(search.value.trim())
  return needle === '' ? c.deals : c.deals.filter((d) => fold(`${d.title} ${d.customer}`).includes(needle))
}
const columns = computed<KanbanColumn[]>(() =>
  (board.value?.columns ?? []).map((c) => {
    const items = visibleDeals(c)
    return { key: c.stage, label: c.stage, hint: `${c.probability}% · ${formatVnd(columnTotal({ ...c, deals: items }))}` }
  }),
)
const cards = computed<DealCard[]>(() => (board.value?.columns ?? []).flatMap((c) => visibleDeals(c)))

async function load(silent = false): Promise<void> {
  if (!silent) loading.value = true
  error.value = null
  try {
    board.value = await dealBoard(pipeline.value)
  } catch (e) {
    error.value = isForbidden(e) ? 'Bạn không có quyền xem CRM.' : describeError(e, 'Không tải được bảng deal.')
  } finally {
    loading.value = false
  }
}
watch(pipeline, () => void load())

// ---- chuyển bước: kéo thả (optimistic ở BaseKanbanBoard) hoặc chọn; Thua bắt buộc lý do (bảng trượt, không dùng window.prompt)
const lostGate = usePromiseGate<string>()
const lostCard = ref<DealCard | null>(null)
const lostReason = ref('')
const busy = ref(false)

/** Server từ chối (guard chuyển bước/RBAC) thì ném lỗi: thẻ hoàn tác về cột cũ và toast nêu lý do. */
async function onMove(m: KanbanMove<DealCard>): Promise<boolean> {
  let reason = ''
  if (needsLostReason(m.to)) {
    lostCard.value = m.card
    lostReason.value = ''
    const r = await lostGate.ask()
    if (r === null) return false
    reason = r
  }
  await moveDeal(m.card.name, m.to, reason)
  toastOk(`Đã chuyển "${m.card.title}" sang ${m.to}`)
  await load(true)
  return true
}
function confirmLost(): void {
  if (lostReason.value.trim() !== '') lostGate.answer(lostReason.value.trim())
}

// ---- thêm deal
const adding = ref(false)
const customers = ref<CustomerRow[]>([])
const custSearch = ref('')
const draft = ref({ title: '', customer: '', pipeline: '', lines: [{ item: '', qty: '1', rate: '0' }] })
const draftTotal = computed(() => sumLines(draft.value.lines.filter((l) => l.item.trim() !== '').map((l) => ({ qty: l.qty, unit_price: l.rate }))))
const draftError = computed(() => {
  if (draft.value.customer === '') return 'Chọn khách hàng.'
  if (draft.value.lines.some((l) => l.item.trim() !== '' && (parseDec(l.qty) === null || parseDec(l.rate) === null))) return 'Số lượng hoặc đơn giá không hợp lệ.'
  return null
})
// Khách mới ngay trong form deal: trùng tên/SĐT/MST thì hỏi dùng khách cũ hay vẫn tạo mới.
const newCust = ref(false)
const nc = ref({ customer_name: '', customer_type: 'Company', tax_id: '', mobile_no: '', province: '' })
const provinces = ref<string[]>([])
const ncDups = ref<{ customer: string; reasons: string[] }[]>([])
const REASON: Record<string, string> = { name: 'trùng tên', phone: 'trùng SĐT', tax_id: 'trùng MST' }
async function saveNewCustomer(force = false): Promise<void> {
  busy.value = true
  try {
    const r = await createCustomerInline({ ...nc.value }, force)
    if (r.status === 'DUPLICATES') {
      ncDups.value = r.matches ?? []
      return
    }
    toastOk(`Đã tạo khách ${r.customer_name ?? ''}`)
    custSearch.value = r.customer_name ?? ''
    await searchCustomers()
    draft.value.customer = r.name ?? ''
    newCust.value = false
    ncDups.value = []
    nc.value = { customer_name: '', customer_type: 'Company', tax_id: '', mobile_no: '', province: '' }
  } catch (e) {
    toastError(describeError(e, 'Không tạo được khách hàng.'))
  } finally {
    busy.value = false
  }
}
function useExisting(name: string): void {
  draft.value.customer = name
  newCust.value = false
  ncDups.value = []
}
async function searchCustomers(): Promise<void> {
  try {
    customers.value = await listCustomers(custSearch.value.trim())
  } catch {
    customers.value = []
  }
}
async function loadProvinces(): Promise<void> {
  if (provinces.value.length > 0) return
  try {
    provinces.value = await listProvinces()
  } catch {
    provinces.value = []
  }
}
function openAdd(): void {
  draft.value = { title: '', customer: '', pipeline: pipeline.value, lines: [{ item: '', qty: '1', rate: '0' }] }
  custSearch.value = ''
  adding.value = true
  void searchCustomers()
  void loadProvinces()
}
async function saveDeal(): Promise<void> {
  if (draftError.value !== null) return
  busy.value = true
  try {
    const lines = draft.value.lines.filter((l) => l.item.trim() !== '')
    const r = await createDeal(draft.value.title.trim(), draft.value.customer, draft.value.pipeline, lines)
    toastOk(`Đã tạo deal ${r.name}`)
    adding.value = false
    pipeline.value = draft.value.pipeline
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không tạo được deal.'))
  } finally {
    busy.value = false
  }
}

if (canCreate.value) usePageAction({ label: 'Thêm deal', run: openAdd })
onMounted(() => {
  void load()
  if (route.query['new'] === '1' && canCreate.value) openAdd()
})
</script>

<template>
  <div class="bpage" style="max-width: none">
    <BasePageHeader title="Deal" subtitle="Kanban theo luồng bán hàng. Kéo thẻ sang bước khác hoặc mở deal để xem chi tiết." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm tên deal, khách hàng…">
      <label class="hint" for="pipe">Luồng</label>
      <select id="pipe" v-model="pipeline"><option v-for="p in PIPELINES" :key="p" :value="p">{{ p }}</option></select>
    </BaseFilterBar>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-else-if="loading && board === null" class="hint" role="status">Đang tải…</p>
    <BaseKanbanBoard
      v-else
      :columns="columns"
      :cards="cards"
      :card-key="(d: DealCard) => d.name"
      :column-of="(d: DealCard) => d.stage"
      :can-drag="(d: DealCard) => canWrite && d.status === 'Open'"
      :can-drop="canDropDeal"
      :on-move="onMove"
      label="Deal theo bước bán hàng"
      empty-text="Chưa có deal"
      @open="(d: DealCard) => router.push(`/vita/crm/deals/${encodeURIComponent(d.name)}`)"
    >
      <template #card="{ card }">
        <strong>{{ card.title }}</strong>
        <span class="hint">{{ card.customer }} · {{ formatVnd(card.amount) }}</span>
        <span v-if="slaLabel(card)" class="hint" :style="slaTone(card) === 'late' ? 'color: var(--color-semantic-danger-text)' : ''">{{ slaLabel(card) }}</span>
      </template>
    </BaseKanbanBoard>

    <BaseSlideOverDrawer :open="lostGate.isOpen.value" title="Chuyển sang Thua" @close="lostGate.answer(null)">
      <p>Deal <strong>{{ lostCard?.title }}</strong> sẽ chuyển sang Thua. Lý do là bắt buộc.</p>
      <div class="bfield full"><label for="lost-reason">Lý do thua</label><textarea id="lost-reason" v-model="lostReason" rows="3" /></div>
      <template #footer>
        <button type="button" class="bbtn" @click="lostGate.answer(null)">Hủy</button>
        <button type="button" class="bbtn danger" :disabled="lostReason.trim() === ''" @click="confirmLost">Xác nhận thua</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="adding" title="Thêm deal" @close="adding = false">
      <form id="deal-form" class="bform" novalidate @submit.prevent="saveDeal">
        <div class="bfield full"><label for="df-title">Tên deal</label><input id="df-title" v-model="draft.title" placeholder="Để trống: lấy theo khách hàng" /></div>
        <div class="bfield full">
          <label for="df-cs">Khách hàng</label>
          <input id="df-cs" v-model="custSearch" type="search" placeholder="Gõ tên hoặc mã số thuế để lọc" @input="searchCustomers" />
          <select id="df-cust" v-model="draft.customer" size="4" aria-label="Chọn khách hàng">
            <option v-for="c in customers" :key="c.name" :value="c.name">{{ c.customer_name }}{{ c.tax_id ? ` · ${c.tax_id}` : '' }}</option>
          </select>
          <div><button type="button" class="bbtn" data-testid="new-customer-toggle" :aria-expanded="newCust" @click="newCust = !newCust">{{ newCust ? 'Đóng form khách mới' : 'Khách mới' }}</button></div>
        </div>
        <fieldset v-if="newCust" class="bfield full" data-testid="new-customer">
          <legend class="blabel">Khách hàng mới</legend>
          <input v-model="nc.customer_name" aria-label="Tên khách hàng mới" placeholder="Tên công ty / cá nhân" />
          <select v-model="nc.customer_type" aria-label="Loại khách"><option value="Company">Công ty</option><option value="Individual">Cá nhân</option></select>
          <input v-model="nc.tax_id" aria-label="Mã số thuế" placeholder="Mã số thuế (nếu có)" />
          <input v-model="nc.mobile_no" aria-label="Điện thoại" inputmode="tel" placeholder="Điện thoại (nếu có)" />
          <select v-model="nc.province" aria-label="Tỉnh / thành" data-testid="new-customer-province">
            <option value="">Tỉnh / thành (34 đơn vị, nếu có)</option>
            <option v-for="p in provinces" :key="p" :value="p">{{ p }}</option>
          </select>
          <div v-if="ncDups.length > 0" class="bnote warn" role="alert" data-testid="new-customer-dups">
            Có thể trùng khách đã có:
            <ul><li v-for="d in ncDups" :key="d.customer">{{ d.customer }} ({{ d.reasons.map((r) => REASON[r] ?? r).join(', ') }}) <button type="button" class="bbtn" @click="useExisting(d.customer)">Dùng khách này</button></li></ul>
            <button type="button" class="bbtn" :disabled="busy" @click="saveNewCustomer(true)">Vẫn tạo khách mới</button>
          </div>
          <div><button type="button" class="bbtn primary" data-testid="new-customer-save" :disabled="busy || nc.customer_name.trim() === ''" @click="saveNewCustomer(false)">Tạo khách</button></div>
        </fieldset>
        <div class="bfield full"><label for="df-pipe">Luồng</label><select id="df-pipe" v-model="draft.pipeline"><option v-for="p in PIPELINES" :key="p" :value="p">{{ p }}</option></select></div>
        <fieldset class="bfield full">
          <legend class="blabel">Sản phẩm</legend>
          <div v-for="(l, i) in draft.lines" :key="i" class="bform" style="grid-template-columns: 2fr 1fr 1fr auto">
            <input v-model="l.item" :aria-label="`Mã sản phẩm dòng ${i + 1}`" placeholder="Mã hàng" />
            <input v-model="l.qty" inputmode="decimal" :aria-label="`Số lượng dòng ${i + 1}`" />
            <input v-model="l.rate" inputmode="decimal" :aria-label="`Đơn giá dòng ${i + 1}`" />
            <button type="button" class="bbtn" :aria-label="`Xoá dòng ${i + 1}`" :disabled="draft.lines.length === 1" @click="draft.lines.splice(i, 1)">Xoá</button>
          </div>
          <div><button type="button" class="bbtn" @click="draft.lines.push({ item: '', qty: '1', rate: '0' })">Thêm dòng</button></div>
          <p class="hint">Tạm tính {{ formatVnd(draftTotal) }}. Server tính lại thành tiền từng dòng.</p>
        </fieldset>
        <p v-if="draftError" class="err bnote error" role="alert">{{ draftError }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="adding = false">Hủy</button>
        <button type="submit" form="deal-form" class="bbtn primary" :disabled="busy || draftError !== null">Lưu deal</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>
