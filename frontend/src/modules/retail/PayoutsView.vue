<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { describeError } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { BATCH_STATUS } from './logic'
import * as api from './ops'
import type { Row } from './ops'

const COLS = [
  { key: 'name', label: 'Mã lô' },
  { key: 'batch_type', label: 'Kỳ' },
  { key: 'period_to', label: 'Đến ngày' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'total_gross', label: 'Tổng gộp', align: 'right' as const },
  { key: 'total_pit', label: 'Thuế TNCN', align: 'right' as const },
  { key: 'total_net', label: 'Thực chi', align: 'right' as const },
]
const rows = ref<Row[]>([])
const loading = ref(false)
const busy = ref(false)
const notice = ref('')
const detail = ref<Row | null>(null)
const monthEnd = ref('')
const evalRows = ref<Row[] | null>(null)

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await api.listBatches()
  } catch (e) {
    toastError(describeError(e, 'Không tải được lô chi.'))
  } finally {
    loading.value = false
  }
}
async function create(type: 'WEEKLY' | 'MONTHLY'): Promise<void> {
  busy.value = true
  notice.value = ''
  try {
    const r = await api.createBatch(type)
    const skipped = (r['skipped'] as string[]).join('; ')
    notice.value = r['name'] ? `Đã tạo lô ${String(r['name'])} (${String(r['lines'])} người). ${skipped}` : `Không có khoản nào đủ điều kiện chi. ${skipped}`
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không tạo được lô chi.'))
  } finally {
    busy.value = false
  }
}
async function open(name: string): Promise<void> {
  try {
    detail.value = await api.getBatch(name)
  } catch (e) {
    toastError(describeError(e, 'Không mở được lô.'))
  }
}
async function act(action: string): Promise<void> {
  busy.value = true
  const name = String(detail.value?.['name'])
  try {
    await api.batchAction(name, action)
    toastOk('Đã cập nhật lô chi')
    await load()
    await open(name)
  } catch (e) {
    toastError(describeError(e, 'Không thực hiện được.'))
  } finally {
    busy.value = false
  }
}
async function evaluate(): Promise<void> {
  if (monthEnd.value === '') return toastError('Chọn ngày cuối tháng')
  try {
    evalRows.value = await api.evaluateMonth(monthEnd.value)
    toastOk('Đã đánh giá phần giữ lại')
  } catch (e) {
    toastError(describeError(e, 'Không đánh giá được.'))
  }
}
const d = computed(() => detail.value ?? {})
onMounted(() => void load())
</script>

<template>
  <div class="bpage" data-testid="payouts">
    <router-link to="/vita/retail/partners" class="crumb">&larr; Cộng tác viên</router-link>
    <BasePageHeader title="Lô chi hoa hồng" subtitle="Gom hoa hồng chờ chi theo tuần hoặc tháng, khấu trừ thuế TNCN, duyệt rồi chi. Người duyệt phải khác người tạo lô." />
    <div class="bpage-actions" style="display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px">
      <button type="button" class="bbtn primary" :disabled="busy" data-testid="batch-weekly" @click="create('WEEKLY')">Tạo lô tuần</button>
      <button type="button" class="bbtn" :disabled="busy" data-testid="batch-monthly" @click="create('MONTHLY')">Tạo lô tháng</button>
      <label class="hint">Đánh giá phần giữ lại, cuối tháng <input v-model="monthEnd" type="date" data-field="month-end" /></label>
      <button type="button" class="bbtn" data-testid="eval-month" @click="evaluate">Đánh giá</button>
    </div>
    <p v-if="notice" class="notice" data-testid="batch-notice">{{ notice }}</p>
    <div v-if="evalRows" class="notice" data-testid="eval-result">
      <span v-if="evalRows.length === 0">Không có khoản giữ lại cần đánh giá.</span>
      <ul v-else><li v-for="r in evalRows" :key="String(r['partner'])">{{ r['partner'] }}: giữ {{ formatVnd(String(r['hold'])) }}, trả {{ formatVnd(String(r['release'])) }}, mất {{ formatVnd(String(r['forfeit'])) }} {{ (r['reasons'] as string[]).join('; ') }}</li></ul>
    </div>
    <BaseDataTable :columns="COLS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="loading" clickable empty-title="Chưa có lô chi" @row-click="(r: Row) => open(String(r['name']))">
      <template #cell-batch_type="{ row }">{{ row['batch_type'] === 'WEEKLY' ? 'Tuần' : 'Tháng' }}</template>
      <template #cell-status="{ row }"><BaseStatusPill :label="BATCH_STATUS[String(row['status'])] ?? ''" :tone="row['status'] === 'PAID' ? 'success' : row['status'] === 'CANCELLED' ? 'danger' : 'warning'" /></template>
      <template #cell-total_gross="{ row }">{{ formatVnd(String(row['total_gross'])) }}</template>
      <template #cell-total_pit="{ row }">{{ formatVnd(String(row['total_pit'])) }}</template>
      <template #cell-total_net="{ row }">{{ formatVnd(String(row['total_net'])) }}</template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="detail !== null" :title="`Lô ${String(d['name'] ?? '')}`" @close="detail = null">
      <div v-if="detail" data-testid="batch-detail">
        <p><BaseStatusPill :label="BATCH_STATUS[String(d['status'])] ?? ''" tone="info" /> Thực chi <strong>{{ formatVnd(String(d['total_net'])) }}</strong> (gộp {{ formatVnd(String(d['total_gross'])) }}, thuế {{ formatVnd(String(d['total_pit'])) }})</p>
        <table class="stack-table">
          <thead><tr><th>CTV</th><th>Hình thức</th><th class="num">Gộp</th><th class="num">Thuế</th><th class="num">Thực nhận</th><th>Ghi chú</th></tr></thead>
          <tbody><tr v-for="l in (d['lines'] as Row[])" :key="String(l['partner'])"><td>{{ l['full_name'] || l['partner'] }}</td><td>{{ l['pay_via'] === 'BANK' ? 'Chuyển khoản' : 'Qua lương' }}</td><td class="num">{{ formatVnd(String(l['gross'])) }}</td><td class="num">{{ formatVnd(String(l['pit'])) }}</td><td class="num">{{ formatVnd(String(l['net'])) }}</td><td>{{ l['note'] || '—' }}</td></tr></tbody>
        </table>
        <p v-if="d['notes']" class="hint">Bỏ qua: {{ d['notes'] }}</p>
        <div style="display: flex; gap: 8px; margin-top: 12px">
          <button v-if="d['status'] === 'DRAFT'" type="button" class="bbtn primary" :disabled="busy" data-testid="batch-approve" @click="act('approve')">Duyệt lô</button>
          <button v-if="d['status'] === 'APPROVED'" type="button" class="bbtn primary" :disabled="busy" data-testid="batch-pay" @click="act('pay')">Đánh dấu đã chi</button>
          <button v-if="d['status'] === 'DRAFT' || d['status'] === 'APPROVED'" type="button" class="bbtn danger" :disabled="busy" data-testid="batch-cancel" @click="act('cancel')">Hủy lô</button>
        </div>
      </div>
    </BaseSlideOverDrawer>
  </div>
</template>
