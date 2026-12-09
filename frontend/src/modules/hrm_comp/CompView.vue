<script setup lang="ts">
import { onMounted, ref, useId } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { closeRun, fetchRules, runPeriod, simulateRun } from './api'
import { isPeriod, parseRunRows } from './logic'
import type { RuleRow, RunResult, SimulateResult } from './types'

const uid = useId()
const period = ref('')
const rowsText = ref('[]')
const metricsText = ref('{}')
const rules = ref<RuleRow[]>([])
const sim = ref<SimulateResult | null>(null)
const result = ref<RunResult | null>(null)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const canCreate = (): boolean => session.data !== null && can(session.data, 'mod_hrm_comp', 'create')
const canApprove = (): boolean => session.data !== null && can(session.data, 'mod_hrm_comp', 'approve')

const canSeeRules = (): boolean => {
  const b = session.data
  return b !== null && ['view_cost_margin', 'write', 'approve', 'create'].some((a) => can(b, 'mod_hrm_comp', a))
}

async function guard(fn: () => Promise<void>, fallback: string): Promise<void> {
  busy.value = true
  error.value = null
  try {
    await fn()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, fallback)
  } finally {
    busy.value = false
  }
}

function inputs(): { rows: Record<string, unknown>[]; metrics: Record<string, string> } | null {
  if (!isPeriod(period.value)) {
    error.value = 'Kỳ phải có dạng YYYY-MM.'
    return null
  }
  const parsed = parseRunRows(rowsText.value)
  if ('error' in parsed) {
    error.value = parsed.error
    return null
  }
  try {
    return { rows: parsed.rows as unknown as Record<string, unknown>[], metrics: JSON.parse(metricsText.value) as Record<string, string> }
  } catch {
    error.value = 'Chỉ số công ty không phải JSON hợp lệ.'
    return null
  }
}

onMounted(() => {
  if (canSeeRules()) void guard(async () => void (rules.value = await fetchRules()), 'Không tải được rule.')
})

const simulate = (): Promise<void> =>
  guard(async () => {
    const i = inputs()
    if (i) sim.value = await simulateRun(period.value, i.rows, i.metrics)
  }, 'Không mô phỏng được.')

const run = (): Promise<void> =>
  guard(async () => {
    const i = inputs()
    if (i) result.value = await runPeriod(period.value, i.rows, i.metrics)
  }, 'Không chạy được bảng lương.')

const close = (): Promise<void> =>
  guard(async () => {
    await closeRun(period.value)
  }, 'Không chốt được bảng lương.')
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="comp-title" data-testid="comp">
    <div class="page-head"><h1 id="comp-title">Lương thưởng</h1></div>
    <p v-if="error" class="state error" role="alert" data-testid="comp-error">{{ error }}</p>

    <section class="panel" aria-labelledby="comp-rules" data-testid="comp-rules">
      <h2 id="comp-rules">Rule đang hiệu lực</h2>
      <p v-if="rules.length === 0" class="hint">Chưa có rule.</p>
      <table v-else class="data-table">
        <thead><tr><th scope="col">Mã</th><th scope="col">Loại</th><th scope="col">Hiệu lực từ</th><th scope="col">Vị trí</th></tr></thead>
        <tbody>
          <tr v-for="r in rules" :key="`${r.code}@${r.effective_from}`">
            <th scope="row">{{ r.code }}<span v-if="r.manual"> (nhập tay)</span></th>
            <td>{{ r.kind }}</td>
            <td>{{ r.effective_from }}</td>
            <td>{{ r.positions.length === 0 ? 'Tất cả' : r.positions.join(', ') }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <form class="panel" novalidate aria-labelledby="comp-run" @submit.prevent="simulate">
      <h2 id="comp-run">Chạy lương theo kỳ</h2>
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-p`">Kỳ (YYYY-MM)</label>
          <input :id="`${uid}-p`" v-model="period" name="period" autocomplete="off" />
        </div>
        <div class="field">
          <label :for="`${uid}-m`">Chỉ số công ty (JSON)</label>
          <textarea :id="`${uid}-m`" v-model="metricsText" name="metrics" rows="3" />
        </div>
        <div class="field">
          <label :for="`${uid}-r`">Dòng nhân viên (JSON)</label>
          <textarea :id="`${uid}-r`" v-model="rowsText" name="rows" rows="6" />
        </div>
      </div>
      <div class="form-actions">
        <button type="submit" class="btn" :disabled="busy">Mô phỏng (không ghi)</button>
        <button v-if="canCreate()" type="button" class="btn primary" :disabled="busy" @click="run">Chạy lương</button>
        <button v-if="canApprove()" type="button" class="btn" :disabled="busy || period === ''" @click="close">Chốt bảng lương</button>
      </div>
      <p class="hint">Chạy lại cùng kỳ không tạo dòng trùng; dòng đã chốt không tính lại.</p>
    </form>

    <section v-if="sim" class="panel" aria-labelledby="comp-sim" data-testid="comp-sim">
      <h2 id="comp-sim">Kết quả mô phỏng</h2>
      <p>Thực chi: {{ formatVnd(sim.totals.net) }}; tổng thu nhập {{ formatVnd(sim.totals.gross) }}; thuế {{ formatVnd(sim.totals.pit) }}; giữ lại {{ formatVnd(sim.totals.held) }} ({{ sim.totals.employees }} người)</p>
      <table class="data-table">
        <thead><tr><th scope="col">Nhân viên</th><th scope="col">Tổng thu nhập</th><th scope="col">Thực nhận</th></tr></thead>
        <tbody>
          <tr v-for="s in sim.sheets" :key="s.employee">
            <th scope="row">{{ s.employee }}</th><td>{{ formatVnd(s.gross) }}</td><td>{{ formatVnd(s.net) }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <p v-if="result" class="state" role="status" data-testid="comp-result">
      Tạo mới {{ result.created.length }}, tính lại {{ result.recomputed.length }}, bỏ qua đã chốt {{ result.skipped_closed.length }}.
    </p>
  </section>
</template>
