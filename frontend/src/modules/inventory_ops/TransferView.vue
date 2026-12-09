<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { simulateTransfer } from './api'
import { parsePositiveQty } from './logic'
import { closeTransfer, createTransfer, listTransfers, receiveTransfer, transferStep } from './wmsApi'
import { qtyText, transferOutstanding } from './wmsLogic'
import type { TransferDoc } from './wmsTypes'

const load = useAsync(listTransfers, 'Không tải được phiếu điều chuyển.')
const form = reactive({ source: '', dest: '' })
const draft = ref([{ item: '', lot: '', qty: '' }])
const simText = ref<string | null>(null)
const busy = ref(false)
const receiving = ref<TransferDoc | null>(null)
const got = ref<{ item: string; lot: string; qty: string }[]>([])
const closing = ref<{ doc: TransferDoc; cancel: boolean } | null>(null)

const LABEL: Readonly<Record<string, string>> = { DRAFT: 'Nháp', IN_TRANSIT: 'Đang đi đường', RECEIVED: 'Đã nhận', CANCELLED: 'Đã hủy' }
const TONE: Readonly<Record<string, 'neutral' | 'warning' | 'success'>> = { DRAFT: 'neutral', IN_TRANSIT: 'warning', RECEIVED: 'success', CANCELLED: 'neutral' }

const lines = computed(() => draft.value.map((l) => ({ item: l.item.trim(), lot: l.lot.trim(), qty: parsePositiveQty(l.qty) })))
const valid = computed(() => form.source.trim() !== '' && form.dest.trim() !== '' && form.source !== form.dest && lines.value.every((l) => l.item !== '' && l.qty !== null))
const payload = (): { item: string; lot: string; qty: string }[] => lines.value.map((l) => ({ item: l.item, lot: l.lot, qty: l.qty ?? '0' }))

async function exec(fn: () => Promise<unknown>, ok: string): Promise<void> {
  busy.value = true
  const done = await runAction(fn, toastError)
  busy.value = false
  if (done) {
    toastOk(ok)
    await load.reload()
  }
}
async function simulate(): Promise<void> {
  if (!valid.value) return toastError('Nhập kho đi, kho đến khác nhau và các dòng hợp lệ')
  busy.value = true
  await runAction(async () => {
    const r = await simulateTransfer(form.source, form.dest, payload())
    simText.value = `Hợp lệ: sau khi xuất đi phiếu ở trạng thái ${LABEL[r.state] ?? r.state}.`
  }, toastError)
  busy.value = false
}
async function create(): Promise<void> {
  if (!valid.value) return toastError('Nhập kho đi, kho đến khác nhau và các dòng hợp lệ')
  await exec(async () => {
    await createTransfer(form.source.trim(), form.dest.trim(), payload())
    draft.value = [{ item: '', lot: '', qty: '' }]
    simText.value = null
  }, 'Đã tạo phiếu điều chuyển')
}
function openReceive(t: TransferDoc): void {
  receiving.value = t
  got.value = t.lines.map((l) => ({ item: l.item, lot: l.lot, qty: transferOutstanding(l) }))
}
async function submitReceive(): Promise<void> {
  const t = receiving.value
  if (!t) return
  await exec(() => receiveTransfer(t.name, got.value), 'Đã ghi nhận hàng nhận')
  receiving.value = null
}
async function confirmClose(): Promise<void> {
  const c = closing.value
  closing.value = null
  if (c) await exec(() => closeTransfer(c.doc.name, c.cancel), c.cancel ? 'Đã hủy, hàng quay về kho đi' : 'Đã chốt nhận thiếu')
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="transfer-view">
    <BasePageHeader eyebrow="Kho" title="Điều chuyển kho" subtitle="Hai pha: xuất đi (hàng đi đường), rồi kho đến nhận" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <form class="bform panel" novalidate @submit.prevent="create">
      <div class="bfield"><label for="t-src">Kho đi</label><input id="t-src" v-model="form.source" autocomplete="off" /></div>
      <div class="bfield"><label for="t-dst">Kho đến</label><input id="t-dst" v-model="form.dest" autocomplete="off" /></div>
      <div v-for="(l, i) in draft" :key="i" class="bfield full row">
        <input v-model="l.item" placeholder="Mặt hàng" :aria-label="`Mặt hàng dòng ${i + 1}`" />
        <input v-model="l.lot" placeholder="Lô (tuỳ chọn)" :aria-label="`Lô dòng ${i + 1}`" />
        <input v-model="l.qty" placeholder="Số lượng" inputmode="decimal" :aria-label="`Số lượng dòng ${i + 1}`" />
        <button v-if="draft.length > 1" type="button" class="bbtn" @click="draft.splice(i, 1)">Bỏ dòng</button>
      </div>
      <div class="bfield full acts">
        <button type="button" class="bbtn" @click="draft.push({ item: '', lot: '', qty: '' })">Thêm dòng</button>
        <button type="button" class="bbtn" :disabled="busy" @click="simulate">Mô phỏng</button>
        <button type="submit" class="bbtn primary" :disabled="busy">Tạo phiếu</button>
      </div>
      <p v-if="simText" class="bnote full" role="status">{{ simText }}</p>
    </form>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <p v-else-if="(load.data.value ?? []).length === 0" class="bnote">Chưa có phiếu điều chuyển.</p>
    <article v-for="t in load.data.value" :key="t.name" class="card" data-testid="transfer-row">
      <header>
        <strong>{{ t.source }} → {{ t.dest }}</strong>
        <BaseStatusPill :label="LABEL[t.status] ?? t.status" :tone="TONE[t.status] ?? 'neutral'" />
      </header>
      <ul class="plain"><li v-for="(l, i) in t.lines" :key="i">{{ l.item }} {{ l.lot }} · {{ qtyText(l.qty) }} (nhận {{ qtyText(l.received) }}, trả về {{ qtyText(l.returned) }})</li></ul>
      <div class="acts">
        <button v-if="t.status === 'DRAFT'" type="button" class="bbtn primary" :disabled="busy" @click="exec(() => transferStep(t.name, 'dispatch_transfer'), 'Đã xuất đi')">Xuất đi</button>
        <template v-if="t.status === 'IN_TRANSIT'">
          <button type="button" class="bbtn primary" :disabled="busy" @click="openReceive(t)">Nhận hàng</button>
          <button type="button" class="bbtn" :disabled="busy" @click="closing = { doc: t, cancel: false }">Chốt nhận thiếu</button>
          <button type="button" class="bbtn danger" :disabled="busy" @click="closing = { doc: t, cancel: true }">Hủy chuyển</button>
        </template>
      </div>
    </article>
    <BaseSlideOverDrawer :open="receiving !== null" title="Nhận hàng điều chuyển" @close="receiving = null">
      <form class="bform" @submit.prevent="submitReceive">
        <div v-for="(g, i) in got" :key="i" class="bfield full"><label :for="`r-${i}`">{{ g.item }} {{ g.lot }}</label><input :id="`r-${i}`" v-model="g.qty" inputmode="decimal" /></div>
        <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy">Xác nhận đã nhận</button></div>
      </form>
    </BaseSlideOverDrawer>
    <BaseConfirmModal :open="closing !== null" :title="closing?.cancel ? 'Hủy điều chuyển' : 'Chốt nhận thiếu'" :message="closing?.cancel ? 'Hủy phiếu: toàn bộ hàng đang đi đường quay về kho đi.' : 'Chốt phiếu: phần chưa nhận quay về kho đi.'" confirm-label="Xác nhận" :danger="closing?.cancel === true" :busy="busy" @confirm="confirmClose" @cancel="closing = null" />
  </div>
</template>

<style scoped>
.panel { margin-bottom: var(--space-16); }
.row { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)) auto; gap: var(--space-8); }
.acts { display: flex; flex-wrap: wrap; gap: var(--space-8); margin-top: var(--space-8); }
.full { grid-column: 1 / -1; }
.card { border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12); margin-bottom: var(--space-12); }
.card header { display: flex; justify-content: space-between; gap: var(--space-8); align-items: center; }
.plain { margin: var(--space-8) 0 0; padding-left: var(--space-16); font-size: var(--font-size-13); }
@media (max-width: 768px) { .row { grid-template-columns: minmax(0, 1fr); } }
</style>
