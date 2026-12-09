<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../../core/access'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { loadBasket, lockPool, postCost, saveLines, simulateCost } from './towerApi'
import { cleanLines, COMMIT_LABEL, COMMIT_TONE, draftTotals, emptyLine, isBalanced, lockReasonText, METHOD_LABEL, nonNegative, PARTICIPANT_LABEL, toInput, validateLines } from './towerLogic'
import type { CostSim, LineInput } from './towerTypes'
import UsageMeter from './UsageMeter.vue'

const route = useRoute()
const pool = computed(() => String(route.params['name'] ?? ''))
const load = useAsync(() => loadBasket(pool.value), 'Không tải được rổ gom MOQ.')
const b = computed(() => load.data.value)
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_tender_moq', 'write'))
const canLock = computed(() => session.data !== null && can(session.data, 'mod_tender_moq', 'lock_unlock'))
const lines = reactive<LineInput[]>([])
const hasLedger = computed(() => (b.value?.ledger.length ?? 0) > 0)
const editable = computed(() => canWrite.value && b.value !== null && !b.value.locked && !hasLedger.value)
const draft = computed(() => draftTotals(lines))
const msg = ref<string | null>(null)
const busy = ref(false)
const confirmLock = ref(false)
const cost = reactive({ type: '', amount: '', method: 'WEIGHT' })
const sim = ref<CostSim | null>(null)
const lockMsg = ref<string[]>([])

watch(b, (v) => {
  if (v) lines.splice(0, lines.length, ...v.lines.map(toInput))
}, { immediate: true })

const balanced = computed(() => (sim.value ? isBalanced(sim.value.amount, sim.value.allocations.map((a) => a.amount)) : false))
const cumulative = computed(() => b.value?.lines.map((l) => ({ name: l.participant, total: l.landed_total })) ?? [])

async function act(fn: () => Promise<unknown>, ok: string, fallback: string): Promise<boolean> {
  busy.value = true
  const done = await runAction(fn, (m) => toastError(m), fallback)
  busy.value = false
  if (done) {
    toastOk(ok)
    await load.reload()
  }
  return done
}

async function saveAll(): Promise<void> {
  msg.value = validateLines(lines)
  if (msg.value === null) await act(() => saveLines(pool.value, cleanLines(lines)), 'Đã lưu các dòng của rổ', 'Không lưu được các dòng.')
}

async function runSim(): Promise<void> {
  msg.value = null
  sim.value = null
  const a = nonNegative(cost.amount)
  if (a === null || Number(a) <= 0) {
    msg.value = 'Chi phí phải là số lớn hơn 0'
    return
  }
  busy.value = true
  await runAction(async () => (sim.value = await simulateCost(pool.value, a, cost.method)), (m) => (msg.value = m), 'Không mô phỏng được phân bổ.')
  busy.value = false
}

async function post(): Promise<void> {
  if (cost.type.trim() === '') {
    msg.value = 'Nhập loại chi phí'
    return
  }
  const ok = await act(() => postCost(pool.value, cost.type.trim(), cost.amount.trim(), cost.method), 'Đã ghi sổ mua chung', 'Không ghi sổ được.')
  if (ok) Object.assign(cost, { type: '', amount: '' })
  if (ok) sim.value = null
}

async function lock(): Promise<void> {
  confirmLock.value = false
  lockMsg.value = []
  busy.value = true
  await runAction(
    async () => {
      const r = await lockPool(pool.value)
      if (r.locked) toastOk('Đã khoá rổ')
      else lockMsg.value = r.reasons.map(lockReasonText)
    },
    (m) => toastError(m),
    'Không khoá được rổ.',
  )
  busy.value = false
  await load.reload()
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="pool-basket">
    <BasePageHeader eyebrow="Rổ gom MOQ" :title="b?.importer || `Rổ ${pool}`" :subtitle="b ? (b.pool_type === 'CO_PURCHASE' ? 'Mua chung với đối tác' : 'Rổ nội bộ') : ''">
      <template #actions>
        <router-link class="bbtn" to="/vita/tender/baskets">Tất cả rổ</router-link>
        <button v-if="canLock && b && !b.locked" type="button" class="bbtn primary" :disabled="busy" @click="confirmLock = true">Khoá rổ</button>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-else-if="b">
      <p v-if="lockMsg.length > 0" class="bnote error" role="alert" data-testid="lock-reasons">Chưa khoá được rổ: {{ lockMsg.join('; ') }}.</p>
      <p v-if="msg" class="bnote error" role="alert">{{ msg }}</p>
      <p class="status"><BaseStatusPill :status="b.locked ? 'LOCKED' : 'OPEN_POOL'" /></p>
      <div class="bars">
        <div><span class="meta">MOQ: {{ b.qty }} / {{ b.moq_qty }} ({{ b.moq_pct }}%)</span><UsageMeter :pct="b.moq_pct" :label="`Đạt ${b.moq_pct}% MOQ`" /></div>
        <div><span class="meta">MOV: {{ b.value }} / {{ b.mov_amount }} đồng ({{ b.mov_pct }}%)</span><UsageMeter :pct="b.mov_pct" :label="`Đạt ${b.mov_pct}% MOV`" /></div>
      </div>
      <p v-if="!b.locked && b.lock_reasons.length > 0" class="bnote warn">Điều kiện khoá còn thiếu: {{ b.lock_reasons.map(lockReasonText).join('; ') }}.</p>

      <span class="blabel">Các bên tham gia</span>
      <p v-if="hasLedger" class="bnote">Rổ đã có bút toán chi phí chung nên không thay dòng được, để sổ không lệch.</p>
      <div class="btable-wrap">
        <table class="btable lines">
          <thead><tr><th>Bên tham gia</th><th>Loại</th><th>Cam kết</th><th>Mặt hàng</th><th class="num">SL</th><th class="num">Giá trị FOB</th><th class="num">Trọng lượng kg</th><th class="num">CBM</th><th v-if="hasLedger" class="num">Chi phí chung</th><th v-if="editable"><span class="visually-hidden">Xóa</span></th></tr></thead>
          <tbody>
            <tr v-for="(l, i) in lines" :key="i">
              <template v-if="editable">
                <td><input v-model="l.participant" aria-label="Bên tham gia" autocomplete="off" /></td>
                <td><select v-model="l.participant_type" aria-label="Loại bên"><option v-for="(t, k) in PARTICIPANT_LABEL" :key="k" :value="k">{{ t }}</option></select></td>
                <td><select v-model="l.commitment_status" aria-label="Cam kết"><option v-for="(t, k) in COMMIT_LABEL" :key="k" :value="k">{{ t }}</option></select></td>
                <td><input v-model="l.item" aria-label="Mặt hàng" autocomplete="off" /></td>
                <td><input v-model="l.qty" class="n" inputmode="decimal" aria-label="Số lượng" /></td>
                <td><input v-model="l.fob_value" class="n" inputmode="decimal" aria-label="Giá trị FOB" /></td>
                <td><input v-model="l.weight_kg" class="n" inputmode="decimal" aria-label="Trọng lượng" /></td>
                <td><input v-model="l.volume_cbm" class="n" inputmode="decimal" aria-label="Thể tích" /></td>
                <td><button type="button" class="bbtn ghost" aria-label="Xóa dòng" @click="lines.splice(i, 1)">Xóa</button></td>
              </template>
              <template v-else>
                <td>{{ l.participant }}</td>
                <td>{{ PARTICIPANT_LABEL[l.participant_type] ?? l.participant_type }}</td>
                <td><BaseStatusPill :label="COMMIT_LABEL[l.commitment_status] ?? l.commitment_status" :tone="COMMIT_TONE[l.commitment_status] ?? 'neutral'" /></td>
                <td>{{ l.item || '—' }}</td>
                <td class="num">{{ l.qty }}</td><td class="num">{{ l.fob_value }}</td><td class="num">{{ l.weight_kg }}</td><td class="num">{{ l.volume_cbm }}</td>
                <td v-if="hasLedger" class="num">{{ cumulative[i]?.total }}</td>
              </template>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="editable" class="row">
        <button type="button" class="bbtn" @click="lines.push(emptyLine())">Thêm dòng</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="saveAll">Lưu các dòng</button>
        <span class="meta" data-testid="draft-totals">Đang nhập: {{ draft.qty }} SL, {{ draft.value }} đồng tính vào MOQ/MOV (đối tác chưa xác nhận không tính)</span>
      </div>

      <span class="blabel">Sổ mua chung (Landed Cost)</span>
      <form v-if="canWrite && !b.locked" class="bform cost" novalidate @submit.prevent="runSim">
        <label class="bfield"><span class="lbl">Loại chi phí</span><input v-model="cost.type" autocomplete="off" placeholder="Ví dụ: cước vận chuyển" /></label>
        <label class="bfield"><span class="lbl">Số tiền (đồng)</span><input v-model="cost.amount" inputmode="numeric" autocomplete="off" @input="sim = null" /></label>
        <label class="bfield"><span class="lbl">Cách chia</span><select v-model="cost.method" @change="sim = null"><option v-for="(t, k) in METHOD_LABEL" :key="k" :value="k">{{ t }}</option></select></label>
        <div class="bfield actions"><button type="submit" class="bbtn" :disabled="busy">Mô phỏng chia</button><button type="button" class="bbtn primary" :disabled="busy || sim === null || !balanced" @click="post">Ghi sổ</button></div>
      </form>
      <div v-if="sim" class="bnote" role="status" data-testid="cost-sim">
        <strong>Tổng phân bổ {{ sim.allocated_total }} = tổng gốc {{ sim.amount }}</strong> ({{ balanced ? 'khớp tuyệt đối' : 'LỆCH, không ghi sổ' }}).
        <ul class="alloc"><li v-for="a in sim.allocations" :key="a.line">{{ a.participant }}: <strong>{{ a.amount }}</strong></li></ul>
      </div>
      <div class="btable-wrap">
        <table class="btable">
          <thead><tr><th>Loại chi phí</th><th>Cách chia</th><th>Ngày ghi</th><th class="num">Số tiền</th></tr></thead>
          <tbody>
            <tr v-for="e in b.ledger" :key="e.name"><td>{{ e.cost_type }}</td><td>{{ METHOD_LABEL[e.method] ?? e.method }}</td><td>{{ formatDate(e.posted_on) }}</td><td class="num">{{ e.amount }}</td></tr>
            <tr v-if="b.ledger.length === 0"><td colspan="4" class="meta">Chưa có bút toán chi phí chung.</td></tr>
          </tbody>
        </table>
      </div>
    </template>
    <BaseConfirmModal :open="confirmLock" title="Khoá rổ gom MOQ" message="Khoá rổ khi đủ MOQ/MOV và các đối tác đã xác nhận hoặc đặt cọc. Sau khi khoá không sửa dòng nữa." confirm-label="Khoá rổ" :busy="busy" @confirm="lock" @cancel="confirmLock = false" />
  </div>
</template>

<style scoped>
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.status { margin: 0 0 var(--space-12); }
.bars { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-16); margin-bottom: var(--space-12); }
.lines input, .lines select { width: 100%; min-width: 80px; font: inherit; font-size: var(--font-size-13); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); padding: var(--space-4) var(--space-6); background: var(--v-bg-page); color: var(--color-text-body); }
.lines input.n { text-align: right; min-width: 72px; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); margin-top: var(--space-8); }
.cost { grid-template-columns: repeat(4, minmax(0, 1fr)); align-items: end; }
.lbl { font-size: var(--font-size-12); color: var(--color-text-tertiary); }
.actions { flex-direction: row; gap: var(--space-8); }
.alloc { margin: var(--space-8) 0 0; padding-left: var(--space-16); }
@media (max-width: 768px) { .bars, .cost { grid-template-columns: minmax(0, 1fr); } }
</style>
