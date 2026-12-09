<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { loadTower } from './towerApi'
import UsageMeter from './UsageMeter.vue'
import { LIGHT_INFO, MODE_LABEL, STRATEGY_LABEL } from './towerLogic'
import type { DueCallOff, MinMaxRow, PoolRow, TowerTender } from './towerTypes'

const router = useRouter()
const load = useAsync(loadTower, 'Không tải được Control Tower.')
const tw = computed(() => load.data.value)

const COLS_T: TableColumn[] = [
  { key: 'tender_name', label: 'Gói thầu' },
  { key: 'usage', label: 'Đã dùng hạn mức' },
  { key: 'remaining', label: 'Còn gọi được', align: 'right' },
  { key: 'open_call_offs', label: 'Đơn đang mở', align: 'right' },
  { key: 'next_delivery', label: 'Giao tiếp theo' },
]
const COLS_D: TableColumn[] = [
  { key: 'tender', label: 'Gói thầu' },
  { key: 'qty', label: 'Số lượng', align: 'right' },
  { key: 'delivery_date', label: 'Ngày giao' },
  { key: 'days', label: 'Còn lại' },
]
const COLS_L: TableColumn[] = [
  { key: 'item', label: 'Mặt hàng' },
  { key: 'light', label: 'Đèn lead time' },
  { key: 'latest_po', label: 'Hạn đặt hàng (biển)' },
  { key: 'mode', label: 'Gợi ý vận chuyển' },
]
const COLS_P: TableColumn[] = [
  { key: 'importer', label: 'Rổ' },
  { key: 'moq', label: 'Tiến độ MOQ' },
  { key: 'mov', label: 'Tiến độ MOV' },
]

function dayText(d: number): string {
  if (d < 0) return `Trễ ${-d} ngày`
  return d === 0 ? 'Hôm nay' : `${d} ngày`
}
const rowName = (r: { name: string }): string => r.name
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="control-tower">
    <BasePageHeader eyebrow="Thầu & MOQ" title="Control Tower" subtitle="Hạn mức hợp đồng thầu, lịch giao, đèn lead time và rổ gom MOQ trong một màn hình">
      <template #actions>
        <router-link class="bbtn" to="/vita/tender/workspace">Đơn gọi hàng</router-link>
        <router-link class="bbtn" to="/vita/tender/minmax">Nối kho Min/Max</router-link>
        <router-link class="bbtn" to="/vita/tender/baskets">Rổ gom MOQ</router-link>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-else-if="tw">
      <dl class="bstats">
        <div class="bstat"><dt>Hợp đồng thầu</dt><dd>{{ tw.kpi.tenders }}</dd></div>
        <div class="bstat"><dt>Đơn gọi đang mở</dt><dd>{{ tw.kpi.open_call_offs }}</dd></div>
        <div class="bstat"><dt>Giao trong 14 ngày</dt><dd>{{ tw.kpi.due_soon }}</dd></div>
        <div class="bstat"><dt>Hạn mức &ge; 95%</dt><dd>{{ tw.kpi.usage_critical }}</dd></div>
        <div class="bstat"><dt>Lead time đỏ</dt><dd>{{ tw.kpi.lead_red }}</dd></div>
        <div class="bstat"><dt>Rổ gần đủ MOQ</dt><dd>{{ tw.kpi.pools_near_moq }}</dd></div>
      </dl>

      <span class="blabel">Hạn mức hợp đồng thầu</span>
      <BaseDataTable :columns="COLS_T" :rows="tw.tenders" :row-key="rowName" clickable empty-title="Chưa có hợp đồng thầu" @row-click="(r: TowerTender) => router.push(`/vita/tender/${r.name}`)">
        <template #cell-tender_name="{ row }"><strong>{{ row['tender_name'] }}</strong><br /><span class="meta">{{ row['customer'] }}</span></template>
        <template #cell-usage="{ row }">
          <UsageMeter :pct="row['usage_pct']" :tone="row['tone']" :label="`Đã dùng ${row['usage_pct']}% hạn mức`" />
          <span class="meta">{{ row['called'] }} / {{ row['effective'] }} ({{ row['usage_pct'] }}%)</span>
        </template>
        <template #cell-remaining="{ row }">{{ row['remaining'] }}</template>
        <template #cell-next_delivery="{ row }">{{ formatDate(row['next_delivery']) }}</template>
      </BaseDataTable>

      <span class="blabel">Lịch giao sắp tới (14 ngày)</span>
      <BaseDataTable :columns="COLS_D" :rows="tw.due_soon" :row-key="rowName" empty-title="Không có đơn giao trong 14 ngày tới">
        <template #cell-qty="{ row }">{{ row['qty'] }}</template>
        <template #cell-delivery_date="{ row }">{{ formatDate(row['delivery_date']) }}</template>
        <template #cell-days="{ row }"><BaseStatusPill :label="dayText((row as unknown as DueCallOff).days)" :tone="(row as unknown as DueCallOff).days <= 3 ? 'danger' : 'warning'" /></template>
      </BaseDataTable>

      <span class="blabel">Cảnh báo lead time</span>
      <BaseDataTable :columns="COLS_L" :rows="tw.lead_alerts" :row-key="rowName" empty-title="Mọi mặt hàng còn đủ thời gian đặt hàng">
        <template #cell-item="{ row }">{{ row['item'] }} <span class="meta">{{ STRATEGY_LABEL[String(row['strategy'])] ?? row['strategy'] }}</span></template>
        <template #cell-light="{ row }"><BaseStatusPill :label="LIGHT_INFO[(row as unknown as MinMaxRow).light].label" :tone="LIGHT_INFO[(row as unknown as MinMaxRow).light].tone" /></template>
        <template #cell-latest_po="{ row }">{{ formatDate(row['latest_po']) }}</template>
        <template #cell-mode="{ row }">{{ MODE_LABEL[String(row['mode'])] ?? row['mode'] }}</template>
      </BaseDataTable>

      <span class="blabel">Rổ gom MOQ đang mở</span>
      <BaseDataTable :columns="COLS_P" :rows="tw.pools" :row-key="rowName" clickable empty-title="Không có rổ đang mở" @row-click="(r: PoolRow) => router.push(`/vita/tender/pools/${r.name}`)">
        <template #cell-importer="{ row }">{{ row['importer'] || row['name'] }}</template>
        <template #cell-moq="{ row }">
          <UsageMeter :pct="row['moq_pct']" :label="`Đạt ${row['moq_pct']}% MOQ`" />
          <span class="meta">{{ row['qty'] }} / {{ row['moq_qty'] }} ({{ row['moq_pct'] }}%)</span>
        </template>
        <template #cell-mov="{ row }">
          <UsageMeter :pct="row['mov_pct']" :label="`Đạt ${row['mov_pct']}% MOV`" />
          <span class="meta">{{ row['mov_pct'] }}% MOV</span>
        </template>
      </BaseDataTable>
    </template>
  </div>
</template>

<style scoped>
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
</style>
