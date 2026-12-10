<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { newRequestId } from '../../core/requestId'
import { runAction, useAsync } from '../../core/useAsync'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { loadWarehouses, issueQueue, postIssueLines, simulateIssueLines } from './wmsApi'
import { deadlineTone, parseScan, qtyText } from './wmsLogic'
import type { IssueQueueRow, IssueSim } from './wmsTypes'

interface EditLine {
  item: string
  qty: string
  lot: string
  locked: boolean
}

const warehouse = ref('')
const warehouses = useAsync(loadWarehouses, 'Không tải được danh sách kho.')
const queue = useAsync(() => issueQueue(warehouse.value), 'Không tải được danh sách cần giao.')
const selected = ref<IssueQueueRow | null>(null)
const lines = ref<EditLine[]>([])
const active = ref(0)
const scan = ref('')
const sim = ref<IssueSim | null>(null)
const busy = ref(false)
const requestId = ref(newRequestId())
const message = ref<string | null>(null)
const route = useRoute()

// Liên kết sâu /vita/inventory-ops/issue/:name: mở thẳng phiếu cần giao; không còn trong hàng đợi thì nói rõ.
watch(
  () => [queue.data.value, route.params.name] as const,
  ([rows, name]) => {
    if (typeof name !== 'string' || name === '' || rows === null || rows === undefined || selected.value?.name === name) return
    const hit = rows.find((r) => r.name === name)
    if (hit !== undefined) pick(hit)
    else message.value = `Phiếu ${name} không còn trong danh sách cần giao (đã xuất hoặc bạn không có quyền với kho này).`
  },
  { immediate: true },
)

function pick(r: IssueQueueRow): void {
  selected.value = r
  lines.value = r.lines.map((l) => ({ item: l.item, qty: l.qty, lot: l.lot, locked: l.lot !== '' }))
  active.value = 0
  sim.value = null
  message.value = null
  requestId.value = newRequestId()
}
function onScan(): void {
  const code = parseScan(scan.value)
  scan.value = ''
  const l = lines.value[active.value]
  if (code === null || !l) return
  if (l.locked) {
    message.value = `Dòng ${l.item} có lô chỉ định ${l.lot}, không đổi được.`
    return
  }
  l.lot = code
  sim.value = null
  message.value = null
}
const payload = computed(() => lines.value.map((l) => ({ item: l.item, qty: l.qty, lot: l.lot })))

async function review(): Promise<void> {
  const r = selected.value
  if (!r) return
  busy.value = true
  const ok = await runAction(async () => {
    sim.value = await simulateIssueLines(r.warehouse, payload.value)
  }, toastError)
  busy.value = false
  if (ok && sim.value && !sim.value.ok) message.value = sim.value.message
}
async function confirm(): Promise<void> {
  const r = selected.value
  if (!r || !sim.value?.ok || busy.value) return
  busy.value = true
  const ok = await runAction(() => postIssueLines(r.warehouse, payload.value, requestId.value, r.name), toastError)
  busy.value = false
  if (ok) {
    toastOk('Đã xuất kho và chuyển việc sang Đã soạn')
    selected.value = null
    sim.value = null
    await queue.reload()
  }
}
</script>

<template>
  <ForbiddenView v-if="queue.forbidden.value" :code="queue.forbidden.value" />
  <div v-else class="bpage" data-testid="issue-view">
    <BasePageHeader eyebrow="Kho" title="Xuất hàng" subtitle="Chọn phiếu cần giao, quét lô, xem lại rồi xác nhận" />
    <p v-if="queue.error.value" class="bnote error" role="alert">{{ queue.error.value }}</p>
    <p v-if="message && !selected" class="bnote warn" role="status" data-testid="issue-deeplink-note">{{ message }}</p>
    <div class="filters">
      <label class="bfield">
        <span class="blabel">Kho</span>
        <select v-if="(warehouses.data.value ?? []).length > 0" v-model="warehouse" @change="queue.reload"><option value="">Tất cả kho</option><option v-for="w in warehouses.data.value" :key="w">{{ w }}</option></select>
        <input v-else v-model="warehouse" placeholder="Tên kho" @change="queue.reload" />
      </label>
    </div>
    <div class="split">
      <section aria-label="Phiếu cần giao">
        <h2 class="sec">Cần giao ({{ queue.data.value?.length ?? 0 }})</h2>
        <p v-if="queue.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
        <p v-else-if="(queue.data.value ?? []).length === 0" class="bnote">Không có phiếu cần soạn.</p>
        <ul class="list">
          <li v-for="r in queue.data.value" :key="r.name">
            <button type="button" class="item" :aria-pressed="selected?.name === r.name" @click="pick(r)">
              <strong>{{ r.job_id }}</strong> · {{ r.recipient || '—' }}
              <span class="meta">{{ r.warehouse }} · {{ r.lines.length }} dòng<template v-if="r.deadline"> · hạn {{ formatDate(r.deadline) }}</template></span>
              <BaseStatusPill v-if="deadlineTone(r.deadline_band)" :label="deadlineTone(r.deadline_band)?.label ?? ''" :tone="deadlineTone(r.deadline_band)?.tone ?? 'neutral'" />
            </button>
          </li>
        </ul>
      </section>
      <section v-if="selected" aria-label="Xuất hàng">
        <h2 class="sec">Phiếu {{ selected.job_id }}</h2>
        <form class="scan" @submit.prevent="onScan">
          <label class="bfield"><span class="blabel">Quét hoặc gõ lô cho dòng đang chọn</span><input v-model="scan" autocomplete="off" inputmode="text" data-testid="issue-scan" /></label>
          <button type="submit" class="bbtn">Gán lô</button>
        </form>
        <p v-if="message" class="bnote warn" role="status">{{ message }}</p>
        <div class="btable-wrap">
          <table class="btable">
            <thead><tr><th scope="col">Chọn</th><th scope="col">Mặt hàng</th><th scope="col" class="num">SL</th><th scope="col">Lô</th></tr></thead>
            <tbody>
              <tr v-for="(l, i) in lines" :key="i">
                <td><input v-model="active" type="radio" :value="i" :aria-label="`Chọn dòng ${l.item}`" /></td>
                <td>{{ l.item }}</td><td class="num">{{ qtyText(l.qty) }}</td>
                <td>{{ l.lot || 'FEFO tự chọn' }} <BaseStatusPill v-if="l.locked" label="Lô chỉ định khóa" tone="info" /></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="bar">
          <button type="button" class="bbtn" :disabled="busy" @click="review">Xem lại</button>
          <button type="button" class="bbtn primary" :disabled="busy || !sim?.ok" @click="confirm">Xác nhận xuất</button>
        </div>
        <section v-if="sim" aria-live="polite" data-testid="issue-review">
          <h3 class="sec">Xem lại: {{ sim.ok ? 'hợp lệ' : 'có lỗi' }}</h3>
          <ul v-if="sim.ok" class="plain">
            <li v-for="(l, i) in sim.lines" :key="i"><strong>{{ l.item }}</strong> x {{ qtyText(l.qty) }}: {{ l.picks.map((p) => `${p.lot || 'không lô'} x ${qtyText(p.qty)}`).join(', ') }}<template v-if="l.shortage !== '0'"> (thiếu {{ qtyText(l.shortage) }})</template></li>
          </ul>
          <p v-else class="bnote error" role="alert">{{ sim.message }}</p>
        </section>
      </section>
    </div>
  </div>
</template>

<style scoped>
.filters { display: flex; gap: var(--space-12); margin-bottom: var(--space-12); }
.split { display: grid; grid-template-columns: minmax(260px, 1fr) minmax(0, 2fr); gap: var(--space-16); align-items: start; }
.sec { font-size: var(--font-size-16); margin: 0 0 var(--space-8); }
.list, .plain { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-8); }
.item { width: 100%; text-align: left; display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-10); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--v-bg-page); font: inherit; cursor: pointer; }
.item[aria-pressed='true'] { border-color: var(--color-brand-primary); }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.scan { display: flex; gap: var(--space-8); align-items: flex-end; margin-bottom: var(--space-8); }
.scan .bfield { flex: 1; }
.bar { display: flex; gap: var(--space-8); margin: var(--space-12) 0; }
@media (max-width: 768px) { .split { grid-template-columns: minmax(0, 1fr); } .bar .bbtn { flex: 1; } }
</style>
