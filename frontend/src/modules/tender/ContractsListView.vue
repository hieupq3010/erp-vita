<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fold, formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { loadContracts } from './hubApi'
import { compactVnd, daysText, formatPct } from './hubLogic'
import type { ContractListRow } from './hubTypes'
import UsageMeter from './UsageMeter.vue'

const router = useRouter()
const load = useAsync(loadContracts, 'Không tải được danh sách hợp đồng thầu.')
const q = ref('')
const rows = computed<ContractListRow[]>(() => {
  const all = load.data.value?.rows ?? []
  const key = fold(q.value.trim())
  if (key === '') return all
  return all.filter((r) => fold(`${r.tender_name} ${r.hospital} ${r.contract_no} ${r.bid_decision_no}`).includes(key))
})

const COLS: TableColumn[] = [
  { key: 'tender_name', label: 'Hợp đồng' },
  { key: 'hospital', label: 'Bệnh viện' },
  { key: 'term', label: 'Hiệu lực' },
  { key: 'standard', label: 'Chuẩn Date và SLA' },
  { key: 'progress', label: 'Tiến độ gọi hàng' },
  { key: 'call_offs', label: 'Đơn gọi', align: 'right' },
  { key: 'status', label: 'Trạng thái' },
]
const open = (r: ContractListRow): void => void router.push(`/vita/tender/contracts/${encodeURIComponent(r.name)}`)
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage wide" data-testid="contracts-list">
    <BasePageHeader eyebrow="Thầu và MOQ" title="Hợp đồng thầu" subtitle="Mỗi hợp đồng gắn chuẩn Date, SLA giao hàng và tiến độ gọi hàng của bệnh viện.">
      <template #actions>
        <router-link class="bbtn" to="/vita/tender/dashboard"><BaseIcon name="radar" :size="16" />Tháp điều khiển</router-link>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload()">Thử lại</button></p>
    <div class="bfilter">
      <label class="bfilter-search"><span class="visually-hidden">Tìm hợp đồng</span><input v-model="q" type="search" placeholder="Tìm theo bệnh viện, số hợp đồng, tên gói" autocomplete="off" /></label>
    </div>
    <BaseDataTable :columns="COLS" :rows="rows" :row-key="(r: ContractListRow) => r.name" :loading="load.loading.value && load.data.value === null" clickable empty-title="Chưa có hợp đồng thầu" empty-text="Hợp đồng thầu bạn được phép xem sẽ hiện ở đây." @row-click="open">
      <template #cell-tender_name="{ row }"><strong>{{ row.tender_name }}</strong><span class="sub">{{ row.contract_no || 'Chưa có số hợp đồng' }}</span></template>
      <template #cell-term="{ row }">
        {{ formatDate(row.start_date) }} - {{ formatDate(row.end_date) }}
        <span class="sub" :class="{ warn: row.expiring_soon }">{{ row.days_left === null ? '' : daysText(row.days_left) }}</span>
      </template>
      <template #cell-standard="{ row }"><span class="badge-line">{{ row.standard_label }}</span><span class="sub">{{ row.sla_label }}</span></template>
      <template #cell-progress="{ row }">
        <UsageMeter :pct="row.quota.usage_pct" :tone="row.tone" :label="`Đã gọi ${formatPct(row.quota.usage_pct)} hạn mức`" />
        <span class="sub">{{ formatPct(row.quota.usage_pct) }} hạn mức, giá trị {{ compactVnd(row.contract_value) }}</span>
      </template>
      <template #cell-call_offs="{ row }">{{ row.open_call_offs }}<span v-if="row.red_call_offs > 0" class="sub warn">{{ row.red_call_offs }} đơn Đỏ</span></template>
      <template #cell-status="{ row }"><BaseStatusPill :status="row.status" /></template>
    </BaseDataTable>
  </div>
</template>

<style scoped>
.sub { display: block; font-size: var(--font-size-12); color: var(--color-text-muted); }
.sub.warn { color: var(--color-semantic-danger-text); }
.badge-line { display: inline-block; max-width: 28ch; }
</style>
