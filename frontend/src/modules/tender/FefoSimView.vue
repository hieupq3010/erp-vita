<script setup lang="ts">
import { computed, nextTick, reactive, ref, useId } from 'vue'
import { can } from '../../core/access'
import { callMethod, listDocs } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { methodPath } from '../../core/docConfig'
import { session } from '../../core/session'
import { mapRejected, monthsFromText, ratioFromPercent } from './fefo'

interface Result {
  simulated: boolean
  reserved_qty: string
  shortage: string
  material_request_qty: string
  allocations: { batch: string; warehouse: string; qty: string }[]
  rejected: Record<string, string[]>
}

const uid = useId()
const form = reactive({ item: '', qty: '', delivery_date: '', min_months: '', min_ratio: '', full: true })
const errors = ref<Record<string, string>>({})
const items = ref<string[]>([])
const result = ref<Result | null>(null)
const serverError = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const reserved = ref(false)

const canReserve = computed(() => session.data !== null && can(session.data, 'mod_tender_moq', 'create'))
const rejected = computed(() => (result.value ? mapRejected(result.value.rejected) : []))

void listDocs<{ name: string }>('Item')
  .then((r) => (items.value = r.map((i) => i.name)))
  .catch(() => (items.value = []))

function validate(): boolean {
  const e: Record<string, string> = {}
  if (form.item.trim() === '') e['item'] = 'Chọn mặt hàng'
  const q = Number(form.qty)
  if (form.qty.trim() === '' || !Number.isFinite(q) || q <= 0) e['qty'] = 'Số lượng phải lớn hơn 0'
  if (form.delivery_date === '') e['delivery_date'] = 'Chọn ngày giao'
  if (monthsFromText(form.min_months) === null) e['min_months'] = 'Số tháng phải là số không âm'
  if (ratioFromPercent(form.min_ratio) === null) e['min_ratio'] = 'Tỷ lệ phải trong khoảng 0 đến 100'
  errors.value = e
  return Object.keys(e).length === 0
}

function args(): Record<string, unknown> {
  return {
    item: form.item.trim(),
    qty: form.qty.trim(),
    delivery_date: form.delivery_date,
    requirement: { min_months: monthsFromText(form.min_months), min_ratio: ratioFromPercent(form.min_ratio), require_full_compliance: form.full },
  }
}

async function run(write: boolean): Promise<void> {
  serverError.value = null
  reserved.value = false
  if (!validate()) {
    await nextTick()
    document.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    return
  }
  busy.value = true
  try {
    result.value = await callMethod<Result>(methodPath('mod_tender_moq', write ? 'tender_moq.reserve_stock' : 'tender_moq.simulate_reserve_stock'), args())
    reserved.value = write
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
  <section v-else aria-labelledby="fefo-title" data-testid="fefo-sim">
    <router-link to="/vita/tender" class="crumb">&larr; Gói thầu</router-link>
    <div class="page-head"><h1 id="fefo-title">Giữ hàng theo FEFO và CO/CQ</h1></div>
    <p class="notice" role="note">Lô hết hạn sớm nhất được lấy trước. Lô thiếu CO, CQ đã xác minh hoặc số đăng ký, hoặc hạn dùng không đạt yêu cầu bị loại. Phần thiếu hiện thành đề nghị mua thêm.</p>

    <form class="panel" novalidate @submit.prevent="run(false)">
      <p v-if="serverError" class="state error" role="alert" data-testid="server-error">{{ serverError }}</p>
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-i`">Mặt hàng *</label>
          <input :id="`${uid}-i`" v-model="form.item" list="fefo-items" name="item" autocomplete="off" spellcheck="false" :aria-invalid="errors['item'] !== undefined" data-field="item" />
          <datalist id="fefo-items"><option v-for="i in items" :key="i" :value="i" /></datalist>
          <p v-if="errors['item']" class="field-error" role="alert">{{ errors['item'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-q`">Số lượng *</label>
          <input :id="`${uid}-q`" v-model="form.qty" inputmode="decimal" name="qty" autocomplete="off" :aria-invalid="errors['qty'] !== undefined" data-field="qty" />
          <p v-if="errors['qty']" class="field-error" role="alert">{{ errors['qty'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-d`">Ngày giao *</label>
          <input :id="`${uid}-d`" v-model="form.delivery_date" type="date" name="delivery_date" :aria-invalid="errors['delivery_date'] !== undefined" data-field="delivery_date" />
          <p v-if="errors['delivery_date']" class="field-error" role="alert">{{ errors['delivery_date'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-m`">Hạn dùng còn tối thiểu (tháng)</label>
          <input :id="`${uid}-m`" v-model="form.min_months" inputmode="decimal" name="min_months" autocomplete="off" :aria-invalid="errors['min_months'] !== undefined" data-field="min_months" />
          <p v-if="errors['min_months']" class="field-error" role="alert">{{ errors['min_months'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-r`">Hạn dùng còn tối thiểu (% vòng đời)</label>
          <input :id="`${uid}-r`" v-model="form.min_ratio" inputmode="decimal" name="min_ratio" autocomplete="off" :aria-invalid="errors['min_ratio'] !== undefined" data-field="min_ratio" />
          <p v-if="errors['min_ratio']" class="field-error" role="alert">{{ errors['min_ratio'] }}</p>
        </div>
        <div class="field">
          <label :for="`${uid}-c`"><input :id="`${uid}-c`" v-model="form.full" type="checkbox" class="check-box" name="full" data-field="full" /> Bắt buộc đủ CO, CQ và số đăng ký</label>
        </div>
      </div>
      <div class="form-actions">
        <button type="submit" class="btn" :disabled="busy" data-testid="fefo-simulate">Mô phỏng (không ghi dữ liệu)</button>
        <button v-if="canReserve" type="button" class="btn primary" :disabled="busy" data-testid="fefo-reserve" @click="run(true)">Giữ chỗ thật</button>
      </div>
    </form>

    <section v-if="result" class="panel" aria-live="polite" aria-labelledby="fefo-res" data-testid="fefo-result">
      <h2 id="fefo-res">{{ reserved ? 'Đã giữ chỗ' : 'Kết quả mô phỏng' }}</h2>
      <dl class="fields">
        <div><dt>Giữ được</dt><dd data-testid="fefo-reserved">{{ result.reserved_qty }}</dd></div>
        <div><dt>Thiếu</dt><dd data-testid="fefo-shortage">{{ result.shortage }}</dd></div>
        <div><dt>Đề nghị mua thêm</dt><dd data-testid="fefo-mr">{{ result.material_request_qty }}</dd></div>
      </dl>
      <p v-if="result.allocations.length === 0" class="hint" data-testid="fefo-no-alloc">Không có lô nào đủ điều kiện.</p>
      <table v-else class="stack-table" data-testid="fefo-alloc">
        <caption class="visually-hidden">Lô được chọn theo FEFO</caption>
        <thead><tr><th scope="col">Lô</th><th scope="col">Kho</th><th scope="col" class="num">Số lượng</th></tr></thead>
        <tbody>
          <tr v-for="a in result.allocations" :key="`${a.batch}|${a.warehouse}`" data-testid="fefo-alloc-row">
            <td data-label="Lô">{{ a.batch }}</td><td data-label="Kho">{{ a.warehouse }}</td><td class="num" data-label="Số lượng">{{ a.qty }}</td>
          </tr>
        </tbody>
      </table>

      <h3 v-if="rejected.length > 0">Lô bị loại</h3>
      <table v-if="rejected.length > 0" class="stack-table" data-testid="fefo-rejected">
        <caption class="visually-hidden">Lô bị loại và lý do</caption>
        <thead><tr><th scope="col">Lô</th><th scope="col">Kho</th><th scope="col">Lý do</th></tr></thead>
        <tbody>
          <tr v-for="r in rejected" :key="`${r.batch}|${r.warehouse}`" data-testid="fefo-rejected-row">
            <td data-label="Lô">{{ r.batch }}</td><td data-label="Kho">{{ r.warehouse }}</td><td data-label="Lý do">{{ r.reasons.join('; ') }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </section>
</template>
