<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { parsePositiveQty } from './logic'
import { cashOverview, createHandover, decideHandover } from './wmsApi'
import type { HandoverRow } from './wmsTypes'

const load = useAsync(cashOverview, 'Không tải được tiền thủ kho đang giữ.')
const form = reactive({ owner: '', amount: '', receiver: '', note: '' })
const busy = ref(false)
const deciding = ref<{ row: HandoverRow; accept: boolean } | null>(null)
const holding = computed(() => load.data.value?.owners.find((o) => o.owner === form.owner)?.holding ?? '0')
const amount = computed(() => parsePositiveQty(form.amount))
const canCreate = computed(() => form.owner !== '' && amount.value !== null && form.receiver.trim() !== '')
const TONE: Readonly<Record<string, 'warning' | 'success' | 'danger'>> = { 'Chờ xác nhận': 'warning', 'Đã xác nhận': 'success', 'Từ chối': 'danger' }
// Người lập không tự xác nhận phiếu của mình (server vẫn kiểm).
const myUser = computed(() => (session.data as { user?: string } | null)?.user ?? '')

async function exec(fn: () => Promise<unknown>, ok: string): Promise<boolean> {
  busy.value = true
  const done = await runAction(fn, toastError)
  busy.value = false
  if (done) {
    toastOk(ok)
    await load.reload()
  }
  return done
}
async function create(): Promise<void> {
  if (!canCreate.value || amount.value === null) return
  const a = amount.value
  if (await exec(() => createHandover(form.owner, a, form.receiver.trim(), form.note.trim()), 'Đã lập phiếu bàn giao, chờ bên nhận xác nhận')) {
    form.amount = ''
    form.note = ''
  }
}
async function confirmDecide(): Promise<void> {
  const d = deciding.value
  deciding.value = null
  if (d) await exec(() => decideHandover(d.row.name, d.accept), d.accept ? 'Đã xác nhận nhận tiền' : 'Đã từ chối phiếu')
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="handover-view">
    <BasePageHeader eyebrow="Kho" title="Tiền thủ kho đang giữ" subtitle="Tiền thu hộ theo chủ hàng, phí ship đã ứng và phiếu bàn giao" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <p v-else-if="(load.data.value?.owners ?? []).length === 0" class="bnote">Thủ kho chưa giữ khoản thu hộ nào.</p>
    <dl class="bstats">
      <div v-for="o in load.data.value?.owners ?? []" :key="o.owner" class="bstat">
        <dt>{{ o.owner }}</dt><dd>{{ formatVnd(o.holding) }}</dd>
        <p class="meta">Thu {{ formatVnd(o.collected) }} · đã bàn giao {{ formatVnd(o.handed) }} · phí ship ứng {{ formatVnd(o.advance) }}</p>
      </div>
    </dl>
    <h2 class="sec">Lập phiếu bàn giao</h2>
    <form class="bform panel" novalidate @submit.prevent="create">
      <div class="bfield">
        <label for="h-o">Chủ hàng</label>
        <select id="h-o" v-model="form.owner"><option value="">Chọn chủ hàng</option><option v-for="o in load.data.value?.owners ?? []" :key="o.owner">{{ o.owner }}</option></select>
      </div>
      <div class="bfield"><label for="h-a">Số tiền (VND)</label><input id="h-a" v-model="form.amount" inputmode="decimal" :aria-describedby="'h-hint'" /><p id="h-hint" class="meta">Đang giữ {{ formatVnd(holding) }}</p></div>
      <div class="bfield"><label for="h-r">Bên nhận (tài khoản)</label><input id="h-r" v-model="form.receiver" autocomplete="off" /></div>
      <div class="bfield"><label for="h-n">Ghi chú</label><input id="h-n" v-model="form.note" /></div>
      <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy || !canCreate">Lập phiếu bàn giao</button></div>
    </form>
    <h2 class="sec">Phiếu gần đây</h2>
    <p v-if="(load.data.value?.recent ?? []).length === 0" class="bnote">Chưa có phiếu bàn giao.</p>
    <article v-for="r in load.data.value?.recent ?? []" :key="r.name" class="card" data-testid="handover-row">
      <strong>{{ formatVnd(r.amount) }}</strong> · {{ r.owner }} → {{ r.receiver }}
      <BaseStatusPill :label="r.status" :tone="TONE[r.status] ?? 'neutral'" />
      <span class="meta">{{ formatDate(r.modified, true) }} · lập bởi {{ r.by }}<template v-if="r.note"> · {{ r.note }}</template></span>
      <span v-if="r.status === 'Chờ xác nhận' && r.by !== myUser" class="acts">
        <button type="button" class="bbtn primary" :disabled="busy" @click="deciding = { row: r, accept: true }">Xác nhận đã nhận</button>
        <button type="button" class="bbtn danger" :disabled="busy" @click="deciding = { row: r, accept: false }">Từ chối</button>
      </span>
    </article>
    <BaseConfirmModal :open="deciding !== null" :title="deciding?.accept ? 'Xác nhận nhận tiền' : 'Từ chối phiếu'" :message="deciding?.accept ? 'Xác nhận bạn đã nhận đủ số tiền bàn giao?' : 'Từ chối phiếu: số tiền quay lại danh sách thủ kho đang giữ.'" confirm-label="Xác nhận" :danger="deciding?.accept === false" :busy="busy" @confirm="confirmDecide" @cancel="deciding = null" />
  </div>
</template>

<style scoped>
.sec { font-size: var(--font-size-16); margin: var(--space-16) 0 var(--space-8); }
.full { grid-column: 1 / -1; }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); margin: var(--space-4) 0 0; }
.card { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); padding: var(--space-10); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); margin-bottom: var(--space-8); }
.acts { display: flex; gap: var(--space-8); margin-left: auto; }
.panel { margin-bottom: var(--space-12); }
</style>
