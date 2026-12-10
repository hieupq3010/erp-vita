<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { listDocs } from '../../core/api'
import { session } from '../../core/session'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { PAY_LABEL, SUB_FREQ, SUB_STATUS, cleanLines } from './logic'
import * as api from './ops'
import type { Row } from './ops'

const COLS = [
  { key: 'title', label: 'Gói' },
  { key: 'customer', label: 'Khách hàng' },
  { key: 'frequency', label: 'Chu kỳ' },
  { key: 'next_run', label: 'Kỳ giao kế tiếp' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'act', label: '' },
]
const perm = (a: string): boolean => session.data !== null && can(session.data, 'mod_retail', a)
const status = ref('')
const rows = ref<Row[]>([])
const loading = ref(false)
const busy = ref(false)
const customers = ref<string[]>([])
const info = ref('')

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await api.listSubscriptions(status.value)
  } catch (e) {
    toastError(describeError(e, 'Không tải được gói định kỳ.'))
  } finally {
    loading.value = false
  }
}
watch(status, () => void load())

const open = ref(false)
const form = reactive({ customer: '', title: '', frequency: 'MONTHLY', every_n_days: '7', start_date: '', end_date: '', payment_mode: 'COD' })
const lines = reactive([{ item: '', qty_tui: '' }])
const err = ref('')
async function create(): Promise<void> {
  err.value = ''
  const c = cleanLines(lines)
  if (form.customer.trim() === '' || form.title.trim() === '' || form.start_date === '' || c.error !== null) {
    err.value = c.error ?? 'Nhập khách hàng, tên gói và ngày bắt đầu'
    return
  }
  busy.value = true
  try {
    await api.createSubscription({ ...form, customer: form.customer.trim(), every_n_days: Number(form.every_n_days), items: c.lines })
    toastOk('Đã tạo gói định kỳ')
    open.value = false
    await load()
  } catch (e) {
    err.value = describeError(e, 'Không tạo được gói.')
  } finally {
    busy.value = false
  }
}
async function act(name: string, action: string): Promise<void> {
  try {
    await api.subscriptionAction(name, action)
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không thực hiện được.'))
  }
}
async function runNow(): Promise<void> {
  busy.value = true
  try {
    const r = await api.runSubscriptions()
    info.value = `Đã tạo ${String(r['created'])} đơn nháp, bỏ qua ${String(r['skipped'])} kỳ.`
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không chạy được.'))
  } finally {
    busy.value = false
  }
}
if (perm('create')) usePageAction({ label: 'Tạo gói', run: () => (open.value = true) })
onMounted(() => {
  void load()
  void listDocs<{ name: string }>('Customer').then((r) => (customers.value = r.map((c) => c.name))).catch(() => (customers.value = []))
})
</script>

<template>
  <div class="bpage" data-testid="subscriptions">
    <BasePageHeader title="Gói định kỳ" subtitle="Kế hoạch giao hàng theo kỳ. Mỗi ngày hệ thống tạo đơn nháp cho kỳ đến hạn; có thể bỏ qua một kỳ." />
    <BaseFilterBar>
      <div class="bchips" role="group" aria-label="Trạng thái gói">
        <button type="button" class="bchip" :aria-pressed="status === ''" @click="status = ''">Tất cả</button>
        <button v-for="(v, k) in SUB_STATUS" :key="k" type="button" class="bchip" :aria-pressed="status === k" @click="status = String(k)">{{ v }}</button>
      </div>
      <template #end><button v-if="perm('approve')" type="button" class="bbtn" :disabled="busy" data-testid="run-subs" @click="runNow">Tạo đơn đến hạn ngay</button></template>
    </BaseFilterBar>
    <p v-if="info" class="notice" data-testid="subs-info">{{ info }}</p>
    <BaseDataTable :columns="COLS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="loading" empty-title="Chưa có gói định kỳ">
      <template #cell-frequency="{ row }">{{ SUB_FREQ[String(row['frequency'])] }}{{ row['frequency'] === 'EVERY_N_DAYS' ? ` (${String(row['every_n_days'])} ngày)` : '' }}</template>
      <template #cell-next_run="{ row }">{{ row['next_run'] }}{{ row['skip_next'] ? ' (sẽ bỏ qua)' : '' }}</template>
      <template #cell-status="{ row }"><BaseStatusPill :label="SUB_STATUS[String(row['status'])] ?? ''" :tone="row['status'] === 'ACTIVE' ? 'success' : row['status'] === 'PAUSED' ? 'warning' : 'neutral'" /></template>
      <template #cell-act="{ row }">
        <span v-if="perm('write') && row['status'] !== 'ENDED'" style="display: inline-flex; gap: 6px">
          <button type="button" class="bbtn" :aria-label="`Bỏ qua kỳ ${String(row['title'])}`" @click="act(String(row['name']), row['skip_next'] ? 'unskip' : 'skip')">{{ row['skip_next'] ? 'Giữ kỳ' : 'Bỏ qua kỳ' }}</button>
          <button type="button" class="bbtn" :aria-label="`${row['status'] === 'ACTIVE' ? 'Tạm dừng' : 'Tiếp tục'} ${String(row['title'])}`" @click="act(String(row['name']), row['status'] === 'ACTIVE' ? 'pause' : 'resume')">{{ row['status'] === 'ACTIVE' ? 'Tạm dừng' : 'Tiếp tục' }}</button>
          <button type="button" class="bbtn danger" :aria-label="`Kết thúc ${String(row['title'])}`" @click="act(String(row['name']), 'end')">Kết thúc</button>
        </span>
      </template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="open" title="Tạo gói định kỳ" @close="open = false">
      <form id="sub-form" class="bform" novalidate @submit.prevent="create">
        <div class="bfield full"><label for="s-t">Tên gói *</label><input id="s-t" v-model="form.title" data-field="title" /></div>
        <div class="bfield full"><label for="s-c">Khách hàng *</label><input id="s-c" v-model="form.customer" list="s-custs" data-field="customer" /><datalist id="s-custs"><option v-for="c in customers" :key="c" :value="c" /></datalist></div>
        <div class="bfield"><label for="s-f">Chu kỳ</label><select id="s-f" v-model="form.frequency"><option v-for="(v, k) in SUB_FREQ" :key="k" :value="k">{{ v }}</option></select></div>
        <div v-if="form.frequency === 'EVERY_N_DAYS'" class="bfield"><label for="s-n">Số ngày</label><input id="s-n" v-model="form.every_n_days" inputmode="numeric" /></div>
        <div class="bfield"><label for="s-s">Bắt đầu *</label><input id="s-s" v-model="form.start_date" type="date" data-field="start" /></div>
        <div class="bfield"><label for="s-e">Kết thúc</label><input id="s-e" v-model="form.end_date" type="date" /></div>
        <div class="bfield"><label for="s-p">Thanh toán</label><select id="s-p" v-model="form.payment_mode"><option v-for="(v, k) in PAY_LABEL" :key="k" :value="k">{{ v }}</option></select></div>
        <div class="bfield full">
          <span class="hint">Mặt hàng mỗi kỳ (số Túi) *</span>
          <div v-for="(l, i) in lines" :key="i" style="display: grid; grid-template-columns: 2fr 1fr auto; gap: 8px; margin-top: 6px">
            <input v-model="l.item" :aria-label="`Mã hàng dòng ${i + 1}`" placeholder="Mã hàng" data-line-item />
            <input v-model="l.qty_tui" inputmode="decimal" :aria-label="`Số Túi dòng ${i + 1}`" placeholder="Số Túi" data-line-qty />
            <button type="button" class="bbtn" :disabled="lines.length === 1" :aria-label="`Xoá dòng ${i + 1}`" @click="lines.splice(i, 1)">Xoá</button>
          </div>
          <button type="button" class="bbtn" style="margin-top: 6px" @click="lines.push({ item: '', qty_tui: '' })">Thêm dòng</button>
        </div>
        <p v-if="err" class="notice" role="alert" data-testid="sub-error">{{ err }}</p>
      </form>
      <template #footer><button type="submit" form="sub-form" class="bbtn primary" :disabled="busy" data-testid="sub-save">Tạo gói</button></template>
    </BaseSlideOverDrawer>
  </div>
</template>
