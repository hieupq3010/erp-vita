<script setup lang="ts">
import { computed, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fold, formatDate } from '../../core/format'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { fetchEmployees } from './api'
import { toPerson } from './employees'
import { useLoad } from './useLoad'

// Hợp đồng lao động đọc từ hồ sơ nhân viên (ngày vào làm, loại hợp đồng, ngày hết hạn); không có DocType hợp đồng LĐ riêng.
interface ContractRow extends Record<string, unknown> {
  id: string
  name: string
  type: string
  start: string
  end: string
  state: string
  left: number | null
}

const COLUMNS: TableColumn[] = [
  { key: 'name', label: 'Nhân viên' },
  { key: 'type', label: 'Loại hợp đồng' },
  { key: 'start', label: 'Bắt đầu' },
  { key: 'end', label: 'Hết hạn' },
  { key: 'state', label: 'Tình trạng' },
]

const DAY_MS = 86_400_000
const q = ref('')
const state = ref('')

const load = useLoad(async () => {
  const today = Date.now()
  return (await fetchEmployees()).map(toPerson).map<ContractRow>((p) => {
    const end = String(p.raw['contract_end_date'] ?? '')
    const t = end === '' ? NaN : Date.parse(end)
    const left = Number.isNaN(t) ? null : Math.ceil((t - today) / DAY_MS)
    return {
      id: p.id,
      name: p.name,
      type: String(p.raw['employment_type'] ?? '') || '—',
      start: p.joined,
      end,
      left,
      state: left === null ? 'Không thời hạn / chưa nhập' : left < 0 ? 'Đã hết hạn' : left <= 45 ? 'Sắp hết hạn' : 'Đang hiệu lực',
    }
  })
}, 'Không tải được hợp đồng lao động.')

const rows = computed(() => {
  const n = fold(q.value.trim())
  return (load.data.value ?? []).filter((r) => (state.value === '' || r.state === state.value) && (n === '' || fold(`${r.name} ${r.id} ${r.type}`).includes(n)))
})
const soon = computed(() => (load.data.value ?? []).filter((r) => r.state === 'Sắp hết hạn').length)
const tone = (s: string): 'success' | 'warning' | 'danger' | 'neutral' => (s === 'Đang hiệu lực' ? 'success' : s === 'Sắp hết hạn' ? 'warning' : s === 'Đã hết hạn' ? 'danger' : 'neutral')
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="contracts">
    <BasePageHeader eyebrow="Nhân sự" title="Hợp đồng lao động" :subtitle="load.data.value ? `${soon} hợp đồng sắp hết hạn trong 45 ngày` : ''" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <BaseFilterBar v-model:search="q" placeholder="Tìm nhân viên, loại hợp đồng…">
      <select v-model="state" aria-label="Lọc theo tình trạng">
        <option value="">Mọi tình trạng</option>
        <option>Đang hiệu lực</option>
        <option>Sắp hết hạn</option>
        <option>Đã hết hạn</option>
        <option>Không thời hạn / chưa nhập</option>
      </select>
    </BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: ContractRow) => r.id" :loading="load.loading.value" empty-title="Không có hợp đồng phù hợp">
      <template #cell-start="{ row }">{{ formatDate(row['start']) }}</template>
      <template #cell-end="{ row }">{{ row['end'] ? formatDate(row['end']) : '—' }}</template>
      <template #cell-state="{ row }"><BaseStatusPill :label="String(row['state'])" :tone="tone(String(row['state']))" /></template>
    </BaseDataTable>
  </div>
</template>
