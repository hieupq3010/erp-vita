<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { toastError, toastOk } from '../../design-system/toast'
import * as api from './ops'
import type { Row } from './ops'

const COLS = [
  { key: 'item', label: 'Mã hàng' },
  { key: 'item_name', label: 'Tên sản phẩm' },
  { key: 'uom', label: 'ĐVT' },
  { key: 'price', label: 'Giá niêm yết', align: 'right' as const },
  { key: 'rules', label: 'Luật giá', align: 'right' as const },
]
const rows = ref<Row[]>([])
const search = ref('')
const loading = ref(false)
const busy = ref(false)
const canEdit = computed(() => session.data !== null && can(session.data, 'mod_retail', 'override_price'))

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await api.listProducts(search.value.trim())
  } catch (e) {
    toastError(describeError(e, 'Không tải được sản phẩm.'))
  } finally {
    loading.value = false
  }
}
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load(), 250)
})

const sel = ref<Row | null>(null)
const history = ref<Row[]>([])
const price = ref('')
const reason = ref('')
const err = ref('')
async function open(r: Row): Promise<void> {
  sel.value = r
  price.value = r['price'] ? String(Math.round(Number(r['price']))) : ''
  reason.value = ''
  err.value = ''
  try {
    history.value = await api.priceHistory(String(r['item']))
  } catch (e) {
    history.value = []
    toastError(describeError(e, 'Không tải được lịch sử giá.'))
  }
}
async function save(): Promise<void> {
  err.value = ''
  if (!/^\d+$/.test(price.value) || /^0+$/.test(price.value)) {
    err.value = 'Giá phải là số nguyên VND lớn hơn 0'
    return
  }
  busy.value = true
  try {
    const item = String(sel.value?.['item'])
    const r = await api.savePrice(item, price.value, reason.value)
    toastOk(r['changed'] ? 'Đã cập nhật giá niêm yết' : 'Giá không đổi')
    await load()
    const row = rows.value.find((x) => x['item'] === item)
    if (row) await open(row)
  } catch (e) {
    err.value = describeError(e, 'Không lưu được giá.')
  } finally {
    busy.value = false
  }
}
onMounted(() => void load())
</script>

<template>
  <div class="bpage" data-testid="product-prices">
    <BasePageHeader title="Sản phẩm và giá niêm yết" subtitle="Giá niêm yết (bảng Standard Selling) và lịch sử đổi giá. Luật giá theo khách/số thùng ở màn Bảng giá bán lẻ." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm mã hoặc tên sản phẩm…">
      <template #end><router-link class="bbtn" to="/vita/retail">Luật giá</router-link></template>
    </BaseFilterBar>
    <BaseDataTable :columns="COLS" :rows="rows" :row-key="(r: Row) => String(r['item'])" :loading="loading" clickable empty-title="Chưa có sản phẩm" @row-click="open">
      <template #cell-price="{ row }">{{ row['price'] === null ? 'Chưa có giá' : formatVnd(String(row['price'])) }}</template>
    </BaseDataTable>
    <BaseSlideOverDrawer :open="sel !== null" :title="String(sel?.['item_name'] ?? 'Sản phẩm')" @close="sel = null">
      <div v-if="sel" data-testid="price-detail">
        <form class="bform" novalidate @submit.prevent="save">
          <div class="bfield full"><label for="pp-p">Giá niêm yết mới (VND)</label><input id="pp-p" v-model="price" inputmode="numeric" :disabled="!canEdit" data-field="price" /></div>
          <div class="bfield full"><label for="pp-r">Lý do đổi giá</label><input id="pp-r" v-model="reason" :disabled="!canEdit" data-field="price-reason" /></div>
          <p v-if="!canEdit" class="hint full">Cần quyền đổi giá để chỉnh giá niêm yết.</p>
          <p v-if="err" class="notice" role="alert" data-testid="price-error">{{ err }}</p>
          <button v-if="canEdit" type="submit" class="bbtn primary" :disabled="busy" data-testid="price-save">Lưu giá</button>
        </form>
        <h3>Lịch sử giá</h3>
        <table class="stack-table">
          <thead><tr><th>Lúc</th><th class="num">Giá cũ</th><th class="num">Giá mới</th><th>Lý do</th></tr></thead>
          <tbody>
            <tr v-for="h in history" :key="String(h['name'])"><td>{{ String(h['at']).slice(0, 16) }}</td><td class="num">{{ formatVnd(String(h['old_price'])) }}</td><td class="num">{{ formatVnd(String(h['new_price'])) }}</td><td>{{ h['reason'] || '—' }}</td></tr>
            <tr v-if="history.length === 0"><td colspan="4" class="hint">Chưa có lần đổi giá nào.</td></tr>
          </tbody>
        </table>
      </div>
    </BaseSlideOverDrawer>
  </div>
</template>
