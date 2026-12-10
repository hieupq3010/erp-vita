<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { describeError } from '../../core/apiError'
import { formatVnd, parseDec } from '../../core/money'
import BaseIcon from '../../design-system/BaseIcon.vue'
import { toastError } from '../../design-system/toast'
import { simulateEmployee } from './api'
import { periodOf } from './logic'
import { metricValue } from './ruleForm'
import type { SimulateEmployeeResult } from './types'

/**
 * Khung Mô phỏng thu nhập một nhân viên giả định: tính bằng server (Decimal), KHÔNG ghi DB.
 * `draft` là quy tắc đang soạn (thay bản cùng mã) để xem trước tác động trước khi lưu.
 */
const props = defineProps<{ draft: Record<string, unknown> | null; metricNames: readonly string[]; positions: readonly string[]; id: string }>()

const period = ref(periodOf(new Date()))
const position = ref('')
const salary = ref('10000000')
const pit = ref('0')
const values = ref<Record<string, string>>({})
const result = ref<SimulateEmployeeResult | null>(null)
const busy = ref(false)
const error = ref('')

const names = computed(() => [...new Set([...props.metricNames, ...(result.value?.metrics_used ?? [])])].sort())
watch(
  names,
  (list) => {
    for (const n of list) if (!(n in values.value)) values.value[n] = ''
  },
  { immediate: true },
)

async function run(): Promise<void> {
  error.value = ''
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(period.value)) return void (error.value = 'Chọn kỳ lương hợp lệ.')
  const base = parseDec(salary.value)
  const tax = parseDec(pit.value)
  if (base === null || base.n < 0n || tax === null || tax.n < 0n) return void (error.value = 'Lương cứng và thuế TNCN phải là số không âm.')
  const metrics: Record<string, string> = {}
  for (const n of names.value) {
    const v = metricValue(values.value[n] ?? '')
    if (v === null) return void (error.value = `Chỉ tiêu "${n}" phải là số.`)
    metrics[n] = v
  }
  busy.value = true
  try {
    result.value = await simulateEmployee({ period: period.value, position: position.value, base_salary: salary.value.trim(), metrics, pit: pit.value.trim(), draft_rule: props.draft })
  } catch (e) {
    error.value = describeError(e, 'Không mô phỏng được.')
    toastError(error.value)
  } finally {
    busy.value = false
  }
}
const money = (v: string): string => formatVnd(v)
const isOne = (v: string): boolean => {
  const d = parseDec(v)
  return d !== null && d.n === 10n ** BigInt(d.s)
}
</script>

<template>
  <section class="sim" :aria-labelledby="`${id}-h`" data-testid="simulate-frame">
    <h2 :id="`${id}-h`" class="blabel sim-h">Mô phỏng thu nhập <small>Không ghi dữ liệu</small></h2>
    <p class="bnote">{{ draft ? 'Đang tính kèm quy tắc bạn đang soạn (thay bản cùng mã).' : 'Tính theo các quy tắc đang hiệu lực của kỳ đã chọn.' }}</p>
    <form class="bform" novalidate @submit.prevent="run">
      <div class="bfield"><label :for="`${id}-p`">Kỳ lương</label><input :id="`${id}-p`" v-model="period" type="month" /></div>
      <div class="bfield">
        <label :for="`${id}-pos`">Vị trí</label>
        <select :id="`${id}-pos`" v-model="position"><option value="">Mọi vị trí</option><option v-for="p in positions" :key="p" :value="p">{{ p }}</option></select>
      </div>
      <div class="bfield"><label :for="`${id}-b`">Lương cứng (đ)</label><input :id="`${id}-b`" v-model="salary" inputmode="decimal" autocomplete="off" data-testid="sim-salary" /></div>
      <div class="bfield"><label :for="`${id}-t`">Thuế TNCN (đ)</label><input :id="`${id}-t`" v-model="pit" inputmode="decimal" autocomplete="off" /></div>
      <div v-for="n in names" :key="n" class="bfield">
        <label :for="`${id}-m-${n}`">Chỉ tiêu: {{ n }}</label>
        <input :id="`${id}-m-${n}`" v-model="values[n]" inputmode="decimal" autocomplete="off" placeholder="0" :data-testid="`sim-metric-${n}`" />
      </div>
      <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy" data-testid="sim-run"><BaseIcon name="flask" :size="16" />Mô phỏng</button></div>
    </form>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>

    <div v-if="result" data-testid="sim-result">
      <dl class="bstats">
        <div class="bstat"><dt>Tổng thu nhập</dt><dd data-testid="sim-gross">{{ money(result.gross) }}</dd></div>
        <div class="bstat"><dt>Thuế TNCN</dt><dd>{{ money(result.pit) }}</dd></div>
        <div class="bstat"><dt>Thực nhận</dt><dd data-testid="sim-net">{{ money(result.net) }}</dd></div>
        <div class="bstat"><dt>Giữ lại</dt><dd>{{ money(result.held) }}</dd></div>
      </dl>
      <p v-if="result.draft_applied" class="bnote">Kết quả đã gồm quy tắc đang soạn.</p>
      <table class="btable">
        <thead><tr><th scope="col">Khoản</th><th scope="col" class="num">Đã chi</th><th scope="col" class="num">Giữ lại</th><th scope="col">Diễn giải</th></tr></thead>
        <tbody>
          <tr v-for="l in result.lines" :key="l.code">
            <td>{{ l.code }}</td>
            <td class="num">{{ money(l.paid) }}</td>
            <td class="num">{{ money(l.held) }}</td>
            <td>
              <template v-for="t in result.trace.filter((x) => x.code === l.code)" :key="t.code">
                <span v-if="!t.gates_ok">Chưa đạt điều kiện: {{ t.failed_gates.join('; ') }}</span>
                <span v-else-if="t.disposition !== 'PAY'">Xử lý: {{ t.disposition === 'HOLD' ? 'giữ lại' : 'cắt' }}</span>
                <span v-else-if="!isOne(t.multiplier)">Hệ số {{ t.multiplier }}</span>
                <span v-else>Đạt điều kiện</span>
              </template>
              <span v-if="l.manual">Nhập tay</span>
            </td>
          </tr>
          <tr v-if="result.lines.length === 0"><td colspan="4">Không có khoản thưởng nào áp dụng.</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.sim .btable td.num, .sim .btable th.num { white-space: nowrap; }
.sim-h { display: flex; align-items: baseline; gap: var(--space-8); margin-top: var(--space-20); }
.sim-h small { text-transform: none; font-weight: normal; color: var(--color-text-muted); font-size: var(--font-size-12); }
.bstats { margin-top: var(--space-12); }
.bstat dd { font-size: var(--font-size-18); }
.sim .btable { margin-top: var(--space-8); }
</style>
