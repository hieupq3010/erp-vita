<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { newRequestId } from '../../core/requestId'
import { runAction, useAsync } from '../../core/useAsync'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { fromScaled, toScaled } from './logic'
import { checkSerials, inboundList, receiveInbound, simulateInbound } from './wmsApi'
import { addScanned, parseScan, qtyText } from './wmsLogic'
import type { InboundRow, InboundSim, SerialCheck } from './wmsTypes'

interface Row {
  item: string
  tracking: string
  needsExpiry: boolean
  remaining: string
  qty: string
  lot: string
  expiry: string
  serials: string[]
  scan: string
  check: SerialCheck | null
}

const load = useAsync(() => inboundList(''), 'Không tải được phiếu chờ nhận.')
const current = ref<InboundRow | null>(null)
const rows = ref<Row[]>([])
const sim = ref<InboundSim | null>(null)
const busy = ref(false)
const requestId = ref(newRequestId())
const dupNote = ref<string | null>(null)
const route = useRoute()

function remaining(r: InboundRow, i: number): string {
  const l = r.lines[i]
  if (!l) return '0'
  return fromScaled((toScaled(l.ordered) ?? 0n) - (toScaled(l.received) ?? 0n))
}
function open(r: InboundRow): void {
  current.value = r
  rows.value = r.lines.map((l, i) => ({ item: l.item, tracking: l.tracking, needsExpiry: l.needs_expiry, remaining: remaining(r, i), qty: remaining(r, i), lot: '', expiry: '', serials: [], scan: '', check: null }))
  sim.value = null
  requestId.value = newRequestId()
}
function payload(): { item: string; qty: string; lot: string; expiry: string; serials: string[] }[] {
  return rows.value.filter((x) => (x.tracking === 'serial' ? x.serials.length > 0 : (toScaled(x.qty) ?? 0n) > 0n)).map((x) => ({ item: x.item, qty: x.tracking === 'serial' ? String(x.serials.length) : x.qty, lot: x.lot, expiry: x.expiry, serials: x.serials }))
}
async function scanSerial(row: Row): Promise<void> {
  const code = parseScan(row.scan)
  row.scan = ''
  if (code === null || !current.value) return
  const r = addScanned(row.serials, code)
  row.serials = r.list
  row.qty = String(row.serials.length)
  dupNote.value = r.duplicate ? `Serial ${code} bị quét trùng.` : null
  const cur = current.value
  await runAction(async () => {
    row.check = await checkSerials(cur.name, row.item, row.serials)
  }, toastError)
}
async function simulate(): Promise<void> {
  const cur = current.value
  if (!cur) return
  busy.value = true
  await runAction(async () => {
    sim.value = await simulateInbound(cur.name, payload())
  }, toastError)
  busy.value = false
}
async function confirm(): Promise<void> {
  const cur = current.value
  if (!cur || busy.value) return
  busy.value = true
  const ok = await runAction(() => receiveInbound(cur.name, payload(), requestId.value), toastError)
  busy.value = false
  if (ok) {
    toastOk('Đã nhập kho')
    current.value = null
    await load.reload()
  }
}
const noErrors = (s: InboundSim | null): boolean => s !== null && Object.keys(s.errors).length === 0

// Liên kết sâu /vita/inventory-ops/receipt/:name (mã phiếu hoặc mã đơn mua).
watch(
  () => [load.data.value, route.params.name] as const,
  ([list, name]) => {
    if (typeof name !== 'string' || name === '' || list === null || list === undefined || current.value?.name === name) return
    const hit = list.find((r) => r.name === name || r.po === name)
    if (hit !== undefined) open(hit)
    else dupNote.value = `Phiếu ${name} không còn chờ nhận.`
  },
  { immediate: true },
)
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="receipt-view">
    <BasePageHeader eyebrow="Kho" title="Nhận hàng theo đơn mua" subtitle="Đối chiếu số lượng, lô, hạn dùng và serial trước khi nhập kho" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="dupNote && !current" class="bnote warn" role="status">{{ dupNote }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <div v-else class="split">
      <section aria-label="Phiếu chờ nhận">
        <h2 class="sec">Chờ nhận ({{ load.data.value?.length ?? 0 }})</h2>
        <p v-if="(load.data.value ?? []).length === 0" class="bnote">Không có đơn mua chờ nhận.</p>
        <ul class="list">
          <li v-for="r in load.data.value" :key="r.name">
            <button type="button" class="item" :aria-pressed="current?.name === r.name" @click="open(r)">
              <strong>{{ r.po }}</strong> · {{ r.supplier }}
              <span class="meta">{{ r.warehouse }} · {{ r.lines.length }} dòng</span>
              <BaseStatusPill :label="r.status" :tone="r.status === 'Chờ nhận' ? 'info' : 'warning'" />
            </button>
          </li>
        </ul>
      </section>
      <section v-if="current" aria-label="Nhận hàng">
        <h2 class="sec">{{ current.po }} → {{ current.warehouse }}</h2>
        <p v-if="dupNote" class="bnote warn" role="status">{{ dupNote }}</p>
        <article v-for="r in rows" :key="r.item" class="line">
          <h3>{{ r.item }} <span class="meta">còn nhận tối đa {{ qtyText(r.remaining) }}</span></h3>
          <div class="bform">
            <div v-if="r.tracking !== 'serial'" class="bfield"><label :for="`q-${r.item}`">Số lượng nhận</label><input :id="`q-${r.item}`" v-model="r.qty" inputmode="decimal" /></div>
            <div v-if="r.tracking === 'lot'" class="bfield"><label :for="`l-${r.item}`">Số lô</label><input :id="`l-${r.item}`" v-model="r.lot" /></div>
            <div v-if="r.needsExpiry" class="bfield"><label :for="`e-${r.item}`">Hạn dùng</label><input :id="`e-${r.item}`" v-model="r.expiry" type="date" /></div>
            <div v-if="r.tracking === 'serial'" class="bfield full">
              <label :for="`s-${r.item}`">Quét serial (Enter để thêm) · đã quét {{ r.serials.length }}</label>
              <input :id="`s-${r.item}`" v-model="r.scan" autocomplete="off" @keydown.enter.prevent="scanSerial(r)" />
              <p v-if="r.serials.length > 0" class="meta">{{ r.serials.join(', ') }}</p>
              <p v-if="r.check" class="bnote" :class="r.check.ok ? '' : 'error'" role="status">
                Thiếu {{ r.check.missing.length }}<template v-if="r.check.missing.length"> ({{ r.check.missing.join(', ') }})</template> · Thừa {{ r.check.extra.length }}<template v-if="r.check.extra.length"> ({{ r.check.extra.join(', ') }})</template> · Trùng {{ r.check.duplicate.length }}
              </p>
            </div>
          </div>
        </article>
        <div class="bar">
          <button type="button" class="bbtn" :disabled="busy" @click="simulate">Xem lại</button>
          <button type="button" class="bbtn primary" :disabled="busy || !noErrors(sim)" @click="confirm">Xác nhận nhập kho</button>
        </div>
        <p v-if="sim && noErrors(sim)" class="bnote" aria-live="polite">Hợp lệ. Tổng nhận: {{ qtyText(sim.received_total) }}.</p>
        <ul v-else-if="sim" class="plain" role="alert">
          <li v-for="(codes, k) in sim.errors" :key="k" class="bnote error">Dòng {{ Number(k) + 1 }}: {{ codes.join(', ') }}</li>
        </ul>
      </section>
    </div>
  </div>
</template>

<style scoped>
.split { display: grid; grid-template-columns: minmax(260px, 1fr) minmax(0, 2fr); gap: var(--space-16); align-items: start; }
.sec { font-size: var(--font-size-16); margin: 0 0 var(--space-8); }
.list, .plain { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-8); }
.item { width: 100%; text-align: left; display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-10); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--v-bg-page); font: inherit; cursor: pointer; }
.item[aria-pressed='true'] { border-color: var(--color-brand-primary); }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); font-weight: normal; }
.line { padding: var(--space-12) 0; border-bottom: 1px solid var(--color-border-subtle); }
.line h3 { margin: 0 0 var(--space-8); font-size: var(--font-size-14); }
.bar { display: flex; gap: var(--space-8); margin: var(--space-12) 0; }
@media (max-width: 768px) { .split { grid-template-columns: minmax(0, 1fr); } .bar .bbtn { flex: 1; } }
</style>
