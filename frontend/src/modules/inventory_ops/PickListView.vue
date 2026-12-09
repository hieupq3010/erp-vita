<script setup lang="ts">
import { computed, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { runAction, useAsync } from '../../core/useAsync'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { waveNext } from './logic'
import type { WaveState } from './types'
import { advanceWave, createWaveJobs, listWaves, loadWarehouses, simulateWaveJobs, waveCandidates, waveDetail } from './wmsApi'
import { qtyText } from './wmsLogic'
import type { WaveCandidate, WaveSim } from './wmsTypes'

const warehouse = ref('')
const warehouses = useAsync(loadWarehouses, 'Không tải được danh sách kho.')
const candidates = ref<WaveCandidate[]>([])
const picked = ref<string[]>([])
const plan = ref<WaveSim | null>(null)
const title = ref('')
const busy = ref(false)
const waves = useAsync(listWaves, 'Không tải được danh sách phiếu soạn.')

const STATE_LABEL: Readonly<Record<WaveState, string>> = { DRAFT: 'Nháp', RELEASED: 'Đã phát', PICKING: 'Đang soạn', DONE: 'Đã soạn xong', CANCELLED: 'Đã hủy' }
const canCreate = computed(() => picked.value.length > 0 && warehouse.value.trim() !== '')

async function guard(fn: () => Promise<void>): Promise<void> {
  busy.value = true
  await runAction(fn, toastError)
  busy.value = false
}
const loadCandidates = (): Promise<void> =>
  guard(async () => {
    picked.value = []
    plan.value = null
    candidates.value = warehouse.value.trim() === '' ? [] : await waveCandidates(warehouse.value.trim())
  })
const simulate = (): Promise<void> =>
  guard(async () => {
    plan.value = await simulateWaveJobs(warehouse.value.trim(), picked.value)
    title.value = 'Phiếu soạn gộp (mô phỏng)'
  })
const create = (): Promise<void> =>
  guard(async () => {
    const r = await createWaveJobs(warehouse.value.trim(), picked.value)
    toastOk(`Đã tạo phiếu soạn ${r.name}`)
    await waves.reload()
    await loadCandidates()
  })
const advance = (name: string, to: WaveState): Promise<void> =>
  guard(async () => {
    await advanceWave(name, to)
    toastOk(`Đã chuyển sang ${STATE_LABEL[to]}`)
    await waves.reload()
  })
const view = (name: string): Promise<void> =>
  guard(async () => {
    plan.value = await waveDetail(name)
    title.value = `Phiếu soạn ${name}`
  })
const print = (): void => window.print()
</script>

<template>
  <ForbiddenView v-if="waves.forbidden.value" :code="waves.forbidden.value" />
  <div v-else class="bpage" data-testid="pick-list">
    <BasePageHeader eyebrow="Kho" title="Soạn gộp (Wave Picking)" subtitle="Chọn nhiều việc, gộp lô theo FEFO, in phiếu soạn tách chủ hàng" />
    <div class="no-print">
      <div class="filters">
        <label class="bfield">
          <span class="blabel">Kho</span>
          <select v-if="(warehouses.data.value ?? []).length > 0" v-model="warehouse" @change="loadCandidates"><option value="">Chọn kho</option><option v-for="w in warehouses.data.value" :key="w">{{ w }}</option></select>
          <input v-else v-model="warehouse" placeholder="Tên kho" @change="loadCandidates" />
        </label>
      </div>
      <p v-if="warehouse && candidates.length === 0 && !busy" class="bnote">Kho này không có việc nào ở bước Cần soạn.</p>
      <ul class="list">
        <li v-for="c in candidates" :key="c.name">
          <label class="item"><input v-model="picked" type="checkbox" :value="c.name" /> <span><strong>{{ c.recipient || c.name }}</strong> <span class="meta">{{ c.owner || 'Chưa gán chủ hàng' }} · {{ c.lines.map((l) => `${l.item} x ${qtyText(l.qty)}`).join(', ') }}</span></span></label>
        </li>
      </ul>
      <div class="bar">
        <button type="button" class="bbtn" :disabled="busy || !canCreate" @click="simulate">Xem phiếu soạn</button>
        <button type="button" class="bbtn primary" :disabled="busy || !canCreate" @click="create">Tạo phiếu soạn</button>
      </div>
    </div>

    <section v-if="plan" class="sheet" aria-live="polite" data-testid="wave-plan">
      <header class="sheet-head"><h2>{{ title }}</h2><button type="button" class="bbtn no-print" @click="print">In phiếu</button></header>
      <p v-for="(s, i) in plan.shortages" :key="i" class="bnote error">Thiếu {{ qtyText(s.qty) }} {{ s.item }} cho {{ s.order_id }}</p>
      <div v-for="g in plan.owners" :key="g.owner" class="own">
        <h3>Chủ hàng: {{ g.owner }}</h3>
        <div v-for="i in g.items" :key="i.item" class="btable-wrap">
          <table class="btable">
            <caption class="cap">{{ i.item_name }} ({{ i.item }}) · tổng {{ i.pack_text }}</caption>
            <thead><tr><th scope="col">Lô</th><th scope="col">Hạn</th><th scope="col" class="num">Số lượng</th></tr></thead>
            <tbody><tr v-for="l in i.lots" :key="l.lot"><td>{{ l.lot || '—' }}</td><td>{{ l.expiry ? formatDate(l.expiry) : '—' }}</td><td class="num">{{ qtyText(l.qty) }}</td></tr></tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="no-print" aria-label="Phiếu soạn đã tạo">
      <h2 class="sec">Phiếu soạn đã tạo</h2>
      <p v-if="(waves.data.value ?? []).length === 0" class="bnote">Chưa có phiếu soạn gộp.</p>
      <article v-for="w in waves.data.value" :key="w.name" class="card">
        <strong>{{ w.name }}</strong> <span class="meta">{{ w.warehouse }} · {{ w.lines }} dòng</span>
        <BaseStatusPill :label="STATE_LABEL[w.status]" :tone="w.status === 'DONE' ? 'success' : w.status === 'CANCELLED' ? 'neutral' : 'info'" />
        <span class="acts">
          <button type="button" class="bbtn" :disabled="busy" @click="view(w.name)">Xem</button>
          <button v-for="n in waveNext(w.status)" :key="n" type="button" class="bbtn" :class="{ danger: n === 'CANCELLED' }" :disabled="busy" @click="advance(w.name, n)">{{ STATE_LABEL[n] }}</button>
        </span>
      </article>
    </section>
  </div>
</template>

<style scoped>
.filters { display: flex; gap: var(--space-12); margin-bottom: var(--space-12); }
.list { list-style: none; margin: 0 0 var(--space-12); padding: 0; display: flex; flex-direction: column; gap: var(--space-8); }
.item { display: flex; gap: var(--space-8); align-items: flex-start; padding: var(--space-10); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); cursor: pointer; }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.bar, .acts { display: flex; flex-wrap: wrap; gap: var(--space-8); }
.sheet { margin: var(--space-16) 0; }
.sheet-head { display: flex; justify-content: space-between; align-items: center; }
.own h3 { font-size: var(--font-size-14); margin: var(--space-12) 0 var(--space-4); }
.cap { text-align: left; font-weight: var(--font-weight-medium); padding: var(--space-8) var(--space-10); }
.btable-wrap { max-height: none; }
.sec { font-size: var(--font-size-16); margin: var(--space-16) 0 var(--space-8); }
.card { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); padding: var(--space-10); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); margin-bottom: var(--space-8); }
.acts { margin-left: auto; }
</style>
<style>
@media print {
  html body #app { display: block !important; }
  .brail, .bside, .btop, .no-print { display: none !important; }
}
</style>
