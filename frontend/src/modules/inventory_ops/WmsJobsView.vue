<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { runAction, useAsync } from '../../core/useAsync'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import BaseKanbanBoard, { type KanbanColumn } from '../../design-system/BaseKanbanBoard.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { jobAction } from './api'
import { deadlineTone } from './wmsLogic'
import { listJobs } from './wmsApi'
import type { JobCardRow } from './wmsTypes'

const router = useRouter()
const owner = ref('')
const ship = ref('')
const busy = ref(false)
const load = useAsync(() => listJobs(owner.value, ship.value), 'Không tải được việc kho.')
watch([owner, ship], () => void load.reload())

const columns = computed<KanbanColumn[]>(() => (load.data.value?.columns ?? []).map((c) => ({ key: c.stage, label: c.stage })))
const cards = computed<JobCardRow[]>(() => (load.data.value?.columns ?? []).flatMap((c) => [...c.jobs]))
const pending = computed(() => cards.value.filter((j) => j.stage === 'Chờ gửi'))

async function resendAll(): Promise<void> {
  busy.value = true
  let ok = 0
  for (const j of pending.value) if (await runAction(() => jobAction(j.name, 'resend'), toastError)) ok += 1
  busy.value = false
  if (ok > 0) toastOk(`Đã gửi lại ${ok} việc`)
  await load.reload()
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="job-board">
    <BasePageHeader eyebrow="Kho" title="Việc kho" subtitle="Soạn, giao và theo dõi từng đơn xuất theo bước" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <p v-if="(load.data.value?.pending_send ?? 0) > 0" class="bnote error banner" role="alert" data-testid="jb-pending">
      <span>Có {{ load.data.value?.pending_send }} việc chưa gửi được sang chủ hàng.</span>
      <button type="button" class="bbtn" :disabled="busy" @click="resendAll">Gửi lại</button>
    </p>
    <div class="filters">
      <label class="bfield">
        <span class="blabel">Chủ hàng</span>
        <select v-model="owner"><option value="">Tất cả</option><option v-for="x in load.data.value?.owners ?? []" :key="x">{{ x }}</option></select>
      </label>
      <label class="bfield">
        <span class="blabel">Cách giao</span>
        <select v-model="ship"><option value="">Tất cả</option><option v-for="x in load.data.value?.ship_methods ?? []" :key="x">{{ x }}</option></select>
      </label>
      <router-link class="bbtn" to="/vita/inventory-ops/trips">Chuyến tự giao</router-link>
      <router-link class="bbtn" to="/vita/inventory-ops/wave">Soạn gộp</router-link>
    </div>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <BaseKanbanBoard v-else :columns="columns" :cards="cards" :card-key="(j: JobCardRow) => j.name" :column-of="(j: JobCardRow) => j.stage" label="Việc kho theo bước" empty-text="Không có việc" @open="(j: JobCardRow) => router.push(`/vita/inventory-ops/jobs/${j.name}`)">
      <template #card="{ card }">
        <strong>{{ card.job_id }}</strong>
        <span>{{ card.recipient || '—' }}</span>
        <span class="meta">{{ card.owner || 'Chưa gán chủ hàng' }} · {{ card.ship_method }} · {{ card.line_count }} dòng</span>
        <span v-if="card.deadline" class="meta">Hạn giao {{ formatDate(card.deadline) }}</span>
        <span v-if="deadlineTone(card.deadline_band)"><BaseStatusPill :label="deadlineTone(card.deadline_band)?.label ?? ''" :tone="deadlineTone(card.deadline_band)?.tone ?? 'neutral'" /></span>
        <span v-if="card.cod_amount !== '0'" class="meta">Thu hộ {{ formatVnd(card.cod_amount) }}</span>
      </template>
    </BaseKanbanBoard>
  </div>
</template>

<style scoped>
.banner { display: flex; align-items: center; justify-content: space-between; gap: var(--space-12); }
.filters { display: flex; flex-wrap: wrap; gap: var(--space-12); align-items: flex-end; margin-bottom: var(--space-12); }
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
</style>
