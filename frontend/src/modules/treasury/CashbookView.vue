<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { fetchBook, recordEntry } from './api'
import { balanceHolds, validateEntry } from './logic'
import type { BookSummary, Direction } from './types'

const uid = useId()
const code = ref('')
const book = ref<BookSummary | null>(null)
const direction = ref<Direction>('IN')
const amount = ref('')
const note = ref('')
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const canCreate = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'create'))
const consistent = computed(
  () => book.value === null || balanceHolds(book.value.opening_balance, book.value.total_in, book.value.total_out, book.value.ending_balance),
)

async function load(): Promise<void> {
  error.value = null
  busy.value = true
  try {
    book.value = await fetchBook(code.value.trim())
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được sổ quỹ.')
  } finally {
    busy.value = false
  }
}

async function submit(): Promise<void> {
  const problem = validateEntry(direction.value, amount.value, book.value?.ending_balance ?? null)
  if (problem !== null) {
    error.value = problem
    return
  }
  busy.value = true
  error.value = null
  try {
    // khóa idempotency: gửi lại cùng một lần bấm không ghi trùng
    await recordEntry({
      book: code.value.trim(),
      direction: direction.value,
      amount: amount.value,
      kind: direction.value === 'IN' ? 'CASH_RECEIPT' : 'PAYMENT',
      ref: note.value,
      idempotency_key: `${uid}-${Date.now()}`,
    })
    amount.value = ''
    await load()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không ghi được phiếu.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="cashbook-title" data-testid="cashbook">
    <div class="page-head"><h1 id="cashbook-title">Sổ quỹ</h1></div>
    <form class="panel" novalidate @submit.prevent="load">
      <div class="field">
        <label :for="`${uid}-code`">Mã sổ quỹ</label>
        <input :id="`${uid}-code`" v-model="code" name="book" autocomplete="off" required />
      </div>
      <div class="form-actions">
        <button type="submit" class="btn primary" :disabled="busy || code.trim() === ''">Xem sổ</button>
      </div>
    </form>
    <p v-if="error" class="state error" role="alert" data-testid="cashbook-error">{{ error }}</p>
    <template v-if="book">
      <dl class="fields panel" data-testid="cashbook-summary">
        <div><dt>Tồn đầu</dt><dd>{{ formatVnd(book.opening_balance) }}</dd></div>
        <div><dt>Tổng thu</dt><dd>{{ formatVnd(book.total_in) }}</dd></div>
        <div><dt>Tổng chi</dt><dd>{{ formatVnd(book.total_out) }}</dd></div>
        <div><dt>Tồn cuối</dt><dd>{{ formatVnd(book.ending_balance) }}</dd></div>
      </dl>
      <p v-if="!consistent" class="state error" role="alert">Số dư không khớp công thức tồn đầu + thu - chi: báo kế toán trưởng.</p>
      <form v-if="canCreate" class="panel" novalidate @submit.prevent="submit">
        <h2>Lập phiếu</h2>
        <div class="form-grid">
          <div class="field">
            <label :for="`${uid}-dir`">Loại</label>
            <select :id="`${uid}-dir`" v-model="direction" name="direction">
              <option value="IN">Phiếu thu</option>
              <option value="OUT">Phiếu chi</option>
            </select>
          </div>
          <div class="field">
            <label :for="`${uid}-amt`">Số tiền (VND)</label>
            <input :id="`${uid}-amt`" v-model="amount" name="amount" inputmode="decimal" autocomplete="off" />
          </div>
          <div class="field">
            <label :for="`${uid}-ref`">Diễn giải</label>
            <input :id="`${uid}-ref`" v-model="note" name="note" autocomplete="off" />
          </div>
        </div>
        <div class="form-actions"><button type="submit" class="btn primary" :disabled="busy">Ghi sổ</button></div>
      </form>
    </template>
  </section>
</template>
