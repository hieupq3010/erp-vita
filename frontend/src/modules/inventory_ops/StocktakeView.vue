<script setup lang="ts">
import { computed, ref } from 'vue'
import { can } from '../../core/access'
import { listDocs } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import { createStocktake, decideStocktake, stocktakeStep, submitCount } from './api'
import { stocktakeDiffs, toScaled } from './logic'
import type { StocktakeState, StocktakeVarianceRow } from './types'

interface Row {
  readonly name: string
  readonly status: StocktakeState
  readonly payload?: string
  readonly owner?: string
}

const rows = ref<Row[]>([])
const warehouse = ref('')
const countText = ref('')
const selected = ref<string | null>(null)
const serverError = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const canApprove = computed(() => session.data !== null && can(session.data, 'mod_inventory_ops', 'approve'))

async function load(): Promise<void> {
  try {
    rows.value = await listDocs<Row>('Vita Inventory Op', { op_type: 'STOCKTAKE' })
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Không tải được danh sách kiểm kê.')
  }
}
void load()

function variances(r: Row): { row: StocktakeVarianceRow; diff: string }[] {
  if (!r.payload) return []
  const p = JSON.parse(r.payload) as { variances?: StocktakeVarianceRow[] }
  return stocktakeDiffs(p.variances ?? [])
}

/** Mỗi dòng `mã_hàng|lô=số_đếm`. */
function parseCount(text: string): Record<string, string> | null {
  const out: Record<string, string> = {}
  for (const line of text.split('\n').map((l) => l.trim()).filter((l) => l !== '')) {
    const [k, v] = line.split('=')
    if (k === undefined || v === undefined || toScaled(v) === null) return null
    out[k.trim()] = v.trim()
  }
  return out
}

async function act(fn: () => Promise<unknown>): Promise<void> {
  serverError.value = null
  busy.value = true
  try {
    await fn()
    await load()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Thao tác không thành công.')
  } finally {
    busy.value = false
  }
}

function submit(name: string): Promise<void> {
  const c = parseCount(countText.value)
  if (c === null) {
    serverError.value = 'Mỗi dòng phải có dạng mã_hàng|lô=số_đếm, số đếm không âm.'
    return Promise.resolve()
  }
  return act(() => submitCount(name, c))
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="st-title" data-testid="stocktake">
    <div class="page-head"><h1 id="st-title">Kiểm kê kho</h1></div>
    <p class="notice" role="note">Quy trình: nháp, đang đếm, chờ duyệt, đã duyệt, đã điều chỉnh. Người lập phiếu không được duyệt phiếu của mình.</p>
    <p v-if="serverError" class="state error" role="alert">{{ serverError }}</p>
    <form class="panel" @submit.prevent="act(() => createStocktake(warehouse.trim()))">
      <div class="field">
        <label for="st-wh">Kho cần kiểm kê *</label>
        <input id="st-wh" v-model="warehouse" autocomplete="off" required />
      </div>
      <div class="form-actions"><button type="submit" class="btn primary" :disabled="busy || warehouse.trim() === ''">Tạo phiếu kiểm kê</button></div>
    </form>
    <table class="stack-table">
      <caption class="visually-hidden">Phiếu kiểm kê</caption>
      <thead><tr><th scope="col">Phiếu</th><th scope="col">Trạng thái</th><th scope="col">Chênh lệch</th><th scope="col">Thao tác</th></tr></thead>
      <tbody>
        <tr v-for="r in rows" :key="r.name" data-testid="st-row">
          <td data-label="Phiếu">{{ r.name }}</td>
          <td data-label="Trạng thái">{{ r.status }}</td>
          <td data-label="Chênh lệch"><span v-for="v in variances(r)" :key="`${v.row.item}|${v.row.lot}`" class="chip">{{ v.row.item }} {{ v.row.lot }}: {{ v.diff }}</span></td>
          <td data-label="Thao tác">
            <button v-if="r.status === 'DRAFT'" class="btn" :disabled="busy" @click="act(() => stocktakeStep(r.name, 'start_count'))">Bắt đầu đếm</button>
            <button v-if="r.status === 'COUNTING'" class="btn" @click="selected = r.name">Nhập số đếm</button>
            <template v-if="r.status === 'PENDING_APPROVAL' && canApprove">
              <button class="btn primary" :disabled="busy" @click="act(() => decideStocktake(r.name, true))">Duyệt</button>
              <button class="btn" :disabled="busy" @click="act(() => decideStocktake(r.name, false))">Từ chối, đếm lại</button>
            </template>
            <button v-if="r.status === 'APPROVED'" class="btn primary" :disabled="busy" @click="act(() => stocktakeStep(r.name, 'post_stocktake_adjustment'))">Điều chỉnh tồn</button>
          </td>
        </tr>
      </tbody>
    </table>
    <section v-if="selected" class="panel" aria-labelledby="st-count">
      <h2 id="st-count">Số đếm của {{ selected }}</h2>
      <div class="field">
        <label for="st-text">Mỗi dòng: mã_hàng|lô=số_đếm</label>
        <textarea id="st-text" v-model="countText" rows="6" spellcheck="false"></textarea>
      </div>
      <div class="form-actions"><button class="btn primary" :disabled="busy" @click="submit(selected)">Nộp chờ duyệt</button></div>
    </section>
  </section>
</template>
