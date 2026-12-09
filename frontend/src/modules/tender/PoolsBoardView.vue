<script setup lang="ts">
import { useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { useAsync } from '../../core/useAsync'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { loadPools } from './towerApi'
import type { PoolRow } from './towerTypes'
import UsageMeter from './UsageMeter.vue'

const router = useRouter()
const load = useAsync(loadPools, 'Không tải được danh sách rổ.')
const COLS: TableColumn[] = [
  { key: 'importer', label: 'Rổ' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'moq', label: 'Tiến độ MOQ' },
  { key: 'mov', label: 'Tiến độ MOV' },
]
const rowName = (r: { name: string }): string => r.name
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="pools-board">
    <BasePageHeader eyebrow="Thầu & MOQ" title="Rổ gom MOQ" subtitle="Gom nhu cầu nội bộ và đối tác để đạt MOQ/MOV, chia chi phí chung bằng Largest Remainder" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <BaseDataTable :columns="COLS" :rows="load.data.value ?? []" :row-key="rowName" clickable :loading="load.loading.value" empty-title="Chưa có rổ gom MOQ" @row-click="(r: PoolRow) => router.push(`/vita/tender/pools/${r.name}`)">
      <template #cell-importer="{ row }"><strong>{{ row['importer'] || row['name'] }}</strong><br /><span class="meta">{{ row['pool_type'] === 'CO_PURCHASE' ? 'Mua chung với đối tác' : 'Nội bộ' }}</span></template>
      <template #cell-status="{ row }"><BaseStatusPill :status="row['locked'] ? 'LOCKED' : 'OPEN_POOL'" /></template>
      <template #cell-moq="{ row }"><UsageMeter :pct="row['moq_pct']" :label="`Đạt ${row['moq_pct']}% MOQ`" /><span class="meta">{{ row['qty'] }} / {{ row['moq_qty'] }}</span></template>
      <template #cell-mov="{ row }"><UsageMeter :pct="row['mov_pct']" :label="`Đạt ${row['mov_pct']}% MOV`" /><span class="meta">{{ row['value'] }} / {{ row['mov_amount'] }}</span></template>
    </BaseDataTable>
  </div>
</template>

<style scoped>
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
</style>
