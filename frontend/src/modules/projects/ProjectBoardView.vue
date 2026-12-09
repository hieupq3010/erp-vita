<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { session } from '../../core/session'
import { board as loadBoard, moveItem } from './api'
import { COLUMN_LABEL, COLUMN_ORDER, canDrop, groupByDueDate, needsReturnReason, progressTone } from './logic'
import type { Board, ColumnId, WorkItem } from './types'

type Mode = 'kanban' | 'calendar'

const mode = ref<Mode>('kanban')
const data = ref<Board | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const dragging = ref<WorkItem | null>(null)

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_projects', 'write'))
const days = computed(() => groupByDueDate(data.value?.items ?? []))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    data.value = await loadBoard('')
  } catch (e) {
    error.value = isForbidden(e) ? 'Bạn không có quyền xem bảng việc.' : describeError(e, 'Không tải được bảng việc.')
  } finally {
    loading.value = false
  }
}

async function drop(to: ColumnId): Promise<void> {
  const item = dragging.value
  dragging.value = null
  if (!item || !canWrite.value || !canDrop(item, to)) return
  await moveTo(item, to)
}

async function moveTo(item: WorkItem, to: ColumnId): Promise<void> {
  if (!canDrop(item, to)) return
  let reason = ''
  if (needsReturnReason(item, to)) {
    reason = window.prompt('Lý do trả lại (bắt buộc):', '')?.trim() ?? ''
    if (reason === '') {
      notice.value = 'Trả lại việc cần nhập lý do.'
      return
    }
  }
  error.value = null
  notice.value = null
  try {
    await moveItem(item.name, to, reason)
    await load()
  } catch (e) {
    error.value = describeError(e, 'Không chuyển được việc.')
  }
}

function onPick(item: WorkItem, ev: Event): void {
  const v = (ev.target as HTMLSelectElement).value
  if (v === '') return
  void moveTo(item, v as ColumnId)
}

onMounted(() => void load())
</script>

<template>
  <section class="board" aria-labelledby="board-h">
    <header class="page-head">
      <h1 id="board-h">Bảng việc</h1>
      <div class="head-actions" role="group" aria-label="Chế độ xem">
        <button type="button" class="chip" :aria-pressed="mode === 'kanban'" @click="mode = 'kanban'">Kanban</button>
        <button type="button" class="chip" :aria-pressed="mode === 'calendar'" @click="mode = 'calendar'">Lịch</button>
      </div>
    </header>

    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <div v-else-if="data && mode === 'kanban'" class="lanes" data-testid="work-board">
      <section
        v-for="col in COLUMN_ORDER"
        :key="col"
        class="lane"
        :aria-label="COLUMN_LABEL[col]"
        @dragover.prevent
        @drop="drop(col)"
      >
        <header class="lane-head">
          <h2>{{ COLUMN_LABEL[col] }}</h2>
          <span class="hint">{{ data.columns[col].length }} việc</span>
        </header>
        <article
          v-for="it in data.columns[col]"
          :key="it.name"
          class="card"
          :draggable="canWrite && it.reachable.length > 0"
          @dragstart="dragging = it"
        >
          <strong>{{ it.title }}</strong>
          <span class="hint">{{ it.assignee ?? 'Chưa gán' }}<template v-if="it.due_date"> · hạn {{ it.due_date }}</template></span>
          <span v-if="it.overdue" class="late">Quá hạn</span>
          <span
            class="bar"
            :data-tone="progressTone(it.progress)"
            role="progressbar"
            :aria-valuenow="it.progress"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-label="`Tiến độ ${it.progress}%`"
          >
            <i :style="{ width: `${it.progress}%` }" />
          </span>
          <label v-if="canWrite && it.reachable.length" class="move">
            <span class="sr-only">Chuyển {{ it.title }} tới cột</span>
            <select @change="onPick(it, $event)">
              <option value="">Chuyển tới…</option>
              <option v-for="c in it.reachable" :key="c" :value="c">{{ COLUMN_LABEL[c] }}</option>
            </select>
          </label>
        </article>
      </section>
    </div>

    <div v-else-if="data" class="days" data-testid="work-calendar">
      <p v-if="days.length === 0" class="state">Chưa có việc nào có hạn.</p>
      <section v-for="[day, rows] in days" :key="day" class="day">
        <h2>{{ day }}</h2>
        <ul>
          <li v-for="it in rows" :key="it.name">
            <span>{{ it.title }}</span>
            <span class="hint">{{ it.assignee ?? '' }} · {{ COLUMN_LABEL[it.column ?? 'mo'] }}</span>
            <span v-if="it.overdue" class="late">Quá hạn</span>
          </li>
        </ul>
      </section>
    </div>
  </section>
</template>

<style scoped>
.lanes { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(240px, 1fr); gap: var(--space-12); overflow-x: auto; padding-bottom: var(--space-8); }
.lane { background: var(--color-surface-muted); border-radius: var(--radius-card); padding: var(--space-8); display: flex; flex-direction: column; gap: var(--space-8); min-height: 160px; }
.lane-head { display: flex; flex-direction: column; gap: var(--space-2); }
.lane-head h2 { font-size: var(--font-size-13); font-weight: var(--font-weight-bold); margin: 0; }
.card { background: var(--color-surface-page); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-8); display: flex; flex-direction: column; gap: var(--space-4); }
.card[draggable='true'] { cursor: grab; }
.late { color: var(--color-semantic-danger-text); }
.bar { display: block; height: var(--space-4); background: var(--color-border-subtle); border-radius: var(--radius-card); overflow: hidden; }
.bar i { display: block; height: 100%; background: var(--color-text-body); }
.bar[data-tone='done'] i { background: var(--color-semantic-success-text); }
.days { display: flex; flex-direction: column; gap: var(--space-12); }
.day h2 { font-size: var(--font-size-13); font-weight: var(--font-weight-bold); margin: 0 0 var(--space-4); }
.day ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
.day li { display: flex; gap: var(--space-8); flex-wrap: wrap; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media (max-width: 768px) {
  .lanes { grid-auto-flow: row; grid-auto-columns: auto; }
}
</style>
