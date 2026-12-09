<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { runAction, useAsync } from '../../core/useAsync'
import { formatVnd } from '../../core/money'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { parsePositiveQty, toScaled } from './logic'
import { createTrip, finishJob, listJobs, listTrips, tripAddJob, tripMoveJob, tripRemoveJob } from './wmsApi'
import { STAGE_TONE, movedIndex } from './wmsLogic'
import type { TripJobRow, TripView } from './wmsTypes'

const trips = useAsync(listTrips, 'Không tải được chuyến giao.')
const free = useAsync(async () => {
  const b = await listJobs('', 'Tự giao')
  return b.columns.flatMap((c) => [...c.jobs]).filter((j) => j.trip === '' && (j.stage === 'Cần soạn' || j.stage === 'Đã soạn' || j.stage === 'Đang giao'))
}, 'Không tải được việc Tự giao.')
const form = reactive({ driver: '', plate: '' })
const adding = reactive<Record<string, string>>({})
const busy = ref(false)
const result = ref<{ trip: TripView; job: TripJobRow; kind: 'delivered' | 'delivery_failed' } | null>(null)
const rf = reactive({ cash: '0', reason: '' })
const removing = ref<{ trip: TripView; job: TripJobRow } | null>(null)
const canCreate = computed(() => form.driver.trim() !== '')

async function exec(fn: () => Promise<unknown>, ok: string): Promise<boolean> {
  busy.value = true
  const done = await runAction(fn, toastError)
  busy.value = false
  if (done) {
    toastOk(ok)
    await Promise.all([trips.reload(), free.reload()])
  }
  return done
}
const create = async (): Promise<void> => {
  if (await exec(() => createTrip(form.driver.trim(), form.plate.trim()), 'Đã tạo chuyến')) {
    form.driver = ''
    form.plate = ''
  }
}
const add = (t: TripView): Promise<boolean> => exec(() => tripAddJob(t.name, adding[t.name] ?? ''), 'Đã đưa việc vào chuyến')
const move = (t: TripView, i: number, dir: -1 | 1): Promise<boolean> => exec(() => tripMoveJob(t.name, t.jobs[i]?.name ?? '', movedIndex(i, dir, t.jobs.length)), 'Đã đổi thứ tự')
function openResult(trip: TripView, job: TripJobRow, kind: 'delivered' | 'delivery_failed'): void {
  result.value = { trip, job, kind }
  rf.cash = kind === 'delivered' ? job.cod_amount : '0'
  rf.reason = ''
}
async function submitResult(): Promise<void> {
  const r = result.value
  if (!r) return
  if (r.kind === 'delivered' && toScaled(rf.cash) === null) return toastError('Số tiền thu không hợp lệ')
  if (r.kind === 'delivery_failed' && rf.reason.trim() === '') return toastError('Cần nhập lý do giao lỗi')
  const args = r.kind === 'delivered' ? { cash: parsePositiveQty(rf.cash) ?? '0' } : { reason: rf.reason.trim() }
  if (await exec(() => finishJob(r.job.name, r.kind, args), r.kind === 'delivered' ? 'Đã giao' : 'Đã báo giao lỗi')) result.value = null
}
async function confirmRemove(): Promise<void> {
  const r = removing.value
  removing.value = null
  if (r) await exec(() => tripRemoveJob(r.trip.name, r.job.name), 'Đã bỏ việc khỏi chuyến')
}
</script>

<template>
  <ForbiddenView v-if="trips.forbidden.value" :code="trips.forbidden.value" />
  <div v-else class="bpage" data-testid="trips-view">
    <BasePageHeader eyebrow="Kho" title="Chuyến tự giao" subtitle="Gom việc Tự giao vào một chuyến, sắp thứ tự giao, ghi kết quả từng điểm" />
    <p v-if="trips.error.value" class="bnote error" role="alert">{{ trips.error.value }}</p>
    <form class="bform panel" @submit.prevent="create">
      <div class="bfield"><label for="tr-d">Người giao *</label><input id="tr-d" v-model="form.driver" autocomplete="off" /></div>
      <div class="bfield"><label for="tr-p">Biển số</label><input id="tr-p" v-model="form.plate" autocomplete="off" /></div>
      <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy || !canCreate">Tạo chuyến</button></div>
    </form>
    <p v-if="trips.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <p v-else-if="(trips.data.value ?? []).length === 0" class="bnote">Chưa có chuyến nào.</p>
    <article v-for="t in trips.data.value" :key="t.name" class="card" data-testid="trip">
      <header>
        <strong>{{ t.driver }}</strong> <span class="meta">{{ t.plate || 'Chưa có biển số' }}</span>
        <BaseStatusPill :label="t.state" :tone="t.state === 'Hoàn tất' ? 'success' : t.state === 'Đang chạy' ? 'warning' : 'info'" />
        <span class="meta">Tiền đã thu {{ formatVnd(t.cash) }}</span>
      </header>
      <ol class="jobs">
        <li v-for="(j, i) in t.jobs" :key="j.name">
          <div class="info">
            <strong>{{ j.seq }}. {{ j.recipient || j.name }}</strong><span class="meta">{{ j.address }}</span>
            <span class="meta">Thu hộ {{ formatVnd(j.cod_amount) }}</span>
            <BaseStatusPill :label="j.stage" :tone="STAGE_TONE[j.stage]" /><span v-if="j.fail_reason" class="meta">{{ j.fail_reason }}</span>
          </div>
          <div class="acts">
            <button type="button" class="bbtn" :disabled="busy || i === 0" :aria-label="`Đưa ${j.recipient} lên trước`" @click="move(t, i, -1)">Lên</button>
            <button type="button" class="bbtn" :disabled="busy || i === t.jobs.length - 1" :aria-label="`Đưa ${j.recipient} xuống sau`" @click="move(t, i, 1)">Xuống</button>
            <template v-if="j.stage === 'Đang giao'">
              <button type="button" class="bbtn primary" :disabled="busy" @click="openResult(t, j, 'delivered')">Đã giao</button>
              <button type="button" class="bbtn danger" :disabled="busy" @click="openResult(t, j, 'delivery_failed')">Giao lỗi</button>
            </template>
            <button v-if="j.stage !== 'Hoàn tất'" type="button" class="bbtn" :disabled="busy" @click="removing = { trip: t, job: j }">Bỏ ra</button>
          </div>
        </li>
      </ol>
      <div v-if="t.state !== 'Hoàn tất'" class="acts">
        <select v-model="adding[t.name]" :aria-label="`Chọn việc thêm vào chuyến ${t.driver}`"><option value="">Chọn việc Tự giao…</option><option v-for="j in free.data.value ?? []" :key="j.name" :value="j.name">{{ j.job_id }} · {{ j.recipient }}</option></select>
        <button type="button" class="bbtn" :disabled="busy || !adding[t.name]" @click="add(t)">Thêm vào chuyến</button>
      </div>
    </article>
    <BaseSlideOverDrawer :open="result !== null" :title="result?.kind === 'delivered' ? 'Xác nhận đã giao' : 'Báo giao lỗi'" @close="result = null">
      <form class="bform" @submit.prevent="submitResult">
        <div v-if="result?.kind === 'delivered'" class="bfield full"><label for="r-c">Tiền thu (VND)</label><input id="r-c" v-model="rf.cash" inputmode="decimal" /></div>
        <div v-else class="bfield full"><label for="r-r">Lý do giao lỗi *</label><textarea id="r-r" v-model="rf.reason" rows="3" /></div>
        <div class="bfield full"><button type="submit" class="bbtn primary" :disabled="busy">Xác nhận</button></div>
      </form>
    </BaseSlideOverDrawer>
    <BaseConfirmModal :open="removing !== null" title="Bỏ việc khỏi chuyến" message="Việc quay về danh sách Tự giao chưa vào chuyến." confirm-label="Bỏ ra" :busy="busy" @confirm="confirmRemove" @cancel="removing = null" />
  </div>
</template>

<style scoped>
.panel { margin-bottom: var(--space-16); }
.full { grid-column: 1 / -1; }
.card { border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12); margin-bottom: var(--space-12); }
.card header { display: flex; flex-wrap: wrap; gap: var(--space-8); align-items: center; }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.jobs { list-style: none; margin: var(--space-8) 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-8); }
.jobs li { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--space-8); padding: var(--space-8) 0; border-top: 1px solid var(--color-border-subtle); }
.info { display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; }
.acts { display: flex; flex-wrap: wrap; gap: var(--space-8); align-items: center; }
</style>
