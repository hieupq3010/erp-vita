<script setup lang="ts">
import { computed, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { belowReorder, expiringBatches } from './wmsApi'
import { expiryTone, qtyText } from './wmsLogic'
import type { ExpiringRow, ReorderRow } from './wmsTypes'

const tab = ref<'expiring' | 'reorder'>('expiring')
const days = ref(270)
const expiring = useAsync(() => expiringBatches('', days.value), 'Không tải được lô cận hạn.')
const reorder = useAsync(() => belowReorder(''), 'Không tải được danh sách dưới tồn tối thiểu.')

const COLS_EXP: TableColumn[] = [
  { key: 'item', label: 'Mặt hàng' }, { key: 'lot', label: 'Lô' }, { key: 'warehouse', label: 'Kho' },
  { key: 'qty', label: 'Tồn', align: 'right' }, { key: 'expiry', label: 'Hạn dùng' }, { key: 'band', label: 'Mức' },
]
const COLS_RE: TableColumn[] = [
  { key: 'item', label: 'Mặt hàng' }, { key: 'on_hand', label: 'Tồn hiện có', align: 'right' },
  { key: 'reorder_level', label: 'Mức tối thiểu', align: 'right' }, { key: 'short', label: 'Còn thiếu', align: 'right' },
]
const forbidden = computed(() => expiring.forbidden.value ?? reorder.forbidden.value)
const err = computed(() => expiring.error.value ?? reorder.error.value)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="stock-alerts">
    <BasePageHeader eyebrow="Kho" title="Cảnh báo tồn kho" subtitle="Lô cận hạn dùng và mặt hàng dưới mức tồn tối thiểu" />
    <p v-if="err" class="bnote error" role="alert">{{ err }}</p>
    <div class="btabs" role="tablist" aria-label="Loại cảnh báo">
      <button type="button" class="btab" role="tab" :aria-selected="tab === 'expiring'" @click="tab = 'expiring'">Lô cận hạn ({{ expiring.data.value?.length ?? 0 }})</button>
      <button type="button" class="btab" role="tab" :aria-selected="tab === 'reorder'" @click="tab = 'reorder'">Dưới tồn tối thiểu ({{ reorder.data.value?.length ?? 0 }})</button>
    </div>
    <template v-if="tab === 'expiring'">
      <label class="bfield narrow"><span class="blabel">Trong vòng</span>
        <select v-model.number="days" @change="expiring.reload"><option :value="90">90 ngày</option><option :value="180">180 ngày</option><option :value="270">270 ngày</option><option :value="365">365 ngày</option></select>
      </label>
      <BaseDataTable :columns="COLS_EXP" :rows="expiring.data.value ?? []" :row-key="(r: ExpiringRow) => `${r.warehouse}|${r.lot}`" :loading="expiring.loading.value" empty-title="Không có lô cận hạn">
        <template #cell-qty="{ row }">{{ qtyText(String(row['qty'])) }}</template>
        <template #cell-expiry="{ row }">{{ formatDate(row['expiry']) }}</template>
        <template #cell-band="{ row }"><BaseStatusPill :label="expiryTone(row['band'] as ExpiringRow['band']).label" :tone="expiryTone(row['band'] as ExpiringRow['band']).tone" /></template>
      </BaseDataTable>
    </template>
    <BaseDataTable v-else :columns="COLS_RE" :rows="reorder.data.value ?? []" :row-key="(r: ReorderRow) => r.item" :loading="reorder.loading.value" empty-title="Không có mặt hàng dưới mức tối thiểu">
      <template #cell-item="{ row }">{{ row['item_name'] }} <span class="meta">{{ row['item'] }}</span></template>
      <template #cell-on_hand="{ row }">{{ qtyText(String(row['on_hand'])) }}</template>
      <template #cell-reorder_level="{ row }">{{ qtyText(String(row['reorder_level'])) }}</template>
      <template #cell-short="{ row }"><BaseStatusPill :label="qtyText(String(row['short']))" tone="danger" /></template>
    </BaseDataTable>
  </div>
</template>

<style scoped>
.narrow { max-width: 200px; margin-bottom: var(--space-12); }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
</style>
