<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { setSalesTarget } from './opsApi'
import { funnel, scanOverdueDeals } from './wapi'
import type { Funnel, OverdueScan } from './wtypes'

const data = ref<Funnel | null>(null)
const scopeAll = ref(false)
const error = ref<string | null>(null)
const route = useRoute()
const stalledEl = ref<HTMLElement | null>(null)
const pct = (v: string | null | undefined): string => (v === null || v === undefined ? '—' : `${v}%`)
const canTarget = computed(() => session.data !== null && can(session.data, 'mod_crm', 'approve'))
const tForm = ref({ person: '', amount: '' })
const tBusy = ref(false)
async function saveTarget(): Promise<void> {
  const q = data.value?.quarter
  if (q === undefined) return
  tBusy.value = true
  try {
    await setSalesTarget(tForm.value.person.trim(), 'QUARTER', q.year, q.q, tForm.value.amount.trim())
    toastOk(`Đã đặt mục tiêu quý ${q.q}/${q.year}`)
    tForm.value = { person: '', amount: '' }
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không đặt được mục tiêu.'))
  } finally {
    tBusy.value = false
  }
}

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
    if (route.query.xem === 'dung_yen') {
      await nextTick()
      stalledEl.value?.scrollIntoView({ block: 'start' })
    }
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
      <template v-if="data.quarter">
        <h3 class="blabel" data-testid="funnel-quarter">Mục tiêu quý {{ data.quarter.q }}/{{ data.quarter.year }}</h3>
        <p class="hint">
          Mục tiêu của bạn: <strong>{{ data.quarter.target === null ? 'chưa đặt' : formatVnd(data.quarter.target) }}</strong>
          <template v-if="data.quarter.target !== null && data.quarter.source !== 'QUARTER'"> (suy từ {{ data.quarter.source === 'MONTH' ? 'tổng các tháng' : 'mục tiêu năm chia 4' }})</template>
          · Tỷ lệ thắng 12 tháng: <strong data-testid="funnel-winrate">{{ pct(data.win_rate?.rate) }}</strong> ({{ data.win_rate?.won ?? 0 }} thắng / {{ data.win_rate?.lost ?? 0 }} thua)
        </p>
        <div class="btable-wrap">
          <table class="btable" data-testid="funnel-sales">
            <thead><tr><th>Nhân viên</th><th class="num">Mục tiêu</th><th class="num">Đã ký</th><th class="num">Có trọng số</th><th class="num">Độ phủ</th><th class="num">Deal mở</th><th class="num">Đứng yên</th></tr></thead>
            <tbody>
              <tr v-for="r in data.sales ?? []" :key="r.sales_person">
                <td>{{ r.sales_person }}</td><td class="num">{{ r.target === null ? '—' : formatVnd(r.target) }}</td><td class="num">{{ formatVnd(r.signed) }}</td><td class="num">{{ formatVnd(r.weighted) }}</td>
                <td class="num">{{ r.coverage === null ? '—' : `${r.coverage}x` }}</td><td class="num">{{ r.open_deals }}</td><td class="num">{{ r.stalled }}</td>
              </tr>
              <tr v-if="(data.sales ?? []).length === 0"><td colspan="7" class="hint">Không có dữ liệu.</td></tr>
            </tbody>
          </table>
        </div>
        <form v-if="canTarget" class="bform" data-testid="target-form" @submit.prevent="saveTarget">
          <div class="bfield"><label for="tg-p">Đặt mục tiêu quý cho (tài khoản)</label><input id="tg-p" v-model="tForm.person" required /></div>
          <div class="bfield"><label for="tg-a">Số tiền (VND)</label><input id="tg-a" v-model="tForm.amount" inputmode="decimal" required /></div>
          <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="tBusy">Lưu mục tiêu</button></div></div>
        </form>
        <h3 class="blabel">Chuyển đổi giữa các bước (365 ngày)</h3>
        <div v-for="c in data.conversion ?? []" :key="c.pipeline" class="btable-wrap" data-testid="funnel-conversion">
          <table class="btable">
            <caption class="hint" style="text-align: left">{{ c.pipeline }}</caption>
            <thead><tr><th>Bước</th><th class="num">Đã qua bước sau</th><th class="num">Thua</th><th class="num">Đang chờ</th><th class="num">Tỷ lệ</th></tr></thead>
            <tbody><tr v-for="st in c.stages" :key="st.stage"><td>{{ st.stage }}</td><td class="num">{{ st.advanced }}</td><td class="num">{{ st.lost }}</td><td class="num">{{ st.pending }}</td><td class="num">{{ pct(st.rate) }}</td></tr></tbody>
          </table>
        </div>
        <section ref="stalledEl" data-testid="funnel-stalled">
          <h3 class="blabel">Deal đứng yên trên {{ data.stalled?.days ?? 14 }} ngày ({{ data.stalled?.count ?? 0 }})</h3>
          <p v-if="(data.stalled?.items ?? []).length === 0" class="hint">Không có deal nào đứng yên.</p>
          <ul>
            <li v-for="d in data.stalled?.items ?? []" :key="d.name"><router-link :to="`/vita/crm/deals/${encodeURIComponent(d.name)}`">{{ d.title || d.name }}</router-link> · {{ d.stage }} · {{ formatVnd(d.amount) }} · {{ d.days }} ngày · {{ d.sales_person }}</li>
          </ul>
        </section>
      </template>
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
