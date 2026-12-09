<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { fold } from '../../core/format'
import { formatVnd, parseDec, sumLines } from '../../core/money'
import { session } from '../../core/session'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BaseKanbanPipeline, { type KanbanColumn } from '../../design-system/BaseKanbanPipeline.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { dealBoard, moveDeal } from './api'
import { PIPELINES, canDropDeal, columnTotal, needsLostReason, slaLabel, slaTone } from './logic'
import type { DealBoard, DealCard } from './types'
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

const columns = computed<KanbanColumn<DealCard>[]>(() => {
  const needle = fold(search.value.trim())
  return (board.value?.columns ?? []).map((c) => {
    const items = needle === '' ? c.deals : c.deals.filter((d) => fold(`${d.title} ${d.customer}`).includes(needle))
    return { id: c.stage, title: c.stage, meta: `${c.probability}% · ${items.length} deal · ${formatVnd(columnTotal({ ...c, deals: items }))}`, items }
  })
})

async function load(): Promise<void> {
  loading.value = true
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

// ---- chuyển bước: kéo thả hoặc chọn; Thua bắt buộc lý do (bảng trượt, không dùng window.prompt)
const lost = ref<{ card: DealCard; to: string } | null>(null)
const lostReason = ref('')
const busy = ref(false)

async function doMove(card: DealCard, to: string, reason = ''): Promise<void> {
  busy.value = true
  try {
    await moveDeal(card.name, to, reason)
    toastOk(`Đã chuyển "${card.title}" sang ${to}`)
  } catch (e) {
    toastError(describeError(e, 'Không chuyển được bước.'))
  } finally {
    busy.value = false
    await load() // luôn tải lại: lỗi thì thẻ về chỗ cũ (hoàn tác)
  }
}
function requestMove(card: DealCard, to: string): void {
  if (!canWrite.value || !canDropDeal(card, to)) return
  if (needsLostReason(to)) {
    lost.value = { card, to }
    lostReason.value = ''
    return
  }
  void doMove(card, to)
}
async function confirmLost(): Promise<void> {
  const l = lost.value
  if (l === null || lostReason.value.trim() === '') return
  lost.value = null
  await doMove(l.card, l.to, lostReason.value.trim())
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
async function searchCustomers(): Promise<void> {
  try {
    customers.value = await listCustomers(custSearch.value.trim())
  } catch {
    customers.value = []
  }
}
function openAdd(): void {
  draft.value = { title: '', customer: '', pipeline: pipeline.value, lines: [{ item: '', qty: '1', rate: '0' }] }
  custSearch.value = ''
  adding.value = true
  void searchCustomers()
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
    <BaseKanbanPipeline
      v-else
      :columns="columns"
      :item-key="(d: DealCard) => d.name"
      :can-drag="(d: DealCard) => canWrite && d.status === 'Open'"
      :can-drop="(d: DealCard, _f: string, to: string) => canDropDeal(d, to)"
      @move="(d: DealCard, _f: string, to: string) => requestMove(d, to)"
      @open="(d: DealCard) => router.push(`/vita/crm/deals/${encodeURIComponent(d.name)}`)"
    >
      <template #card="{ item }">
        <strong>{{ item.title }}</strong>
        <span class="hint">{{ item.customer }} · {{ formatVnd(item.amount) }}</span>
        <span v-if="slaLabel(item)" class="hint" :style="slaTone(item) === 'late' ? 'color: var(--color-semantic-danger-text)' : ''">{{ slaLabel(item) }}</span>
      </template>
      <template #card-extra="{ item }">
        <label v-if="canWrite && item.reachable.length" class="bfield" style="padding: 0 var(--space-8) var(--space-8)">
          <span class="visually-hidden">Chuyển {{ item.title }} tới bước</span>
          <select :disabled="busy" @change="(e) => { const s = e.target as HTMLSelectElement; requestMove(item, s.value); s.value = '' }">
            <option value="">Chuyển tới…</option>
            <option v-for="s in item.reachable" :key="s" :value="s">{{ s }}</option>
          </select>
        </label>
      </template>
    </BaseKanbanPipeline>

    <BaseSlideOverDrawer :open="lost !== null" title="Chuyển sang Thua" @close="lost = null">
      <p>Deal <strong>{{ lost?.card.title }}</strong> sẽ chuyển sang Thua. Lý do là bắt buộc.</p>
      <div class="bfield full"><label for="lost-reason">Lý do thua</label><textarea id="lost-reason" v-model="lostReason" rows="3" /></div>
      <template #footer>
        <button type="button" class="bbtn" @click="lost = null">Hủy</button>
        <button type="button" class="bbtn danger" :disabled="lostReason.trim() === '' || busy" @click="confirmLost">Xác nhận thua</button>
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
        </div>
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
