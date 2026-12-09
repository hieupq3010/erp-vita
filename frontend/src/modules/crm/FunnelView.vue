<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { funnel, scanOverdueDeals } from './wapi'
import type { Funnel, OverdueScan } from './wtypes'

const data = ref<Funnel | null>(null)
const scopeAll = ref(false)
const error = ref<string | null>(null)

function sorted(map: Record<string, string>): { key: string; value: string }[] {
  return Object.entries(map)
    .map(([key, value]) => ({ key, value }))
    .sort((a, b) => Number(b.value) - Number(a.value))
}
const byPipeline = computed(() => sorted(data.value?.by_pipeline ?? {}))
const bySales = computed(() => sorted(data.value?.by_sales ?? {}))
const maxPipe = computed(() => Math.max(1, ...byPipeline.value.map((r) => Number(r.value))))

async function load(): Promise<void> {
  try {
    data.value = await funnel(scopeAll.value)
    error.value = null
  } catch (e) {
    error.value = describeError(e, 'Không tải được phễu.')
  }
}
// Quét deal quá hạn SLA: người có quyền duyệt xem danh sách (dry-run) rồi mới đóng; server kiểm lại quyền.
const canScan = computed(() => session.data !== null && can(session.data, 'mod_crm', 'approve'))
const scan = ref<OverdueScan | null>(null)
const closing = ref(false)
async function runScan(): Promise<void> {
  try {
    scan.value = await scanOverdueDeals(true)
  } catch (e) {
    toastError(describeError(e, 'Không quét được deal quá hạn.'))
  }
}
async function closeOverdue(): Promise<void> {
  closing.value = false
  try {
    const r = await scanOverdueDeals(false)
    toastOk(`Đã đóng ${r.closed.length} deal quá hạn`)
    scan.value = null
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không đóng được deal quá hạn.'))
  }
}
watch(scopeAll, () => void load())
onMounted(() => void load())
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Phễu bán hàng" subtitle="Giá trị có trọng số (giá trị deal nhân xác suất) của các deal đang mở." />
    <div class="bchips" role="group" aria-label="Phạm vi">
      <button type="button" class="bchip" :aria-pressed="!scopeAll" @click="scopeAll = false">Của tôi</button>
      <button type="button" class="bchip" :aria-pressed="scopeAll" @click="scopeAll = true">Toàn công ty</button>
    </div>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-else-if="data === null" class="hint" role="status">Đang tải…</p>
    <template v-else>
      <h3 class="blabel">Theo luồng</h3>
      <p v-if="byPipeline.length === 0" class="hint">Chưa có deal đang mở.</p>
      <ul style="list-style: none; padding: 0; display: grid; gap: var(--space-8)">
        <li v-for="r in byPipeline" :key="r.key">
          <div style="display: flex; justify-content: space-between"><span>{{ r.key }}</span><strong>{{ formatVnd(r.value) }}</strong></div>
          <div class="bskel" :style="{ width: `${Math.max(2, (Number(r.value) / maxPipe) * 100)}%`, height: '8px', animation: 'none', background: 'var(--color-brand-primary-strong)' }" role="presentation" />
        </li>
      </ul>
      <h3 class="blabel">Theo nhân viên kinh doanh</h3>
      <div class="btable-wrap">
        <table class="btable">
          <thead><tr><th>Nhân viên</th><th class="num">Giá trị có trọng số</th></tr></thead>
          <tbody>
            <tr v-for="r in bySales" :key="r.key"><td>{{ r.key }}</td><td class="num">{{ formatVnd(r.value) }}</td></tr>
            <tr v-if="bySales.length === 0"><td colspan="2" class="hint">Không có dữ liệu.</td></tr>
          </tbody>
        </table>
      </div>
      <template v-if="canScan">
        <h3 class="blabel">Deal quá hạn SLA</h3>
        <p class="hint">Deal đang mở quá hạn bước đủ ngày ân hạn sẽ được đóng thành Thua (có lý do, ghi nhật ký, báo người phụ trách). Chạy tự động mỗi ngày.</p>
        <div><button type="button" class="bbtn" @click="runScan">Quét deal quá hạn</button></div>
        <template v-if="scan">
          <p v-if="scan.candidates.length === 0" class="bnote">Không có deal nào quá hạn trên {{ scan.grace_days }} ngày.</p>
          <template v-else>
            <ul>
              <li v-for="c in scan.candidates" :key="c.name"><router-link :to="`/vita/crm/deals/${encodeURIComponent(c.name)}`">{{ c.name }}</router-link> ở bước {{ c.stage }}, quá {{ c.days_over }} ngày</li>
            </ul>
            <div><button type="button" class="bbtn danger" @click="closing = true">Đóng {{ scan.candidates.length }} deal quá hạn</button></div>
          </template>
        </template>
      </template>
    </template>
    <BaseConfirmModal :open="closing" title="Đóng deal quá hạn" message="Các deal trong danh sách sẽ chuyển sang Thua; có thể mở lại từng deal sau đó." confirm-label="Đóng deal" danger @confirm="closeOverdue" @cancel="closing = false" />
  </div>
</template>
