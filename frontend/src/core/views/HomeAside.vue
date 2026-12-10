<script setup lang="ts">
import { computed, ref } from 'vue'
import { formatDate } from '../format'
import { formatVnd } from '../money'
import type { AccountProfile, HomeBlock } from '../shellApi'
import TabList from '../components/TabList.vue'
import BaseAvatar from '../../design-system/BaseAvatar.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import type { IconName } from '../../design-system/iconRegistry'
import type { ShellNotice } from '../../design-system/shellTypes'
import type { HomeBlockItem, QueueRow } from './homeTypes'

const props = defineProps<{
  user: string
  profile: AccountProfile | null
  positions: readonly string[]
  permissions: Readonly<Record<string, readonly string[]>>
  canQueue: boolean
  queue: readonly QueueRow[]
  queueError: string | null
  loadingQueue: boolean
  blocks: readonly HomeBlock[]
  notices: readonly ShellNotice[]
}>()
const emit = defineEmits<{ openApproval: [row: QueueRow]; openTask: [item: HomeBlockItem]; openNotice: [n: ShellNotice] }>()

const QUEUE_SHOWN = 6
const NOTICE_SHOWN = 5
const tab = ref('approve')

const name = computed(() => props.profile?.full_name?.trim() || props.user)
const title = computed(() => {
  const d = props.profile?.designation?.trim()
  return d || props.positions.join(', ') || 'Chưa gán vị trí'
})
const dept = computed(() => props.profile?.department?.trim() ?? '')

// Phạm vi quyền: suy từ ma trận server trả trong bootstrap (số module được phép + các quyền đặc biệt).
const CAPS: ReadonlyArray<{ action: string; label: string; icon: IconName }> = [
  { action: 'approve', label: 'Duyệt phiếu', icon: 'approve' },
  { action: 'export', label: 'Xuất dữ liệu', icon: 'exportExcel' },
  { action: 'view_cost_margin', label: 'Xem giá vốn', icon: 'money' },
  { action: 'override_price', label: 'Ghi đè giá', icon: 'tag' },
  { action: 'lock_unlock', label: 'Quản trị', icon: 'shield' },
]
const moduleCount = computed(() => Object.values(props.permissions).filter((a) => a.length > 0).length)
const caps = computed(() => CAPS.filter((c) => Object.values(props.permissions).some((a) => a.includes(c.action))))

const taskCount = computed(() => props.blocks.reduce((n, b) => n + b.count, 0))
const tabs = computed(() => [
  ...(props.canQueue ? [{ id: 'approve', label: `Cần tôi duyệt${props.queue.length > 0 ? ` (${props.queue.length})` : ''}` }] : []),
  { id: 'today', label: `Việc hôm nay${taskCount.value > 0 ? ` (${taskCount.value})` : ''}` },
])
const activeTab = computed(() => (tabs.value.some((t) => t.id === tab.value) ? tab.value : (tabs.value[0]?.id ?? 'today')))

function overdue(row: QueueRow): boolean {
  const t = row.sla_deadline ? Date.parse(row.sla_deadline.replace(' ', 'T')) : Number.NaN
  return Number.isFinite(t) && t < Date.now()
}
</script>

<template>
  <aside class="ha" aria-label="Hồ sơ và việc cần xử lý" data-testid="home-aside">
    <section class="ha-card ha-profile" aria-label="Hồ sơ nhanh" data-testid="home-profile">
      <div class="ha-who">
        <BaseAvatar :name="name" :size="44" :src="profile?.avatar || undefined" />
        <div class="ha-id">
          <strong>{{ name }}</strong>
          <span>{{ title }}<template v-if="dept"> · {{ dept }}</template></span>
        </div>
        <router-link to="/vita/account" class="ha-ico-btn" aria-label="Mở tài khoản của tôi"><BaseIcon name="settings" :size="18" /></router-link>
      </div>
      <p class="ha-scope"><BaseIcon name="shield" :size="16" />Phạm vi quyền: {{ moduleCount }} module được phép</p>
      <ul v-if="caps.length > 0" class="ha-caps">
        <li v-for="c in caps" :key="c.action"><BaseIcon :name="c.icon" :size="16" />{{ c.label }}</li>
      </ul>
    </section>

    <section class="ha-card" aria-label="Việc cần xử lý" data-testid="home-tasks">
      <TabList v-model="tab" :tabs="tabs" label="Việc cần xử lý" />
      <div v-if="activeTab === 'approve'" class="ha-pane" role="tabpanel" aria-label="Cần tôi duyệt" data-testid="home-queue">
        <p v-if="queueError" class="state error" role="alert">{{ queueError }}</p>
        <p v-else-if="loadingQueue" class="hint">Đang tải…</p>
        <p v-else-if="queue.length === 0" class="hint" data-testid="home-queue-empty">Không có phiếu nào đang chờ bạn duyệt.</p>
        <ul v-else class="ha-list">
          <li v-for="r in queue.slice(0, QUEUE_SHOWN)" :key="r.name" data-testid="home-queue-row">
            <button type="button" class="ha-row" @click="emit('openApproval', r)">
              <span class="ha-row-ico"><BaseIcon name="clipboardCheck" :size="18" /></span>
              <span class="ha-row-txt">
                <strong>{{ r.ref_name || r.name }}</strong>
                <small>{{ r.ref_doctype }} · {{ formatVnd(r.amount === undefined || r.amount === null ? null : String(r.amount)) }}</small>
                <small :class="{ late: overdue(r) }">Hạn SLA {{ formatDate(r.sla_deadline, true) }}</small>
              </span>
              <BaseIcon name="chevron" :size="16" />
            </button>
          </li>
        </ul>
        <router-link v-if="queue.length > QUEUE_SHOWN" to="/vita/approvals" class="ha-more">Xem tất cả {{ queue.length }} phiếu</router-link>
      </div>
      <div v-else class="ha-pane" role="tabpanel" aria-label="Việc hôm nay" data-testid="home-blocks">
        <p v-if="blocks.length === 0" class="hint" data-testid="home-today-empty">Hôm nay không có việc nào cần chú ý.</p>
        <section v-for="b in blocks" :key="b.id" class="ha-block">
          <router-link :to="b.route" class="ha-block-head"><strong>{{ b.title }}</strong><span class="ha-count">{{ b.count }}</span><span v-if="b.alert" class="ha-late">{{ b.alert }} quá hạn</span></router-link>
          <ul class="ha-list">
            <li v-for="it in b.items" :key="it.route + it.label">
              <button type="button" class="ha-row" @click="emit('openTask', it)">
                <span class="ha-row-ico"><BaseIcon name="tasks" :size="18" /></span>
                <span class="ha-row-txt"><strong>{{ it.label }}</strong><small>{{ it.sub }}</small></span>
                <BaseIcon name="chevron" :size="16" />
              </button>
            </li>
          </ul>
        </section>
      </div>
    </section>

    <section class="ha-card" aria-label="Thông báo gần nhất" data-testid="home-notices">
      <h2 class="ha-h"><BaseIcon name="bell" :size="18" />Thông báo gần nhất</h2>
      <p v-if="notices.length === 0" class="hint">Không có thông báo mới.</p>
      <ul v-else class="ha-list">
        <li v-for="n in notices.slice(0, NOTICE_SHOWN)" :key="n.id">
          <router-link :to="n.route" class="ha-row" @click="emit('openNotice', n)">
            <span class="ha-row-ico"><BaseIcon name="bell" :size="18" /></span>
            <span class="ha-row-txt"><strong>{{ n.text }}</strong></span>
          </router-link>
        </li>
      </ul>
    </section>
  </aside>
</template>

<style scoped>
.ha { display: flex; flex-direction: column; gap: var(--space-12); min-width: 0; }
.ha-card { background: var(--v-bg-page); border: 1px solid var(--v-line); border-radius: 12px; padding: var(--space-16); min-width: 0; }
.ha-who { display: flex; align-items: center; gap: var(--space-12); }
.ha-id { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.ha-id strong { font-size: var(--font-size-15); font-weight: var(--font-weight-medium); color: var(--color-text-strong); overflow-wrap: anywhere; }
.ha-id span { font-size: var(--font-size-12); color: var(--color-text-muted); overflow-wrap: anywhere; }
.ha-ico-btn { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border-radius: var(--radius-button); color: var(--color-text-tertiary); transition: background var(--duration-fast) ease; }
.ha-ico-btn:hover { background: var(--color-surface-hover); }
.ha-ico-btn:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 1px; }
.ha-scope { display: flex; align-items: center; gap: var(--space-6); margin: var(--space-12) 0 0; font-size: var(--font-size-12); color: var(--color-text-tertiary); }
.ha-caps { list-style: none; margin: var(--space-8) 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--space-6); }
.ha-caps li { display: inline-flex; align-items: center; gap: var(--space-4); height: 26px; padding: 0 var(--space-8); border-radius: var(--radius-tag); background: var(--color-surface-field); color: var(--color-text-secondary); font-size: var(--font-size-12); }
.ha-pane { padding-top: var(--space-8); }
.ha-h { display: flex; align-items: center; gap: var(--space-8); margin: 0 0 var(--space-8); font-size: var(--font-size-14); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.ha-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.ha-row { display: flex; align-items: center; gap: var(--space-10); width: 100%; padding: var(--space-8) var(--space-6); border: 0; border-radius: 8px; background: none; font: inherit; text-align: left; color: var(--color-text-secondary); text-decoration: none; cursor: pointer; transition: background var(--duration-fast) ease; }
.ha-row:hover { background: var(--color-surface-hover); }
.ha-row:focus-visible { outline: 2px solid var(--v-focus); outline-offset: -2px; }
.ha-row > svg:last-child { color: var(--color-text-faint); flex: none; }
.ha-row-ico { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border-radius: 8px; background: var(--color-brand-primary-tint10); color: var(--color-brand-primary-strong); }
.ha-row-txt { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.ha-row-txt strong { font-size: var(--font-size-13); font-weight: var(--font-weight-medium); color: var(--color-text-strong); overflow-wrap: anywhere; }
.ha-row-txt small { font-size: var(--font-size-12); color: var(--color-text-muted); }
.ha-row-txt small.late { color: var(--color-semantic-danger-text); }
.ha-more { display: inline-block; margin-top: var(--space-8); font-size: var(--font-size-13); }
.ha-block + .ha-block { margin-top: var(--space-8); }
.ha-block-head { display: flex; align-items: center; gap: var(--space-8); padding: var(--space-4) var(--space-6); font-size: var(--font-size-13); color: var(--color-text-strong); text-decoration: none; }
.ha-count { min-width: 20px; padding: 0 var(--space-6); border-radius: 10px; background: var(--color-surface-chip); font-size: var(--font-size-12); text-align: center; font-variant-numeric: tabular-nums; }
.ha-late { margin-left: auto; font-size: var(--font-size-12); color: var(--color-semantic-danger-text); }

@media (max-width: 1100px) {
  .ha { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; }
  .ha-profile { grid-column: 1 / -1; }
}
@media (max-width: 640px) {
  .ha { grid-template-columns: minmax(0, 1fr); }
  .ha-row { min-height: 44px; }
}
@media (prefers-reduced-motion: reduce) { .ha-row, .ha-ico-btn { transition: none; } }
</style>
