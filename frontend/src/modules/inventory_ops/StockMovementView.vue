<script setup lang="ts">
import { reactive, ref } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { simulateIssue, simulateTransfer } from './api'
import { parsePositiveQty } from './logic'
import type { IssueSimResult } from './types'

const form = reactive({ warehouse: '', item: '', qty: '', lot: '', dest: '' })
const errors = ref<Record<string, string>>({})
const issue = ref<IssueSimResult | null>(null)
const transferState = ref<string | null>(null)
const serverError = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

function validate(needDest: boolean): string | null {
  const e: Record<string, string> = {}
  if (form.warehouse.trim() === '') e['warehouse'] = 'Nhập kho'
  if (form.item.trim() === '') e['item'] = 'Nhập mặt hàng'
  const q = parsePositiveQty(form.qty)
  if (q === null) e['qty'] = 'Số lượng phải là số lớn hơn 0'
  if (needDest && form.dest.trim() === '') e['dest'] = 'Nhập kho đến'
  if (needDest && form.dest.trim() === form.warehouse.trim()) e['dest'] = 'Kho đến phải khác kho đi'
  errors.value = e
  return Object.keys(e).length === 0 ? q : null
}

async function run(kind: 'issue' | 'transfer'): Promise<void> {
  serverError.value = null
  const qty = validate(kind === 'transfer')
  if (qty === null) return
  busy.value = true
  try {
    if (kind === 'issue') {
      issue.value = await simulateIssue(form.warehouse.trim(), form.item.trim(), qty, form.lot.trim() || undefined)
    } else {
      const r = await simulateTransfer(form.warehouse.trim(), form.dest.trim(), [{ item: form.item.trim(), lot: form.lot.trim(), qty }])
      transferState.value = r.state
    }
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Không chạy được mô phỏng.')
  } finally {
    busy.value = false
  }
}

</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="mv-title" data-testid="stock-movement">
    <div class="page-head"><h1 id="mv-title">Xuất kho và điều chuyển</h1></div>
    <p class="notice" role="note">Mô phỏng không ghi dữ liệu. Lô chỉ định thì chỉ xuất đúng lô đó; không chỉ định thì lấy lô hết hạn sớm nhất trước (FEFO).</p>
    <form class="panel" novalidate @submit.prevent="run('issue')">
      <p v-if="serverError" class="state error" role="alert">{{ serverError }}</p>
      <div class="form-grid">
        <div class="field">
          <label for="mv-wh">Kho *</label>
          <input id="mv-wh" v-model="form.warehouse" autocomplete="off" :aria-invalid="errors['warehouse'] !== undefined" />
          <p v-if="errors['warehouse']" class="field-error" role="alert">{{ errors['warehouse'] }}</p>
        </div>
        <div class="field">
          <label for="mv-item">Mặt hàng *</label>
          <input id="mv-item" v-model="form.item" autocomplete="off" :aria-invalid="errors['item'] !== undefined" />
          <p v-if="errors['item']" class="field-error" role="alert">{{ errors['item'] }}</p>
        </div>
        <div class="field">
          <label for="mv-qty">Số lượng *</label>
          <input id="mv-qty" v-model="form.qty" inputmode="decimal" autocomplete="off" :aria-invalid="errors['qty'] !== undefined" />
          <p v-if="errors['qty']" class="field-error" role="alert">{{ errors['qty'] }}</p>
        </div>
        <div class="field">
          <label for="mv-lot">Lô chỉ định</label>
          <input id="mv-lot" v-model="form.lot" autocomplete="off" />
        </div>
        <div class="field">
          <label for="mv-dest">Kho đến (điều chuyển)</label>
          <input id="mv-dest" v-model="form.dest" autocomplete="off" :aria-invalid="errors['dest'] !== undefined" />
          <p v-if="errors['dest']" class="field-error" role="alert">{{ errors['dest'] }}</p>
        </div>
      </div>
      <div class="form-actions">
        <button type="submit" class="btn" :disabled="busy" data-testid="mv-sim-issue">Mô phỏng xuất kho</button>
        <button type="button" class="btn" :disabled="busy" data-testid="mv-sim-transfer" @click="run('transfer')">Mô phỏng điều chuyển</button>
      </div>
    </form>
    <section v-if="issue" class="panel" aria-live="polite" data-testid="mv-issue-result">
      <h2>Kết quả xuất kho</h2>
      <p>Thiếu: <strong data-testid="mv-shortage">{{ issue.shortage }}</strong></p>
      <table class="stack-table">
        <caption class="visually-hidden">Lô được chọn</caption>
        <thead><tr><th scope="col">Lô</th><th scope="col" class="num">Số lượng</th></tr></thead>
        <tbody>
          <tr v-for="p in issue.picks" :key="p.lot"><td data-label="Lô">{{ p.lot }}</td><td class="num" data-label="Số lượng">{{ p.qty }}</td></tr>
        </tbody>
      </table>
    </section>
    <p v-if="transferState" class="state" role="status" data-testid="mv-transfer-result">Điều chuyển hợp lệ, sau khi xuất đi sẽ ở trạng thái {{ transferState }} (hàng đang đi đường).</p>
  </section>
</template>
