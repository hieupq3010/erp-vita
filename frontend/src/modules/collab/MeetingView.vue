<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { session } from '../../core/session'
import { finalizeMinutes, getMeeting, listMeetings, simulateFinalize } from './api'
import { agendaMinutes, nextActionId, pendingActionIds, validActionItem } from './logic'
import type { ActionItem, MeetingDetail, MeetingSummary } from './types'

const meetings = ref<MeetingSummary[]>([])
const detail = ref<MeetingDetail | null>(null)
const minutes = ref('')
const actions = ref<ActionItem[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_collab', 'write'))
const total = computed(() => agendaMinutes(detail.value?.agenda ?? []))
const pending = computed(() => pendingActionIds(actions.value, detail.value?.created ?? {}))
const editable = computed(() => canWrite.value && detail.value !== null && detail.value.status !== 'CANCELLED')

function fail(e: unknown): void {
  error.value = isForbidden(e) ? 'Bạn không có quyền với cuộc họp này.' : describeError(e, 'Thao tác thất bại, thử lại sau.')
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    meetings.value = await listMeetings()
  } catch (e) {
    fail(e)
  } finally {
    loading.value = false
  }
}

async function open(name: string): Promise<void> {
  error.value = null
  notice.value = null
  try {
    const d = await getMeeting(name)
    detail.value = d
    minutes.value = d.minutes
    actions.value = d.action_items.map((a) => ({ ...a }))
  } catch (e) {
    fail(e)
  }
}

function addAction(): void {
  actions.value = [...actions.value, { id: nextActionId(actions.value), text: '', assignee: '', due: null }]
}

async function finalize(): Promise<void> {
  const d = detail.value
  if (!d) return
  const items = actions.value.filter(validActionItem)
  error.value = null
  try {
    const sim = await simulateFinalize(d.name, minutes.value, items)
    const res = await finalizeMinutes(d.name, minutes.value, items)
    notice.value = `Đã chốt biên bản. Sinh mới ${sim.would_create.length - res.pending.length} việc` + (res.pending.length > 0 ? `, ${res.pending.length} việc chờ bật module Việc.` : '.')
    await open(d.name)
  } catch (e) {
    fail(e)
  }
}

onMounted(() => void load())
</script>

<template>
  <section aria-labelledby="meet-h">
    <header class="page-head"><h1 id="meet-h">Cuộc họp</h1></header>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <div v-else class="cols">
      <nav aria-label="Danh sách cuộc họp">
        <ul class="list">
          <li v-for="m in meetings" :key="m.name">
            <button type="button" class="row" :aria-current="detail?.name === m.name" @click="open(m.name)">
              <strong>{{ m.title }}</strong>
              <span class="hint">{{ m.starts_at }} · {{ m.status === 'FINAL' ? 'Đã chốt' : 'Nháp' }}</span>
            </button>
          </li>
          <li v-if="meetings.length === 0" class="hint">Chưa có cuộc họp nào.</li>
        </ul>
      </nav>

      <article v-if="detail" class="detail" data-testid="meeting-detail">
        <h2>{{ detail.title }}</h2>
        <p class="hint">Chủ trì: {{ detail.organizer }} · {{ detail.room || 'Chưa đặt phòng' }} · Tổng {{ total }} phút</p>

        <h3>Chương trình</h3>
        <ol>
          <li v-for="(a, i) in detail.agenda" :key="i">{{ a.title }} ({{ a.presenter }}, {{ a.minutes }} phút)<span v-if="a.conclusion"> — {{ a.conclusion }}</span></li>
        </ol>

        <h3>Biên bản</h3>
        <label>
          <span class="sr-only">Nội dung biên bản</span>
          <textarea v-model="minutes" rows="5" :readonly="!editable" />
        </label>

        <h3>Kết luận và việc cần làm</h3>
        <ul class="acts">
          <li v-for="a in actions" :key="a.id" :class="{ late: detail.overdue.includes(a.id) }">
            <input v-model="a.text" :readonly="!editable" aria-label="Nội dung việc" />
            <input v-model="a.assignee" :readonly="!editable" aria-label="Người thực hiện" />
            <input v-model="a.due" type="date" :readonly="!editable" aria-label="Hạn" />
            <span class="hint">{{ detail.created[a.id] ? `Việc ${detail.created[a.id]}` : 'Chưa sinh việc' }}</span>
          </li>
        </ul>
        <p v-if="pending.length > 0" class="hint">{{ pending.length }} kết luận chưa có việc đi kèm.</p>
        <div v-if="editable" class="actions">
          <button type="button" class="btn" @click="addAction">Thêm kết luận</button>
          <button type="button" class="btn" @click="finalize">Chốt biên bản</button>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.cols { display: grid; grid-template-columns: minmax(220px, 320px) 1fr; gap: var(--space-12); }
.list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
.row { width: 100%; display: flex; flex-direction: column; text-align: left; padding: var(--space-6) var(--space-8); border: 0; border-radius: var(--radius-card); background: transparent; cursor: pointer; }
.row[aria-current='true'] { background: var(--color-surface-muted); }
.detail { display: flex; flex-direction: column; gap: var(--space-8); }
.detail textarea { width: 100%; }
.acts { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-6); }
.acts li { display: flex; gap: var(--space-6); flex-wrap: wrap; align-items: center; }
.acts li.late { color: var(--color-semantic-danger-text); }
.actions { display: flex; gap: var(--space-8); }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media (max-width: 768px) {
  .cols { grid-template-columns: 1fr; }
}
</style>
