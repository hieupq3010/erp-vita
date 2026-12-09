<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { can } from '../../core/access'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import { runAction, useAsync } from '../../core/useAsync'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseField from '../../design-system/BaseField.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { loadMinMax, loadWorkspace, saveRule } from './towerApi'
import { LIGHT_INFO, MODE_LABEL, nonNegative, STRATEGY_LABEL } from './towerLogic'
import type { MinMaxRow } from './towerTypes'

const board = useAsync(loadMinMax, 'Không tải được bảng Min/Max.')
const items = useAsync(loadWorkspace, 'Không tải được danh sách mặt hàng.')
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_tender_moq', 'write'))
const open = ref(false)
const busy = ref(false)
const error = ref<string | null>(null)
const form = reactive({ item: '', warehouse: '', strategy: 'MTS_MIN_MAX', reorder_level: '0', max_qty: '0', lead_production: '0', lead_transit_sea: '0', lead_transit_air: '0', lead_customs_qc: '0', lead_buffer: '0', required_date: '' })

const COLS: TableColumn[] = [
  { key: 'item', label: 'Mặt hàng / kho' },
  { key: 'stock', label: 'Tồn hợp lệ / dự báo', align: 'right' },
  { key: 'range', label: 'Min - Max', align: 'right' },
  { key: 'suggest', label: 'Đề nghị mua', align: 'right' },
  { key: 'light', label: 'Đèn lead time' },
  { key: 'latest_po', label: 'Hạn đặt hàng (biển)' },
]
const rowName = (r: { name: string }): string => r.name
const lead = (k: 'lead_production' | 'lead_transit_sea' | 'lead_transit_air' | 'lead_customs_qc' | 'lead_buffer'): number | null => {
  const v = form[k].trim()
  return /^\d{1,3}$/.test(v) ? Number(v) : null
}

function edit(r: MinMaxRow | null): void {
  error.value = null
  Object.assign(form, r === null ? { item: '', warehouse: '', strategy: 'MTS_MIN_MAX', reorder_level: '0', max_qty: '0', required_date: '' } : { item: r.item, warehouse: r.warehouse, strategy: r.strategy, reorder_level: r.reorder_level, max_qty: r.max_qty, required_date: r.required_date ?? '' })
  open.value = true
}

async function save(): Promise<void> {
  const lv = nonNegative(form.reorder_level)
  const mx = nonNegative(form.max_qty)
  const days = [lead('lead_production'), lead('lead_transit_sea'), lead('lead_transit_air'), lead('lead_customs_qc'), lead('lead_buffer')]
  if (form.item.trim() === '') error.value = 'Chọn mặt hàng'
  else if (lv === null || mx === null) error.value = 'Mức tối thiểu và tối đa phải là số không âm'
  else if (Number(mx) < Number(lv)) error.value = 'Mức tối đa phải lớn hơn hoặc bằng mức tối thiểu'
  else if (days.some((d) => d === null)) error.value = 'Số ngày lead time phải là số nguyên từ 0 đến 999'
  else {
    error.value = null
    busy.value = true
    const ok = await runAction(
      () => saveRule({ item: form.item.trim(), warehouse: form.warehouse.trim(), strategy: form.strategy, reorder_level: lv, max_qty: mx, lead_production: days[0] ?? 0, lead_transit_sea: days[1] ?? 0, lead_transit_air: days[2] ?? 0, lead_customs_qc: days[3] ?? 0, lead_buffer: days[4] ?? 0, required_date: form.required_date }),
      (m) => toastError(m),
      'Không lưu được quy tắc.',
    )
    busy.value = false
    if (ok) {
      toastOk('Đã lưu quy tắc Min/Max')
      open.value = false
      await board.reload()
    }
  }
}
</script>

<template>
  <ForbiddenView v-if="board.forbidden.value" :code="board.forbidden.value" />
  <div v-else class="bpage" data-testid="minmax-view">
    <BasePageHeader eyebrow="Thầu & MOQ" title="Nối kho Min/Max" subtitle="Tồn hợp lệ so với mức Min/Max và đèn lead time theo ngày cần hàng">
      <template #actions><button v-if="canWrite" type="button" class="bbtn primary" @click="edit(null)">Thêm quy tắc</button></template>
    </BasePageHeader>
    <p v-if="board.error.value" class="bnote error" role="alert">{{ board.error.value }}</p>
    <BaseDataTable :columns="COLS" :rows="board.data.value ?? []" :row-key="rowName" :clickable="canWrite" :loading="board.loading.value" empty-title="Chưa có quy tắc Min/Max" @row-click="edit">
      <template #cell-item="{ row }"><strong>{{ row['item'] }}</strong><br /><span class="meta">{{ row['warehouse'] || 'Mọi kho' }} - {{ STRATEGY_LABEL[String(row['strategy'])] ?? row['strategy'] }}</span></template>
      <template #cell-stock="{ row }">{{ row['eligible_on_hand'] }} / {{ row['forecast'] }}</template>
      <template #cell-range="{ row }">{{ row['reorder_level'] }} - {{ row['max_qty'] }}</template>
      <template #cell-suggest="{ row }"><BaseStatusPill v-if="(row as MinMaxRow).needs_mr" :label="`Mua ${(row as MinMaxRow).suggest_qty}`" tone="warning" /><span v-else class="meta">Đủ hàng</span></template>
      <template #cell-light="{ row }">
        <BaseStatusPill :label="LIGHT_INFO[(row as MinMaxRow).light].label" :tone="LIGHT_INFO[(row as MinMaxRow).light].tone" />
        <span v-if="(row as MinMaxRow).light !== 'NONE'" class="meta"> {{ MODE_LABEL[(row as MinMaxRow).mode] ?? (row as MinMaxRow).mode }}</span>
      </template>
      <template #cell-latest_po="{ row }">{{ formatDate(row['latest_po']) }}</template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="open" title="Quy tắc Min/Max và lead time" @close="open = false">
      <form class="bform" novalidate @submit.prevent="save">
        <BaseField label="Mặt hàng *" full>
          <input v-model="form.item" list="mm-items" autocomplete="off" spellcheck="false" />
          <datalist id="mm-items"><option v-for="i in items.data.value?.items ?? []" :key="i" :value="i" /></datalist>
        </BaseField>
        <BaseField label="Kho"><input v-model="form.warehouse" autocomplete="off" /></BaseField>
        <BaseField label="Chiến lược">
          <select v-model="form.strategy"><option v-for="(l, k) in STRATEGY_LABEL" :key="k" :value="k">{{ l }}</option></select>
        </BaseField>
        <BaseField label="Mức tối thiểu (Min)"><input v-model="form.reorder_level" inputmode="decimal" /></BaseField>
        <BaseField label="Mức tối đa (Max)"><input v-model="form.max_qty" inputmode="decimal" /></BaseField>
        <BaseField label="Sản xuất (ngày)"><input v-model="form.lead_production" inputmode="numeric" /></BaseField>
        <BaseField label="Vận chuyển biển (ngày)"><input v-model="form.lead_transit_sea" inputmode="numeric" /></BaseField>
        <BaseField label="Vận chuyển bay (ngày)"><input v-model="form.lead_transit_air" inputmode="numeric" /></BaseField>
        <BaseField label="Hải quan + kiểm định (ngày)"><input v-model="form.lead_customs_qc" inputmode="numeric" /></BaseField>
        <BaseField label="Đệm nội bộ (ngày)"><input v-model="form.lead_buffer" inputmode="numeric" /></BaseField>
        <BaseField label="Ngày cần hàng" full><input v-model="form.required_date" type="date" /></BaseField>
        <p v-if="error" class="bnote error full" role="alert">{{ error }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="open = false">Hủy</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="save">Lưu quy tắc</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.full { grid-column: 1 / -1; }
</style>
