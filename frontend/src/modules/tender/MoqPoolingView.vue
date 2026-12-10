<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { runAction, useAsync } from '../../core/useAsync'
import BaseField from '../../design-system/BaseField.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BaseKanbanBoard, { type KanbanColumn } from '../../design-system/BaseKanbanBoard.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { createPool, loadPoolBoard, loadRules } from './hubApi'
import { countdown, deadlineTone, formatPct, formatQty, POOL_COLUMNS, POOL_STATUS, poolColumn } from './hubLogic'
import type { PoolCard, PoolInput } from './hubTypes'
import { nonNegative } from './towerLogic'
import SegBar from './SegBar.vue'

const router = useRouter()
const load = useAsync(loadPoolBoard, 'Không tải được bảng gom hàng MOQ.')
const board = computed(() => load.data.value)
const columns: KanbanColumn[] = POOL_COLUMNS.map((c) => ({ key: c.key, label: c.label, hint: c.hint }))
const cards = computed<readonly PoolCard[]>(() => board.value?.pools ?? [])

// ---- Tạo rổ
const createOpen = ref(false)
const busy = ref(false)
const error = ref<string | null>(null)
const items = ref<{ item: string; item_name: string }[]>([])
const form = reactive<PoolInput>(blank())
function blank(): PoolInput {
  return { title: '', pool_type: 'INTERNAL', supplier: '', item: '', shipping_mode: 'SEA', importer_entity_name: '', loa_holder_ref: '', deadline: '', moq_qty: '', mov_amount: '', monthly_demand_qty: '', shelf_life_months: '', unit_fob_price: '' }
}
async function openCreate(): Promise<void> {
  Object.assign(form, blank())
  error.value = null
  createOpen.value = true
  if (items.value.length === 0) {
    await runAction(
      async () => {
        const r = await loadRules()
        const seen = new Map<string, string>()
        for (const x of r.rules) seen.set(x.item, x.item_name)
        for (const x of r.candidates) seen.set(x.item, x.item_name)
        items.value = [...seen].map(([item, item_name]) => ({ item, item_name }))
      },
      () => undefined,
    )
  }
}
async function submit(): Promise<void> {
  const nums: (keyof PoolInput)[] = ['moq_qty', 'mov_amount', 'monthly_demand_qty', 'shelf_life_months', 'unit_fob_price']
  if (form.title.trim() === '') return void (error.value = 'Nhập tên rổ')
  if (form.item === '') return void (error.value = 'Chọn mặt hàng')
  if (nums.some((k) => form[k] !== '' && nonNegative(form[k]) === null)) return void (error.value = 'MOQ, MOV, nhu cầu tháng, hạn dùng và đơn giá phải là số không âm')
  error.value = null
  busy.value = true
  const body: PoolInput = { ...form, title: form.title.trim(), deadline: form.deadline.replace('T', ' ') }
  let name = ''
  const ok = await runAction(async () => (name = (await createPool(body)).name), (m) => (error.value = m), 'Không tạo được rổ.')
  busy.value = false
  if (ok) {
    toastOk('Đã tạo rổ gom MOQ')
    createOpen.value = false
    void router.push(`/vita/tender/moq-pooling/${encodeURIComponent(name)}`)
  } else if (error.value !== null) {
    toastError(error.value)
  }
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage wide" data-testid="moq-board">
    <BasePageHeader eyebrow="Thầu và MOQ" title="Gom hàng MOQ" :subtitle="board ? `${board.counts.open} rổ đang gom, ${board.counts.moq_met} rổ đã đủ MOQ, ${board.counts.urgent} rổ sát hạn 72 giờ` : ''">
      <template #actions>
        <button type="button" class="bbtn" :disabled="load.loading.value" @click="load.reload()"><BaseIcon name="refresh" :size="16" />Làm mới</button>
        <button v-if="board?.caps.create" type="button" class="bbtn primary" data-testid="pool-create" @click="openCreate"><BaseIcon name="create" :size="16" />Tạo rổ gom</button>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload()">Thử lại</button></p>
    <p v-if="load.loading.value && !board" class="bnote" aria-busy="true">Đang tải…</p>
    <BaseKanbanBoard
      v-else-if="board"
      :columns="columns"
      :cards="cards"
      :card-key="(c: PoolCard) => c.name"
      :column-of="(c: PoolCard) => poolColumn(c)"
      label="Rổ gom MOQ theo giai đoạn"
      empty-text="Không có rổ"
      @open="(c: PoolCard) => router.push(`/vita/tender/moq-pooling/${encodeURIComponent(c.name)}`)"
    >
      <template #card="{ card }">
        <div class="pc" :data-pool="card.name" :data-status="card.status">
          <div class="pc-top">
            <BaseStatusPill :label="POOL_STATUS[card.status]?.label ?? card.status" :tone="POOL_STATUS[card.status]?.tone ?? 'neutral'" />
            <BaseStatusPill :label="card.pool_type === 'CO_PURCHASE' ? 'Mua chung' : 'Nội bộ'" tone="neutral" />
          </div>
          <strong class="pc-title">{{ card.title }}</strong>
          <span class="pc-sub">{{ card.item_name }} - {{ card.importer || card.supplier }}</span>
          <SegBar :segments="card.segments" :label="`Tiến độ MOQ của ${card.title}`" />
          <span class="pc-num">MOQ {{ formatQty(card.qty) }} / {{ formatQty(card.moq_qty) }} ({{ formatPct(card.moq_pct) }})</span>
          <span v-if="card.partners_pending > 0" class="pc-sub">{{ card.partners_pending }} đối tác chờ xác nhận ({{ formatQty(card.pending_qty) }})</span>
          <span v-if="!card.locked" class="pc-count" :data-tone="deadlineTone(card.hours_left)" data-testid="pool-countdown">
            <BaseIcon name="hourglass" :size="16" />{{ countdown(card.hours_left) }}<template v-if="card.deadline"> ({{ formatDate(card.deadline, true) }})</template>
          </span>
          <span v-else class="pc-sub">{{ card.po_reference ? `PO ${card.po_reference}` : 'Đã khoá' }}</span>
        </div>
      </template>
    </BaseKanbanBoard>

    <BaseSlideOverDrawer :open="createOpen" title="Tạo rổ gom MOQ" @close="createOpen = false">
      <form class="bform" novalidate @submit.prevent="submit">
        <BaseField label="Tên rổ *" full><input v-model="form.title" autocomplete="off" /></BaseField>
        <BaseField label="Loại rổ"><select v-model="form.pool_type"><option value="INTERNAL">Nội bộ</option><option value="CO_PURCHASE">Mua chung với đối tác</option></select></BaseField>
        <BaseField label="Vận chuyển"><select v-model="form.shipping_mode"><option value="SEA">Đường biển</option><option value="AIR">Hàng không</option></select></BaseField>
        <BaseField label="Mặt hàng *" full><select v-model="form.item"><option value="">Chọn mặt hàng</option><option v-for="i in items" :key="i.item" :value="i.item">{{ i.item_name }} ({{ i.item }})</option></select></BaseField>
        <BaseField label="Nhà cung cấp"><input v-model="form.supplier" autocomplete="off" /></BaseField>
        <BaseField label="Pháp nhân nhập khẩu"><input v-model="form.importer_entity_name" autocomplete="off" /></BaseField>
        <BaseField v-if="form.pool_type === 'CO_PURCHASE'" label="Số LOA của bên giữ uỷ quyền"><input v-model="form.loa_holder_ref" autocomplete="off" /></BaseField>
        <BaseField label="Hạn chốt rổ"><input v-model="form.deadline" type="datetime-local" /></BaseField>
        <BaseField label="MOQ (số lượng)"><input v-model="form.moq_qty" inputmode="decimal" autocomplete="off" /></BaseField>
        <BaseField label="MOV (đồng)"><input v-model="form.mov_amount" inputmode="numeric" autocomplete="off" /></BaseField>
        <BaseField label="Nhu cầu mỗi tháng"><input v-model="form.monthly_demand_qty" inputmode="decimal" autocomplete="off" /></BaseField>
        <BaseField label="Hạn dùng (tháng)"><input v-model="form.shelf_life_months" inputmode="decimal" autocomplete="off" /></BaseField>
        <BaseField label="Đơn giá FOB (đồng)"><input v-model="form.unit_fob_price" inputmode="numeric" autocomplete="off" /></BaseField>
        <p v-if="error" class="bnote error full" role="alert">{{ error }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="createOpen = false">Huỷ</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="submit">Tạo rổ</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.pc { display: grid; gap: var(--space-6); text-align: left; }
.pc-top { display: flex; flex-wrap: wrap; gap: var(--space-4); }
.pc-title { font-size: var(--font-size-14); color: var(--color-text-strong); overflow-wrap: anywhere; }
.pc-sub { font-size: var(--font-size-12); color: var(--color-text-muted); overflow-wrap: anywhere; }
.pc-num { font-size: var(--font-size-12); color: var(--color-text-body); font-variant-numeric: tabular-nums; }
.pc-count { display: inline-flex; align-items: center; gap: var(--space-4); font-size: var(--font-size-12); color: var(--color-text-tertiary); }
.pc-count[data-tone='warning'] { color: var(--color-text-body); font-weight: var(--font-weight-medium); }
.pc-count[data-tone='danger'] { color: var(--color-semantic-danger-text); font-weight: var(--font-weight-medium); }
.full { grid-column: 1 / -1; }
/* Chỉ chỉnh bề rộng tối thiểu cột để 4 cột vừa khung nội dung; vẫn dùng BaseKanbanBoard nguyên bản. */
:deep(.bk) { grid-auto-columns: minmax(236px, 1fr); }
</style>
