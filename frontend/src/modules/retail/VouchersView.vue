<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { listDocs } from '../../core/api'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { VOUCHER_KIND, VOUCHER_STATUS, VOUCHER_TONE, toCsv } from './logic'
import * as api from './ops'
import type { Row } from './ops'

type Tab = 'VOUCHER' | 'GIFT_CARD' | 'BIRTHDAY' | 'DOB'
const TABS: readonly { id: Tab; label: string }[] = [
  { id: 'VOUCHER', label: 'Voucher' },
  { id: 'GIFT_CARD', label: 'Thẻ quà tặng' },
  { id: 'BIRTHDAY', label: 'Voucher sinh nhật' },
  { id: 'DOB', label: 'Sinh nhật khách' },
]
const COLS = [
  { key: 'code', label: 'Mã' },
  { key: 'value', label: 'Giá trị' },
  { key: 'valid_to', label: 'Hạn dùng' },
  { key: 'customer', label: 'Khách' },
  { key: 'batch_tag', label: 'Đợt' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'act', label: '' },
]
const DOB_COLS = [
  { key: 'customer', label: 'Khách hàng' },
  { key: 'birthday', label: 'Sinh nhật' },
  { key: 'last_issued_year', label: 'Năm đã phát' },
  { key: 'due', label: 'Đến hạn phát' },
]
const perm = (a: string): boolean => session.data !== null && can(session.data, 'mod_retail', a)
const tab = ref<Tab>('VOUCHER')
const search = ref('')
const rows = ref<Row[]>([])
const loading = ref(false)
const busy = ref(false)
const customers = ref<string[]>([])
const info = ref('')

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = tab.value === 'DOB' ? await api.listBirthdays() : await api.listVouchers(tab.value, '', search.value.trim())
  } catch (e) {
    toastError(describeError(e, 'Không tải được dữ liệu.'))
  } finally {
    loading.value = false
  }
}
watch(tab, () => void load())
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load(), 250)
})

const drawer = ref<'' | 'batch' | 'gift' | 'dob'>('')
const f = reactive({ prefix: 'VC', count: '10', mode: 'PERCENT', value: '10', max_discount: '', min_order: '', valid_to: '', usage_limit: '1', batch_tag: '', initial_value: '500000', customer: '', birthday: '' })
const err = ref('')
async function submit(): Promise<void> {
  err.value = ''
  busy.value = true
  try {
    if (drawer.value === 'batch') {
      const r = await api.generateVouchers({ prefix: f.prefix, count: Number(f.count), mode: f.mode, value: f.value, max_discount: f.max_discount || '0', min_order: f.min_order || '0', valid_to: f.valid_to, usage_limit: Number(f.usage_limit), batch_tag: f.batch_tag })
      toastOk(`Đã sinh ${String(r['count'])} voucher`)
    } else if (drawer.value === 'gift') {
      const r = await api.createVoucher({ kind: 'GIFT_CARD', initial_value: f.initial_value, customer: f.customer, valid_to: f.valid_to, batch_tag: f.batch_tag })
      toastOk(`Đã tạo thẻ quà tặng ${String(r['code'])}`)
    } else {
      await api.setBirthday(f.customer, f.birthday)
      toastOk('Đã lưu sinh nhật')
    }
    drawer.value = ''
    await load()
  } catch (e) {
    err.value = describeError(e, 'Không lưu được.')
  } finally {
    busy.value = false
  }
}
async function voidIt(name: string): Promise<void> {
  try {
    await api.voucherAction(name, 'void')
    toastOk('Đã hủy voucher')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không hủy được.'))
  }
}
async function issue(): Promise<void> {
  busy.value = true
  try {
    const r = await api.issueBirthdayVouchers()
    info.value = `Đã phát ${String(r['issued'])} voucher sinh nhật.`
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không phát được voucher.'))
  } finally {
    busy.value = false
  }
}
async function download(): Promise<void> {
  try {
    const data = await api.exportVouchers()
    const csv = toCsv(data, ['code', 'kind', 'mode', 'value', 'balance', 'min_order', 'max_discount', 'valid_from', 'valid_to', 'status', 'customer', 'batch_tag'])
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([`﻿${csv}`], { type: 'text/csv;charset=utf-8' }))
    a.download = 'voucher.csv'
    a.click()
    URL.revokeObjectURL(a.href)
  } catch (e) {
    toastError(describeError(e, 'Không xuất được.'))
  }
}
const valueText = (r: Row): string => (r['kind'] === 'GIFT_CARD' ? `Số dư ${formatVnd(String(r['balance']))}` : r['mode'] === 'PERCENT' ? `${String(r['value'])}%` : formatVnd(String(r['value'])))
onMounted(() => {
  void load()
  void listDocs<{ name: string }>('Customer').then((r) => (customers.value = r.map((c) => c.name))).catch(() => (customers.value = []))
})
</script>

<template>
  <div class="bpage" data-testid="vouchers">
    <BasePageHeader title="Voucher và thẻ quà tặng" subtitle="Sinh mã hàng loạt, thẻ quà tặng có số dư, voucher sinh nhật tự phát cho khách." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm mã, khách hàng…">
      <div class="bchips" role="group" aria-label="Loại">
        <button v-for="t in TABS" :key="t.id" type="button" class="bchip" :aria-pressed="tab === t.id" :data-tab="t.id" @click="tab = t.id">{{ t.label }}</button>
      </div>
      <template #end>
        <button v-if="perm('create') && tab === 'VOUCHER'" type="button" class="bbtn primary" data-testid="gen-open" @click="((drawer = 'batch'), (err = ''))">Sinh hàng loạt</button>
        <button v-if="perm('create') && tab === 'GIFT_CARD'" type="button" class="bbtn primary" data-testid="gift-open" @click="((drawer = 'gift'), (err = ''))">Tạo thẻ quà tặng</button>
        <button v-if="perm('write') && tab === 'DOB'" type="button" class="bbtn primary" data-testid="dob-open" @click="((drawer = 'dob'), (err = ''))">Ghi sinh nhật</button>
        <button v-if="perm('create') && tab === 'DOB'" type="button" class="bbtn" :disabled="busy" data-testid="issue-bd" @click="issue">Phát voucher đến hạn</button>
        <button v-if="perm('export') && tab !== 'DOB'" type="button" class="bbtn" data-testid="export" @click="download">Xuất CSV</button>
      </template>
    </BaseFilterBar>
    <p v-if="info" class="notice" data-testid="voucher-info">{{ info }}</p>
    <BaseDataTable v-if="tab !== 'DOB'" :columns="COLS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="loading" empty-title="Chưa có dữ liệu">
      <template #cell-code="{ row }"><strong>{{ row['code'] }}</strong> <span class="hint">{{ VOUCHER_KIND[String(row['kind'])] }}</span></template>
      <template #cell-value="{ row }">{{ valueText(row) }}</template>
      <template #cell-status="{ row }"><BaseStatusPill :label="VOUCHER_STATUS[String(row['status'])] ?? ''" :tone="VOUCHER_TONE[String(row['status'])] ?? 'neutral'" /></template>
      <template #cell-act="{ row }"><button v-if="perm('write') && row['status'] === 'ACTIVE'" type="button" class="bbtn" :aria-label="`Hủy ${String(row['code'])}`" @click="voidIt(String(row['name']))">Hủy</button></template>
    </BaseDataTable>
    <BaseDataTable v-else :columns="DOB_COLS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="loading" empty-title="Chưa ghi sinh nhật khách nào">
      <template #cell-due="{ row }">{{ row['due'] ? 'Đến hạn phát' : '—' }}</template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="drawer !== ''" :title="drawer === 'batch' ? 'Sinh voucher hàng loạt' : drawer === 'gift' ? 'Tạo thẻ quà tặng' : 'Ghi sinh nhật khách'" @close="drawer = ''">
      <form id="voucher-form" class="bform" novalidate @submit.prevent="submit">
        <template v-if="drawer === 'batch'">
          <div class="bfield"><label for="v-pre">Tiền tố</label><input id="v-pre" v-model="f.prefix" data-field="prefix" /></div>
          <div class="bfield"><label for="v-cnt">Số lượng (tối đa 1000)</label><input id="v-cnt" v-model="f.count" inputmode="numeric" data-field="count" /></div>
          <div class="bfield"><label for="v-mode">Kiểu giảm</label><select id="v-mode" v-model="f.mode"><option value="PERCENT">Phần trăm</option><option value="FIXED">Số tiền cố định</option></select></div>
          <div class="bfield"><label for="v-val">Giá trị</label><input id="v-val" v-model="f.value" inputmode="decimal" data-field="value" /></div>
          <div class="bfield"><label for="v-max">Giảm tối đa (VND)</label><input id="v-max" v-model="f.max_discount" inputmode="numeric" /></div>
          <div class="bfield"><label for="v-min">Đơn tối thiểu (VND)</label><input id="v-min" v-model="f.min_order" inputmode="numeric" /></div>
          <div class="bfield"><label for="v-lim">Số lần dùng mỗi mã</label><input id="v-lim" v-model="f.usage_limit" inputmode="numeric" /></div>
          <div class="bfield"><label for="v-to">Hạn dùng</label><input id="v-to" v-model="f.valid_to" type="date" /></div>
          <div class="bfield full"><label for="v-tag">Tên đợt</label><input id="v-tag" v-model="f.batch_tag" /></div>
        </template>
        <template v-else-if="drawer === 'gift'">
          <div class="bfield"><label for="g-val">Giá trị thẻ (VND) *</label><input id="g-val" v-model="f.initial_value" inputmode="numeric" data-field="gift-value" /></div>
          <div class="bfield"><label for="g-to">Hạn dùng</label><input id="g-to" v-model="f.valid_to" type="date" /></div>
          <div class="bfield full"><label for="g-c">Tặng cho khách (tuỳ chọn)</label><input id="g-c" v-model="f.customer" list="v-custs" /></div>
        </template>
        <template v-else>
          <div class="bfield full"><label for="d-c">Khách hàng *</label><input id="d-c" v-model="f.customer" list="v-custs" data-field="dob-customer" /></div>
          <div class="bfield full"><label for="d-b">Ngày sinh *</label><input id="d-b" v-model="f.birthday" type="date" data-field="dob" /></div>
        </template>
        <datalist id="v-custs"><option v-for="c in customers" :key="c" :value="c" /></datalist>
        <p v-if="err" class="notice" role="alert" data-testid="voucher-error">{{ err }}</p>
      </form>
      <template #footer><button type="submit" form="voucher-form" class="bbtn primary" :disabled="busy" data-testid="voucher-save">Lưu</button></template>
    </BaseSlideOverDrawer>
  </div>
</template>
