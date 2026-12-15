<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BaseKanbanBoard, { type KanbanColumn, type KanbanMove } from '../../design-system/BaseKanbanBoard.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { usePromiseGate } from '../../design-system/usePromiseGate'
import DigestPanel from './DigestPanel.vue'
import { session } from '../../core/session'
import { counters as loadCounters } from './api'
import { moveTask, myTasks } from './tasksApi'
import { COLUMNS, GROUPS, ROLE_LABEL, SORTS, STATUS_LABEL, TABS, canDragTask, groupTone, isColumn, needsReason } from './tasksLogic'
import type { TaskRow, TaskSort, TaskTab } from './tasksTypes'
import type { Counters } from './types'

type Mode = 'list' | 'group' | 'kanban'
const MODES: readonly { key: Mode; label: string }[] = [
  { key: 'list', label: 'Danh sách' },
  { key: 'group', label: 'Theo hạn' },
  { key: 'kanban', label: 'Kanban' },
]

const router = useRouter()
const uid = useId()
type Sub = 'all' | 'open' | 'overdue' | 'today' | 'week' | 'review' | 'done'
const SUBS: readonly { key: Sub; label: string }[] = [
  { key: 'all', label: 'Tất cả' }, { key: 'open', label: 'Đang mở' }, { key: 'overdue', label: 'Quá hạn' }, { key: 'today', label: 'Hôm nay' },
  { key: 'week', label: 'Tuần này' }, { key: 'review', label: 'Chờ tôi duyệt' }, { key: 'done', label: 'Đã xong' },
]
// Nhớ cách xem, kiểu sắp xếp và bộ lọc phụ của từng người dùng trên máy này.
const PREF_KEY = 'vita.mytasks.prefs'
function readPrefs(): { mode?: Mode; sort?: TaskSort; sub?: Sub } {
  try {
    return JSON.parse(localStorage.getItem(PREF_KEY) ?? '{}') as { mode?: Mode; sort?: TaskSort; sub?: Sub }
  } catch {
    return {}
  }
}
const prefs = readPrefs()
const tab = ref<TaskTab>('mine')
const q = ref('')
const sort = ref<TaskSort>(prefs.sort ?? 'due')
const hideDone = ref(false)
const mode = ref<Mode>(prefs.mode ?? 'list')
const sub = ref<Sub>(prefs.sub ?? 'all')
watch([mode, sort, sub], () => localStorage.setItem(PREF_KEY, JSON.stringify({ mode: mode.value, sort: sort.value, sub: sub.value })))
const me = computed(() => session.data?.user ?? '')
const strip = ref<Counters | null>(null)
void loadCounters().then((c) => (strip.value = c)).catch(() => (strip.value = null))
const finished = (t: TaskRow): boolean => t.status === 'Completed' || t.status === 'Cancelled'
function matchesSub(t: TaskRow, f: Sub): boolean {
  switch (f) {
    case 'open': return !finished(t)
    case 'overdue': return t.overdue
    case 'today': return t.group === 'today'
    case 'week': return t.group === 'today' || t.group === 'tomorrow' || t.group === 'week'
    case 'review': return t.status === 'Pending Review' && t.assigned_by === me.value
    case 'done': return t.status === 'Completed'
    default: return true
  }
}
const returnGate = usePromiseGate<string>()
const pendingReturn = ref<TaskRow | null>(null)
const reason = ref('')

const load = useAsync(() => myTasks(tab.value, q.value, sort.value, hideDone.value), 'Không tải được danh sách việc.')
let timer: ReturnType<typeof setTimeout> | undefined
watch([tab, sort, hideDone], () => void load.reload())
watch(q, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load.reload(), 300)
})

const counts = computed(() => load.data.value?.counts)
const allItems = computed(() => load.data.value?.items ?? [])
const items = computed(() => allItems.value.filter((t) => matchesSub(t, sub.value)))
const subCount = (f: Sub): number => allItems.value.filter((t) => matchesSub(t, f)).length
const kanbanCols = computed<KanbanColumn[]>(() => COLUMNS.map((c) => ({ key: c.key, label: c.label })))
const groupRows = computed(() => GROUPS.map((g) => ({ ...g, rows: items.value.filter((t) => t.group === g.key) })).filter((g) => g.rows.length > 0))

function open(t: TaskRow): void {
  void router.push(`/vita/projects/task/${t.name}`)
}

/** Kéo thả: optimistic ở BaseKanbanBoard; server từ chối thì ném lỗi để thẻ hoàn tác + toast lý do. */
async function onMove(m: KanbanMove<TaskRow>): Promise<boolean> {
  if (!isColumn(m.to)) return false
  let why = ''
  if (needsReason(m.from as TaskRow['column'], m.to)) {
    pendingReturn.value = m.card
    reason.value = ''
    const r = await returnGate.ask()
    if (r === null) return false
    why = r
  }
  await moveTask(m.card.name, m.to, why)
  toastOk('Đã chuyển việc')
  await load.reload()
  return true
}

function confirmReturn(): void {
  if (reason.value.trim() === '') {
    toastError('Trả lại việc bắt buộc nhập lý do.')
    return
  }
  returnGate.answer(reason.value.trim())
}

const columnOf = (t: TaskRow): string | null => t.column
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="my-tasks">
    <BasePageHeader eyebrow="Công việc" title="Việc của tôi" subtitle="Việc tôi làm, hỗ trợ, giao và theo dõi">
      <template #actions>
        <router-link class="bbtn" to="/vita/projects/recurring">Việc lặp lại</router-link>
        <router-link class="bbtn primary" to="/vita/projects/new">Tạo việc</router-link>
      </template>
    </BasePageHeader>
    <DigestPanel />
    <p v-if="strip" class="strip" data-testid="task-counters">
      <span>Đang mở <b>{{ strip.open }}</b></span><span>Quá hạn <b>{{ strip.overdue }}</b></span><span>Hôm nay <b>{{ strip.due_today }}</b></span>
      <span>Chờ tôi duyệt <b>{{ strip.waiting_my_review }}</b></span><span>Yêu cầu lùi hạn <b>{{ strip.deadline_requests }}</b></span><span>Có bình luận mới <b>{{ strip.tasks_with_new_comments }}</b></span>
    </p>
    <div class="btabs" role="tablist" aria-label="Vai của tôi">
      <button v-for="t in TABS" :key="t.key" type="button" role="tab" class="btab" :aria-selected="tab === t.key" :data-testid="`tab-${t.key}`" @click="tab = t.key">
        {{ t.label }} <span class="cnt">{{ counts?.[t.key] ?? 0 }}</span>
      </button>
    </div>
    <div class="filters">
      <label class="bfield grow">
        <span class="blabel">Tìm việc</span>
        <input v-model="q" type="search" placeholder="Tên việc, mã, người làm" />
      </label>
      <label class="bfield">
        <span class="blabel">Sắp xếp</span>
        <select v-model="sort"><option v-for="s in SORTS" :key="s.key" :value="s.key">{{ s.label }}</option></select>
      </label>
      <div class="bchips" role="group" aria-label="Cách xem">
        <button v-for="m in MODES" :key="m.key" type="button" class="bchip" :aria-pressed="mode === m.key" @click="mode = m.key">{{ m.label }}</button>
      </div>
      <div class="bchips" role="group" aria-label="Lọc phụ" data-testid="sub-filters">
        <button v-for="s in SUBS" :key="s.key" type="button" class="bchip" :aria-pressed="sub === s.key" :data-testid="`sub-${s.key}`" @click="sub = s.key">{{ s.label }} {{ subCount(s.key) }}</button>
      </div>
      <label class="bcheck"><input :id="`${uid}-hd`" v-model="hideDone" type="checkbox" /> Ẩn việc đã xong</label>
    </div>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <p v-if="load.loading.value && !load.data.value" class="bnote" aria-busy="true">Đang tải…</p>
    <div v-else-if="items.length === 0" class="bempty"><strong>Chưa có việc nào</strong>Thử đổi tab hoặc bộ lọc, hoặc tạo việc mới.</div>

    <template v-else-if="mode === 'list'">
      <div class="btable-wrap">
        <table class="btable" data-testid="task-table">
          <thead><tr><th>Việc</th><th>Vai</th><th>Người làm</th><th>Hạn</th><th>Trạng thái</th><th class="num">Checklist</th></tr></thead>
          <tbody>
            <tr v-for="t in items" :key="t.name" class="click" tabindex="0" @click="open(t)" @keydown.enter="open(t)">
              <td><strong>{{ t.title }}</strong><span v-if="t.need_support" class="flag"> · cần hỗ trợ</span><span v-if="t.has_extension_request" class="flag"> · xin lùi hạn</span></td>
              <td>{{ ROLE_LABEL[t.role] }}</td>
              <td>{{ t.assignee ?? '—' }}</td>
              <td><BaseStatusPill v-if="t.due_date" :label="formatDate(t.due_date)" :tone="groupTone(t.group)" /><span v-else>—</span></td>
              <td>{{ STATUS_LABEL[t.status] }}</td>
              <td class="num">{{ t.checklist_total > 0 ? `${t.checklist_done}/${t.checklist_total}` : '—' }}</td>
            </tr>
          </tbody>
        </table>
        <ul class="btable-cards">
          <li v-for="t in items" :key="t.name" @click="open(t)">
            <strong>{{ t.title }}</strong>
            <dl><dt>Vai</dt><dd>{{ ROLE_LABEL[t.role] }}</dd><dt>Hạn</dt><dd>{{ formatDate(t.due_date) }}</dd><dt>Trạng thái</dt><dd>{{ STATUS_LABEL[t.status] }}</dd></dl>
          </li>
        </ul>
      </div>
    </template>

    <template v-else-if="mode === 'group'">
      <section v-for="g in groupRows" :key="g.key" class="grp" :aria-label="g.label" :data-group="g.key">
        <h2><BaseStatusPill :label="`${g.label} (${g.rows.length})`" :tone="groupTone(g.key)" /></h2>
        <ul>
          <li v-for="t in g.rows" :key="t.name">
            <button type="button" class="rowbtn" @click="open(t)">
              <strong>{{ t.title }}</strong>
              <span class="muted">{{ ROLE_LABEL[t.role] }} · {{ t.assignee ?? 'chưa giao' }} · {{ formatDate(t.due_date) }}<template v-if="t.days_late > 0"> · trễ {{ t.days_late }} ngày</template></span>
            </button>
          </li>
        </ul>
      </section>
    </template>

    <BaseKanbanBoard v-else :columns="kanbanCols" :cards="items" :card-key="(t: TaskRow) => t.name" :column-of="columnOf" :can-drag="canDragTask" :on-move="onMove" label="Việc theo trạng thái" empty-text="Không có việc" @open="open">
      <template #card="{ card }">
        <strong>{{ card.title }}</strong>
        <span class="muted">{{ ROLE_LABEL[card.role] }} · {{ card.assignee ?? 'chưa giao' }}</span>
        <span v-if="card.due_date"><BaseStatusPill :label="`Hạn ${formatDate(card.due_date)}`" :tone="groupTone(card.group)" /></span>
        <span v-if="card.checklist_total > 0" class="muted">Checklist {{ card.checklist_done }}/{{ card.checklist_total }}</span>
      </template>
    </BaseKanbanBoard>

    <template v-if="returnGate.isOpen.value">
      <div class="bmodal-scrim" @click="returnGate.answer(null)" />
      <div class="bmodal" role="dialog" aria-modal="true" :aria-labelledby="`${uid}-rt`" @keydown.esc="returnGate.answer(null)">
        <h2 :id="`${uid}-rt`">Trả lại việc</h2>
        <div class="bmodal-body">
          <p>Việc "{{ pendingReturn?.title }}" sẽ về cột Đang làm. Nhập lý do để người làm biết cần sửa gì.</p>
          <label class="bfield"><span class="blabel">Lý do</span><textarea v-model="reason" rows="3" required /></label>
        </div>
        <div class="bmodal-foot">
          <button type="button" class="bbtn" @click="returnGate.answer(null)">Hủy</button>
          <button type="button" class="bbtn primary" @click="confirmReturn">Trả lại</button>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.strip { display: flex; flex-wrap: wrap; gap: var(--space-4) var(--space-16); margin: 0 0 var(--space-12); font-size: var(--font-size-13); color: var(--color-text-subtle); }
.strip b { color: var(--color-text-strong); font-variant-numeric: tabular-nums; }
.cnt { font-variant-numeric: tabular-nums; color: var(--color-text-muted); }
.filters { display: flex; flex-wrap: wrap; gap: var(--space-12); align-items: flex-end; margin-bottom: var(--space-12); }
.filters .grow { flex: 1 1 220px; }
.muted { color: var(--color-text-muted); font-size: var(--font-size-12); }
.flag { color: var(--color-semantic-warning-text); font-size: var(--font-size-12); }
.grp { margin-bottom: var(--space-16); }
.grp h2 { margin: 0 0 var(--space-8); font-size: var(--font-size-14); }
.grp ul { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--color-border-subtle); }
.grp li { border-bottom: 1px solid var(--color-border-subtle); }
.rowbtn { width: 100%; display: flex; flex-direction: column; gap: var(--space-2); text-align: left; background: none; border: 0; font: inherit; padding: var(--space-10) var(--space-8); cursor: pointer; color: var(--color-text-body); }
.rowbtn:hover { background: var(--color-surface-hover); }
.rowbtn:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: -2px; }
@media (max-width: 768px) {
  .btable { display: none; }
  .btable-cards { display: block; }
}
</style>
