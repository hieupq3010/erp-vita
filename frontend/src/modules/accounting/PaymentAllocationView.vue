<script setup lang="ts">
import { computed, reactive, ref, useId } from 'vue'
import { callMethod, listDocs } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { methodPath } from '../../core/docConfig'
import { formatVnd } from '../../core/money'
import { outstandingPairs, paymentError } from './payment'

interface Draft {
  name: string
  customer: string
  total: string
  creation: string
}
interface Allocation {
  invoice: string
  amount: string
}
interface Result {
  allocations: Allocation[]
  unapplied: string
}

const uid = useId()
const drafts = ref<Draft[]>([])
const due = reactive<Record<string, string>>({})
const payment = ref('')
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const result = ref<Result | null>(null)
const busy = ref(false)

const sorted = computed(() => [...drafts.value].sort((a, b) => (a.creation === b.creation ? a.name.localeCompare(b.name) : a.creation.localeCompare(b.creation))))

listDocs<Draft>('Vita Invoice Draft')
  .then((r) => {
    drafts.value = r
    for (const d of r) due[d.name] = String(d.total)
  })
  .catch((e: unknown) => {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được danh sách hoá đơn.')
  })
  .finally(() => (loading.value = false))

async function simulate(): Promise<void> {
  error.value = paymentError(payment.value)
  result.value = null
  if (error.value !== null) return
  const out = outstandingPairs(sorted.value.map((d) => ({ name: d.name, creation: d.creation, outstanding: due[d.name] ?? '' })))
  if (out.error !== null) {
    error.value = out.error
    return
  }
  busy.value = true
  try {
    result.value = await callMethod<Result>(methodPath('mod_accounting', 'invoice.simulate_payment'), { outstanding: out.pairs, payment: payment.value.trim() })
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không mô phỏng được phân bổ.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="pay-title" data-testid="payment-allocation">
    <router-link to="/vita/accounting" class="crumb">&larr; Hoá đơn nháp</router-link>
    <div class="page-head"><h1 id="pay-title">Phân bổ thanh toán FIFO</h1></div>
    <p class="notice" role="note">Khoản thanh toán được trừ vào hoá đơn cũ nhất trước. Màn này chỉ mô phỏng, không ghi sổ. Hoá đơn nháp được dùng làm khoản phải thu.</p>

    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>
    <p v-else-if="sorted.length === 0" class="state" data-testid="payment-empty">Chưa có hoá đơn nháp để phân bổ.</p>
    <form v-else class="panel" novalidate @submit.prevent="simulate">
      <table class="stack-table" data-testid="due-table">
        <caption class="visually-hidden">Hoá đơn theo thứ tự FIFO</caption>
        <thead><tr><th scope="col">#</th><th scope="col">Hoá đơn</th><th scope="col">Khách hàng</th><th scope="col" class="num">Tổng tiền</th><th scope="col" class="num">Còn nợ (VND)</th></tr></thead>
        <tbody>
          <tr v-for="(d, i) in sorted" :key="d.name" data-testid="due-row">
            <td data-label="#">{{ i + 1 }}</td>
            <td data-label="Hoá đơn">{{ d.name }}</td>
            <td data-label="Khách hàng">{{ d.customer }}</td>
            <td class="num" data-label="Tổng tiền">{{ formatVnd(d.total) }}</td>
            <td class="num" data-label="Còn nợ (VND)"><input v-model="due[d.name]" class="cell-input" inputmode="decimal" autocomplete="off" spellcheck="false" :name="`due-${d.name}`" :aria-label="`Còn nợ của ${d.name}`" :data-due="d.name" /></td>
          </tr>
        </tbody>
      </table>
      <div class="form-grid pay-grid">
        <div class="field">
          <label :for="`${uid}-pay`">Số tiền thanh toán (VND)</label>
          <input :id="`${uid}-pay`" v-model="payment" inputmode="decimal" name="payment" autocomplete="off" spellcheck="false" data-field="payment" :aria-invalid="error !== null && result === null" />
        </div>
      </div>
      <p v-if="error" class="field-error" role="alert" data-testid="payment-error">{{ error }}</p>
      <div class="form-actions">
        <button type="submit" class="btn primary" :disabled="busy" data-testid="payment-simulate">Mô phỏng phân bổ</button>
      </div>
    </form>

    <section v-if="result" class="panel" aria-live="polite" aria-labelledby="alloc-title" data-testid="payment-result">
      <h2 id="alloc-title">Kết quả phân bổ</h2>
      <p v-if="result.allocations.length === 0" class="hint">Không có hoá đơn nào được thanh toán.</p>
      <table v-else class="stack-table">
        <caption class="visually-hidden">Kết quả phân bổ</caption>
        <thead><tr><th scope="col">Hoá đơn</th><th scope="col" class="num">Số tiền phân bổ</th></tr></thead>
        <tbody>
          <tr v-for="a in result.allocations" :key="a.invoice" data-testid="alloc-row"><td data-label="Hoá đơn">{{ a.invoice }}</td><td class="num" data-label="Số tiền phân bổ">{{ formatVnd(a.amount) }}</td></tr>
        </tbody>
      </table>
      <p class="progress" data-testid="alloc-unapplied">Tiền thừa chưa phân bổ: {{ formatVnd(result.unapplied) }}</p>
    </section>
  </section>
</template>
