<script setup lang="ts">
import { computed, reactive, ref, useId } from 'vue'
import { callMethod, listDocs } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { methodPath } from '../../core/docConfig'
import { formatVnd } from '../../core/money'
import { orderLines, priceFlags } from './pricing'

interface PricedLine {
  item: string
  qty_tui: string
  unit_price: string
  amount: string
  rule: string | null
  promotions: string[]
  capped?: boolean
  floored?: boolean
  cost?: string
}
interface Priced {
  lines: PricedLine[]
  total: string
}
interface Accumulation {
  customer: string
  program: string
  bags: string
  tier: string | null
  skipped_skus: string[]
}

const uid = useId()
const customer = ref('')
const rows = reactive([{ item: '', qty_tui: '' }])
const customers = ref<string[]>([])
const items = ref<string[]>([])
const programs = ref<{ name: string; title: string }[]>([])
const priced = ref<Priced | null>(null)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const program = ref('')
const dateFrom = ref('')
const dateTo = ref('')
const acc = ref<Accumulation | null>(null)
const accError = ref<string | null>(null)

const hasCost = computed(() => priced.value?.lines.some((l) => l.cost !== undefined) === true)

void listDocs<{ name: string }>('Customer').then((r) => (customers.value = r.map((c) => c.name))).catch(() => (customers.value = []))
void listDocs<{ name: string }>('Item').then((r) => (items.value = r.map((c) => c.name))).catch(() => (items.value = []))
void listDocs<{ name: string; title: string }>('Vita Promotion').then((r) => (programs.value = r)).catch(() => (programs.value = []))

async function price(): Promise<void> {
  error.value = null
  priced.value = null
  if (customer.value.trim() === '') {
    error.value = 'Chọn khách hàng'
    return
  }
  const o = orderLines(rows)
  if (o.error !== null) {
    error.value = o.error
    return
  }
  busy.value = true
  try {
    priced.value = await callMethod<Priced>(methodPath('mod_retail', 'retail_api.simulate_order'), { customer: customer.value.trim(), lines: JSON.stringify(o.lines) })
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tính được giá.')
  } finally {
    busy.value = false
  }
}

async function accumulate(): Promise<void> {
  accError.value = null
  acc.value = null
  if (customer.value.trim() === '' || program.value === '' || dateFrom.value === '' || dateTo.value === '') {
    accError.value = 'Chọn khách hàng, chương trình và khoảng ngày'
    return
  }
  if (dateTo.value < dateFrom.value) {
    accError.value = 'Ngày kết thúc không được trước ngày bắt đầu'
    return
  }
  try {
    acc.value = await callMethod<Accumulation>(methodPath('mod_retail', 'retail_api.my_accumulation'), { customer: customer.value.trim(), program: program.value, date_from: dateFrom.value, date_to: dateTo.value })
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else accError.value = describeError(e, 'Không tính được tích luỹ.')
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="pricing-title" data-testid="pricing">
    <router-link to="/vita/retail" class="crumb">&larr; Bảng giá bán lẻ</router-link>
    <div class="page-head"><h1 id="pricing-title">Tính giá đơn hàng</h1></div>
    <p class="notice" role="note">Giá theo luật giá, sau đó chồng khuyến mại phần trăm. Số lượng tính theo "Túi". Màn này chỉ mô phỏng, không tạo đơn.</p>

    <form class="panel" novalidate @submit.prevent="price">
      <div class="field">
        <label :for="`${uid}-c`">Khách hàng *</label>
        <input :id="`${uid}-c`" v-model="customer" list="pricing-customers" name="customer" autocomplete="off" spellcheck="false" data-field="customer" />
        <datalist id="pricing-customers"><option v-for="c in customers" :key="c" :value="c" /></datalist>
      </div>
      <table class="stack-table" data-testid="order-lines">
        <caption class="visually-hidden">Dòng hàng</caption>
        <thead><tr><th scope="col">Mặt hàng</th><th scope="col" class="num">Số Túi</th><th scope="col"><span class="visually-hidden">Xoá</span></th></tr></thead>
        <tbody>
          <tr v-for="(r, i) in rows" :key="i" data-testid="order-line">
            <td data-label="Mặt hàng"><input v-model="r.item" class="cell-input" list="pricing-items" autocomplete="off" spellcheck="false" :name="`item-${i}`" :aria-label="`Mặt hàng dòng ${i + 1}`" data-line-item /></td>
            <td class="num" data-label="Số Túi"><input v-model="r.qty_tui" class="cell-input" inputmode="decimal" autocomplete="off" :name="`qty-${i}`" :aria-label="`Số Túi dòng ${i + 1}`" data-line-qty /></td>
            <td><button type="button" class="btn" :disabled="rows.length === 1" :aria-label="`Xoá dòng ${i + 1}`" @click="rows.splice(i, 1)">Xoá</button></td>
          </tr>
        </tbody>
      </table>
      <datalist id="pricing-items"><option v-for="i in items" :key="i" :value="i" /></datalist>
      <p v-if="error" class="field-error" role="alert" data-testid="pricing-error">{{ error }}</p>
      <div class="form-actions">
        <button type="button" class="btn" data-testid="pricing-add" @click="rows.push({ item: '', qty_tui: '' })">Thêm dòng</button>
        <button type="submit" class="btn primary" :disabled="busy" data-testid="pricing-run">Tính giá</button>
      </div>
    </form>

    <section v-if="priced" class="panel" aria-live="polite" aria-labelledby="priced-h" data-testid="pricing-result">
      <h2 id="priced-h">Kết quả</h2>
      <table class="stack-table">
        <caption class="visually-hidden">Giá từng dòng</caption>
        <thead>
          <tr><th scope="col">Mặt hàng</th><th scope="col" class="num">Số Túi</th><th scope="col" class="num">Đơn giá</th><th scope="col" class="num">Thành tiền</th><th scope="col">Luật giá</th><th scope="col">Khuyến mại</th><th v-if="hasCost" scope="col" class="num">Giá vốn</th></tr>
        </thead>
        <tbody>
          <tr v-for="(l, i) in priced.lines" :key="i" data-testid="priced-line">
            <td data-label="Mặt hàng">{{ l.item }}</td>
            <td class="num" data-label="Số Túi">{{ l.qty_tui }}</td>
            <td class="num" data-label="Đơn giá" data-testid="priced-unit">{{ formatVnd(l.unit_price) }}</td>
            <td class="num" data-label="Thành tiền">{{ formatVnd(l.amount) }}</td>
            <td data-label="Luật giá">{{ l.rule ?? '—' }}</td>
            <td data-label="Khuyến mại">
              {{ l.promotions.length > 0 ? l.promotions.join(', ') : '—' }}
              <span v-for="f in priceFlags(l)" :key="f" class="hint" data-testid="price-flag"> {{ f }}.</span>
            </td>
            <td v-if="hasCost" class="num" data-label="Giá vốn">{{ l.cost !== undefined ? formatVnd(l.cost) : '—' }}</td>
          </tr>
        </tbody>
      </table>
      <p class="progress" data-testid="pricing-total">Tổng đơn: {{ formatVnd(priced.total) }}</p>
    </section>

    <section class="panel" aria-labelledby="acc-h" data-testid="accumulation">
      <h2 id="acc-h">Tích luỹ theo Túi</h2>
      <form class="form-grid" novalidate @submit.prevent="accumulate">
        <div class="field">
          <label :for="`${uid}-p`">Chương trình</label>
          <select :id="`${uid}-p`" v-model="program" name="program" data-field="program">
            <option value="">Chọn…</option>
            <option v-for="p in programs" :key="p.name" :value="p.name">{{ p.title }}</option>
          </select>
        </div>
        <div class="field"><label :for="`${uid}-f`">Từ ngày</label><input :id="`${uid}-f`" v-model="dateFrom" type="date" name="date_from" data-field="date_from" /></div>
        <div class="field"><label :for="`${uid}-t`">Đến ngày</label><input :id="`${uid}-t`" v-model="dateTo" type="date" name="date_to" data-field="date_to" /></div>
        <div class="form-actions"><button type="submit" class="btn" data-testid="acc-run">Tính tích luỹ</button></div>
      </form>
      <p v-if="accError" class="field-error" role="alert" data-testid="acc-error">{{ accError }}</p>
      <div v-if="acc" class="notice" role="status" data-testid="acc-result">
        <p>Tích luỹ: <strong data-testid="acc-bags">{{ acc.bags }}</strong> Túi. Bậc hiện tại: <strong data-testid="acc-tier">{{ acc.tier ?? 'Chưa đạt bậc nào' }}</strong>.</p>
        <p v-if="acc.skipped_skus.length > 0" class="hint" data-testid="acc-skipped">Bỏ qua SKU chưa có quy đổi Túi: {{ acc.skipped_skus.join(', ') }}.</p>
      </div>
    </section>
  </section>
</template>
