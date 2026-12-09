<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fold } from '../../core/format'
import { session } from '../../core/session'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { board as loadBoard, counters as loadCounters } from './api'
import { COLUMN_LABEL, progressTone } from './logic'
import {
  groupByDeadline, inRole, matchesSub, ROLE_LABEL, roleCounts, SORT_LABEL, sortItems, SUB_LABEL, subCounts,
  type RoleTab, type SortKey, type SubFilter, type ViewMode,
} from './myTasks'
import type { Counters, WorkItem } from './types'

const PREF = 'vita.work.prefs'
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_projects', 'create'))
const items = ref<WorkItem[]>([])
const counts = ref<Counters | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const q = ref('')
const role = ref<RoleTab>('do')
const sub = ref<SubFilter>('open')
const sort = ref<SortKey>('urgency')
const view = ref<ViewMode>('list')
const today = new Date()

try {
  const saved = JSON.parse(localStorage.getItem(PREF) ?? '{}') as Partial<{ role: RoleTab; sub: SubFilter; sort: SortKey; view: ViewMode }>
  role.value = saved.role ?? role.value
  sub.value = saved.sub ?? sub.value
  sort.value = saved.sort ?? sort.value
  view.value = saved.view ?? view.value
} catch {
  /* tùy chọn lưu hỏng: dùng mặc định */
}
watch([role, sub, sort, view], () => localStorage.setItem(PREF, JSON.stringify({ role: role.value, sub: sub.value, sort: sort.value, view: view.value })))

const me = computed(() => session.data?.user ?? '')
const roles = computed(() => roleCounts(items.value, me.value))
const inRoleItems = computed(() => items.value.filter((i) => inRole(i, role.value, me.value)))
const subs = computed(() => subCounts(inRoleItems.value, me.value, today))
const rows = computed(() => {
  const n = fold(q.value.trim())
  const list = inRoleItems.value.filter((i) => matchesSub(i, sub.value, me.value, today) && (n === '' || fold(`${i.title} ${i.assignee ?? ''}`).includes(n)))
  return sortItems(list, sort.value)
})
const groups = computed(() => groupByDeadline(rows.value, today))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [b, c] = await Promise.all([loadBoard(''), loadCounters()])
    items.value = b.items
    counts.value = c
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được danh sách việc.')
  } finally {
    loading.value = false
  }
}
onMounted(() => void load())
const tone = (i: WorkItem): 'success' | 'warning' | 'danger' | 'neutral' => (i.status === 'Completed' ? 'success' : i.overdue ? 'danger' : i.status === 'Pending Review' ? 'warning' : 'neutral')
const statusLabel = (i: WorkItem): string => (i.column ? COLUMN_LABEL[i.column] : 'Đã hủy')
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="work-page">
    <BasePageHeader eyebrow="Công việc" title="Việc của tôi" subtitle="Việc bạn làm, bạn giao và đang chờ bạn duyệt">
      <template #actions>
        <router-link v-if="canCreate" class="bbtn primary" to="/vita/projects/task/new">Tạo việc</router-link>
        <router-link class="bbtn" to="/vita/projects/board">Bảng Kanban</router-link>
        <router-link class="bbtn" to="/vita/projects/portfolio">Danh mục dự án</router-link>
      </template>
    </BasePageHeader>

    <p v-if="counts" class="wk-counters" data-testid="counters">
      Đang mở {{ counts.open }} · Quá hạn {{ counts.overdue }} · Hạn hôm nay {{ counts.due_today }} · Chờ tôi duyệt {{ counts.waiting_my_review }}
    </p>

    <div class="btabs" role="tablist" aria-label="Vai trò">
      <button v-for="(label, r) in ROLE_LABEL" :key="r" type="button" role="tab" class="btab" :aria-selected="role === r" @click="role = r">{{ label }} ({{ roles[r] }})</button>
    </div>

    <BaseFilterBar v-model:search="q" placeholder="Tìm tên việc hoặc người làm…">
      <div class="bchips" role="group" aria-label="Lọc nhanh">
        <button v-for="(label, k) in SUB_LABEL" :key="k" type="button" class="bchip" :aria-pressed="sub === k" @click="sub = k">{{ label }} {{ subs[k] }}</button>
      </div>
      <select v-model="sort" aria-label="Sắp xếp"><option v-for="(label, k) in SORT_LABEL" :key="k" :value="k">{{ label }}</option></select>
      <select v-model="view" aria-label="Cách xem"><option value="list">Danh sách</option><option value="deadline">Hạn chót</option></select>
    </BaseFilterBar>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading" aria-busy="true"><span v-for="n in 5" :key="n" class="bskel" style="height: 44px; margin-bottom: 8px" /></div>
    <div v-else-if="rows.length === 0" class="bempty"><strong>Không có việc</strong>Không có việc nào khớp bộ lọc hiện tại.</div>

    <template v-else>
      <ul v-if="view === 'list'" class="wk-list" data-testid="work-list">
        <li v-for="i in rows" :key="i.name" class="wk-row">
          <div class="wk-main">
            <router-link class="wk-title" :to="`/vita/projects/task/${i.name}`"><strong>{{ i.title }}</strong></router-link>
            <span class="sub">{{ i.assignee ?? 'Chưa gán' }}<template v-if="i.due_date"> · hạn {{ i.due_date }}</template></span>
          </div>
          <BaseStatusPill :label="i.overdue ? 'Quá hạn' : statusLabel(i)" :tone="tone(i)" />
          <span class="wk-bar" :data-tone="progressTone(i.progress)" role="progressbar" :aria-valuenow="i.progress" aria-valuemin="0" aria-valuemax="100" :aria-label="`Tiến độ ${i.progress}%`"><i :style="{ width: `${i.progress}%` }" /></span>
        </li>
      </ul>
      <div v-else class="wk-groups" data-testid="work-deadline">
        <section v-for="g in groups" :key="g.id" class="wk-group">
          <h2 :class="{ late: g.id === 'overdue' }">{{ g.label }} <span>{{ g.items.length }}</span></h2>
          <ul class="wk-list">
            <li v-for="i in g.items" :key="i.name" class="wk-row">
              <div class="wk-main"><router-link class="wk-title" :to="`/vita/projects/task/${i.name}`"><strong>{{ i.title }}</strong></router-link><span class="sub">{{ i.assignee ?? 'Chưa gán' }}<template v-if="i.due_date"> · hạn {{ i.due_date }}</template></span></div>
              <BaseStatusPill :label="statusLabel(i)" :tone="tone(i)" />
              <span class="wk-bar" :data-tone="progressTone(i.progress)" role="progressbar" :aria-valuenow="i.progress" aria-valuemin="0" aria-valuemax="100" :aria-label="`Tiến độ ${i.progress}%`"><i :style="{ width: `${i.progress}%` }" /></span>
            </li>
          </ul>
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.wk-counters { font-size: var(--font-size-13); color: var(--color-text-subtle); margin: 0 0 var(--space-8); }
.sub { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.wk-list { list-style: none; margin: 0; padding: 0; }
.wk-row { display: grid; grid-template-columns: minmax(0, 1fr) auto 120px; align-items: center; gap: var(--space-12); padding: var(--space-10) var(--space-8); border-bottom: 1px solid var(--color-border-subtle); }
.wk-title { color: inherit; text-decoration: none; }
.wk-title:hover strong { text-decoration: underline; }
.wk-main { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; overflow-wrap: anywhere; }
.wk-bar { display: block; height: var(--space-6); background: var(--color-border-subtle); border-radius: var(--radius-card); overflow: hidden; }
.wk-bar i { display: block; height: 100%; background: var(--color-brand-primary-strong); }
.wk-bar[data-tone='done'] i { background: var(--color-semantic-success-text); }
.wk-group h2 { font-size: var(--font-size-13); margin: var(--space-16) 0 var(--space-4); color: var(--color-text-strong); }
.wk-group h2 span { color: var(--color-text-subtle); font-weight: var(--font-weight-regular); }
.wk-group h2.late { color: var(--color-semantic-danger-text); }
@media (max-width: 768px) {
  .wk-row { grid-template-columns: minmax(0, 1fr) auto; }
  .wk-bar { grid-column: 1 / -1; }
}
</style>
