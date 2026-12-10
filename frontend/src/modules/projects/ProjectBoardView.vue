<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { session } from '../../core/session'
import BaseKanbanBoard, { type KanbanColumn, type KanbanMove } from '../../design-system/BaseKanbanBoard.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { toastOk } from '../../design-system/toast'
import { usePromiseGate } from '../../design-system/usePromiseGate'
import { board as loadBoard, moveItem } from './api'
import { COLUMN_LABEL, COLUMN_ORDER, canDrop, groupByDueDate, needsReturnReason, progressTone } from './logic'
import type { Board, ColumnId, WorkItem } from './types'

type Mode = 'kanban' | 'calendar'

const router = useRouter()
const mode = ref<Mode>('kanban')
const data = ref<Board | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const returnGate = usePromiseGate<string>()
const returnItem = ref<WorkItem | null>(null)
const returnReason = ref('')

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_projects', 'write'))
const days = computed(() => groupByDueDate(data.value?.items ?? []))
const columns: KanbanColumn[] = COLUMN_ORDER.map((c) => ({ key: c, label: COLUMN_LABEL[c] }))
const cards = computed<WorkItem[]>(() => (data.value === null ? [] : COLUMN_ORDER.flatMap((c) => data.value?.columns[c] ?? [])))

async function load(silent = false): Promise<void> {
  if (!silent) loading.value = true
  error.value = null
  try {
    data.value = await loadBoard('')
  } catch (e) {
    error.value = isForbidden(e) ? 'Bạn không có quyền xem bảng việc.' : describeError(e, 'Không tải được bảng việc.')
  } finally {
    loading.value = false
  }
}

/** Server từ chối (guard chuyển cột/RBAC) thì ném lỗi: thẻ hoàn tác và toast nêu lý do. */
async function onMove(m: KanbanMove<WorkItem>): Promise<boolean> {
  const to = m.to as ColumnId
  let reason = ''
  if (needsReturnReason(m.card, to)) {
    returnItem.value = m.card
    returnReason.value = ''
    const r = await returnGate.ask()
    if (r === null) return false
    reason = r
  }
  await moveItem(m.card.name, to, reason)
  toastOk(`Đã chuyển "${m.card.title}" sang ${COLUMN_LABEL[to]}`)
  await load(true)
  return true
}
function confirmReturn(): void {
  if (returnReason.value.trim() !== '') returnGate.answer(returnReason.value.trim())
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
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <BaseKanbanBoard
      v-else-if="data && mode === 'kanban'"
      :columns="columns"
      :cards="cards"
      :card-key="(it: WorkItem) => it.name"
      :column-of="(it: WorkItem) => it.column"
      :can-drag="(it: WorkItem) => canWrite && it.reachable.length > 0"
      :can-drop="(it: WorkItem, to: string) => canDrop(it, to as ColumnId)"
      :on-move="onMove"
      label="Việc theo cột"
      empty-text="Chưa có việc"
      data-testid="work-board"
      @open="(it: WorkItem) => router.push(`/vita/projects/task/${it.name}`)"
    >
      <template #card="{ card }">
        <strong>{{ card.title }}</strong>
        <span class="hint">{{ card.assignee ?? 'Chưa gán' }}<template v-if="card.due_date"> · hạn {{ card.due_date }}</template></span>
        <span v-if="card.overdue" class="late">Quá hạn</span>
        <span
          class="bar"
          :data-tone="progressTone(card.progress)"
          role="progressbar"
          :aria-valuenow="card.progress"
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-label="`Tiến độ ${card.progress}%`"
        >
          <i :style="{ width: `${card.progress}%` }" />
        </span>
      </template>
    </BaseKanbanBoard>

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

    <BaseSlideOverDrawer :open="returnGate.isOpen.value" title="Trả lại việc" @close="returnGate.answer(null)">
      <p>Việc <strong>{{ returnItem?.title }}</strong> sẽ về cột Đang làm. Nhập lý do để người làm biết cần sửa gì.</p>
      <div class="bfield full"><label for="return-reason">Lý do trả lại (bắt buộc)</label><textarea id="return-reason" v-model="returnReason" rows="3" /></div>
      <template #footer>
        <button type="button" class="bbtn" @click="returnGate.answer(null)">Hủy</button>
        <button type="button" class="bbtn primary" :disabled="returnReason.trim() === ''" @click="confirmReturn">Trả lại</button>
      </template>
    </BaseSlideOverDrawer>
  </section>
</template>

<style scoped>
.late { color: var(--color-semantic-danger-text); }
.bar { display: block; height: var(--space-4); background: var(--color-border-subtle); border-radius: var(--radius-card); overflow: hidden; }
.bar i { display: block; height: 100%; background: var(--color-text-body); }
.bar[data-tone='done'] i { background: var(--color-semantic-success-text); }
.days { display: flex; flex-direction: column; gap: var(--space-12); }
.day h2 { font-size: var(--font-size-13); font-weight: var(--font-weight-bold); margin: 0 0 var(--space-4); }
.day ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
.day li { display: flex; gap: var(--space-8); flex-wrap: wrap; }
</style>
