<script setup lang="ts">
import { computed, ref } from 'vue'
import { listDocs } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { jobAction } from './api'
import { jobActions, sortJobs } from './logic'
import type { JobAction, JobStage } from './types'

interface JobRow {
  readonly name: string
  readonly stage: JobStage
}

interface RawRow {
  readonly name: string
  readonly status: JobStage
}

const LABEL: Readonly<Record<JobAction, string>> = {
  pick_done: 'Soạn xong',
  ship: 'Giao vận chuyển',
  resend: 'Gửi lại',
  delivered: 'Đã giao',
  delivery_failed: 'Giao lỗi',
  cancel: 'Hủy việc',
}

const jobs = ref<JobRow[]>([])
const serverError = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const pending = computed(() => jobs.value.filter((j) => j.stage === 'Chờ gửi').length)

async function load(): Promise<void> {
  try {
    const raw = await listDocs<RawRow>('Vita Inventory Op', { op_type: 'JOB' })
    jobs.value = sortJobs(raw.filter((r) => r.status !== 'Hoàn tất' && r.status !== 'Hủy').map((r) => ({ name: r.name, stage: r.status })))
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Không tải được việc kho.')
  }
}
void load()

async function run(j: JobRow, a: JobAction): Promise<void> {
  serverError.value = null
  let args: Record<string, unknown> = {}
  if (a === 'delivery_failed') {
    const reason = window.prompt('Lý do giao lỗi')
    if (reason === null || reason.trim() === '') return
    args = { reason }
  }
  busy.value = true
  try {
    await jobAction(j.name, a, args)
    await load()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else serverError.value = describeError(e, 'Thao tác không thành công.')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="jb-title" data-testid="job-board">
    <div class="page-head"><h1 id="jb-title">Việc kho</h1></div>
    <p v-if="pending > 0" class="state error" role="alert" data-testid="jb-pending">Có {{ pending }} việc chưa gửi được sang chủ hàng, hệ thống sẽ gửi lại.</p>
    <p v-if="serverError" class="state error" role="alert">{{ serverError }}</p>
    <table class="stack-table">
      <caption class="visually-hidden">Việc kho đang xử lý</caption>
      <thead><tr><th scope="col">Việc</th><th scope="col">Bước</th><th scope="col">Thao tác</th></tr></thead>
      <tbody>
        <tr v-for="j in jobs" :key="j.name" data-testid="jb-row">
          <td data-label="Việc">{{ j.name }}</td>
          <td data-label="Bước">{{ j.stage }}</td>
          <td data-label="Thao tác"><button v-for="a in jobActions(j.stage)" :key="a" class="btn" :disabled="busy" @click="run(j, a)">{{ LABEL[a] }}</button></td>
        </tr>
      </tbody>
    </table>
    <p v-if="jobs.length === 0" class="hint">Không có việc nào đang xử lý.</p>
  </section>
</template>
