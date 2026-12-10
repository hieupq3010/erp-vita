<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { can } from '../access'
import { visibleApps } from '../apps'
import { callMethod, listDocs } from '../api'
import { describeError } from '../apiError'
import { methodPath } from '../docConfig'
import { fold, formatDate } from '../format'
import { buildKpiCards, KPI_DEFS } from '../kpi'
import { formatVnd } from '../money'
import { notices, openNotice } from '../notifications'
import { session } from '../session'
import { accountProfile, getPins, homeBlocks, setPins, type AccountProfile, type HomeAction, type HomeBlock } from '../shellApi'
import StatusBadge from '../components/StatusBadge.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { requestPalette } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import HomeAside from './HomeAside.vue'
import HomeToday from './HomeToday.vue'
import type { HomeBlockItem, QueueRow } from './homeTypes'

const bootstrap = computed(() => session.data)
const canQueue = computed(() => bootstrap.value !== null && can(bootstrap.value, 'mod_approvals', 'read'))
const canApprove = computed(() => bootstrap.value !== null && can(bootstrap.value, 'mod_approvals', 'approve'))
const cards = computed(() => (bootstrap.value ? buildKpiCards(KPI_DEFS, bootstrap.value, counts.value) : []))
const apps = computed(() => visibleApps(bootstrap.value).filter((a) => a.id !== 'home'))
const canary = computed(() => bootstrap.value?.canary ?? null)

const queue = ref<QueueRow[]>([])
const counts = ref<Record<string, number | null>>({})
const queueError = ref<string | null>(null)
const loadingQueue = ref(false)
const blocks = ref<HomeBlock[]>([])
const actions = ref<HomeAction[]>([])
const profile = ref<AccountProfile | null>(null)

async function load(): Promise<void> {
  const b = bootstrap.value
  if (!b) return
  queue.value = []
  queueError.value = null
  const next: Record<string, number | null> = {}
  const jobs: Promise<void>[] = []
  if (canQueue.value) {
    loadingQueue.value = true
    jobs.push(
      callMethod<{ items: QueueRow[] }>(methodPath('mod_approvals', 'endpoints.my_queue'))
        .then((r) => {
          queue.value = r.items
          next['approvals'] = r.items.length
        })
        .catch((e: unknown) => {
          queueError.value = describeError(e, 'Không tải được hàng đợi duyệt.')
          next['approvals'] = null
        })
        .finally(() => (loadingQueue.value = false)),
    )
  }
  for (const d of buildKpiCards(KPI_DEFS, b, {})) {
    const def = KPI_DEFS.find((x) => x.id === d.id)
    if (!def?.doctype) continue
    jobs.push(
      listDocs<Record<string, unknown>>(def.doctype, def.filters ?? {})
        .then((r) => void (next[d.id] = r.length))
        .catch(() => void (next[d.id] = null)),
    )
  }
  await Promise.all(jobs)
  counts.value = next
}
async function loadBlocks(): Promise<void> {
  try {
    const r = await homeBlocks()
    blocks.value = r.blocks
    actions.value = r.actions
  } catch {
    blocks.value = []
    actions.value = []
  }
}
async function loadProfile(): Promise<void> {
  try {
    profile.value = await accountProfile()
  } catch {
    profile.value = null
  }
}

// ---- lời chào
const displayName = computed(() => {
  const full = profile.value?.full_name?.trim() || bootstrap.value?.user || ''
  return full
})
const givenName = computed(() => {
  const parts = displayName.value.split(/\s+/).filter((p) => p !== '')
  const last = parts[parts.length - 1] ?? ''
  const word = last.includes('@') ? (last.split('@')[0] ?? last) : last
  return word.charAt(0).toLocaleUpperCase('vi-VN') + word.slice(1)
})
const greeting = computed(() => {
  const h = new Date().getHours()
  return h < 11 ? 'Chào buổi sáng' : h < 14 ? 'Chào buổi trưa' : h < 18 ? 'Chào buổi chiều' : 'Chào buổi tối'
})
const todayText = computed(() => new Intl.DateTimeFormat('vi-VN', { weekday: 'long', day: 'numeric', month: 'numeric', year: 'numeric' }).format(new Date()))

// ---- lưới ứng dụng: thẻ KPI gộp vào ô ứng dụng (cùng id), ghim, lọc nhanh
const ATTENTION = new Set(['approvals', 'purchase', 'sales', 'hrm'])
const kpiOf = (id: string) => cards.value.find((c) => c.id === id)
const badgeOf = (id: string): number => (ATTENTION.has(id) ? (counts.value[id] ?? 0) : 0)

const appSearch = ref('')
const category = ref('all')
const pinned = ref<string[]>([])
const categories = computed(() => [...new Set(apps.value.map((a) => a.category))])
const shownApps = computed(() => {
  const n = fold(appSearch.value.trim())
  const list = apps.value.filter((a) => {
    if (category.value === 'pinned' && !pinned.value.includes(a.id)) return false
    if (category.value !== 'all' && category.value !== 'pinned' && a.category !== category.value) return false
    return n === '' || fold(a.label).includes(n) || fold(a.desc).includes(n)
  })
  return [...list].sort((a, b) => Number(pinned.value.includes(b.id)) - Number(pinned.value.includes(a.id)))
})
watch(
  () => [category.value, pinned.value.length] as const,
  ([c, n]) => {
    if (c === 'pinned' && n === 0) category.value = 'all'
  },
)
async function togglePin(id: string): Promise<void> {
  const next = pinned.value.includes(id) ? pinned.value.filter((p) => p !== id) : [...pinned.value, id]
  try {
    pinned.value = (await setPins(next)).pinned
  } catch (e) {
    toastError(describeError(e, 'Không lưu được ghim.'))
  }
}
async function loadPins(): Promise<void> {
  try {
    pinned.value = (await getPins()).pinned
  } catch {
    pinned.value = []
  }
}

// ---- xử lý nhanh bằng bảng trượt: phiếu cần duyệt hoặc việc hôm nay
const selected = ref<{ kind: 'approval'; row: QueueRow } | { kind: 'task'; item: HomeBlockItem } | null>(null)
const reason = ref('')
const armed = ref(false)
const acting = ref(false)
let armTimer: ReturnType<typeof setTimeout> | undefined
onBeforeUnmount(() => clearTimeout(armTimer))

function openApproval(row: QueueRow): void {
  selected.value = { kind: 'approval', row }
  reason.value = ''
  armed.value = false
}
function openTask(item: HomeBlockItem): void {
  selected.value = { kind: 'task', item }
}
function closeDrawer(): void {
  selected.value = null
  armed.value = false
  clearTimeout(armTimer)
}
async function actOn(name: string, approve: boolean): Promise<void> {
  acting.value = true
  try {
    await callMethod(methodPath('mod_approvals', approve ? 'endpoints.approve' : 'endpoints.reject'), approve ? { name } : { name, reason: reason.value.trim() })
    toastOk(approve ? 'Đã duyệt phiếu' : 'Đã từ chối phiếu')
    closeDrawer()
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không xử lý được phiếu.'))
  } finally {
    acting.value = false
  }
}
function approveTwice(name: string): void {
  if (armed.value) {
    clearTimeout(armTimer)
    armed.value = false
    void actOn(name, true)
    return
  }
  armed.value = true
  clearTimeout(armTimer)
  armTimer = setTimeout(() => (armed.value = false), 4000)
}
const sel = computed(() => selected.value)

watch(
  bootstrap,
  () => {
    void load()
    void loadBlocks()
    void loadPins()
    void loadProfile()
  },
  { immediate: true },
)
</script>

<template>
  <section class="hm" aria-labelledby="home-title" data-testid="home">
    <div class="hm-main">
      <header class="hm-head">
        <div class="hm-hello">
          <h1 id="home-title">{{ greeting }}<template v-if="givenName">, {{ givenName }}</template></h1>
          <p>{{ todayText }}</p>
        </div>
        <button type="button" class="hm-search" data-testid="home-search" @click="requestPalette">
          <BaseIcon name="search" :size="18" />
          <span>Tìm ứng dụng, chứng từ, nhân sự…</span>
          <kbd>Ctrl K</kbd>
        </button>
      </header>

      <p v-if="canary && canary.percent < 100" class="notice" role="note" data-testid="canary-note">
        Hệ thống đang triển khai thử nghiệm ở mức {{ canary.percent }}%. {{ canary.in_canary ? 'Tài khoản của bạn nằm trong nhóm thử nghiệm.' : 'Tài khoản của bạn chưa nằm trong nhóm thử nghiệm.' }}
      </p>

      <HomeToday :blocks="blocks" :actions="actions" />

      <section class="hm-apps" aria-labelledby="apps-title">
        <div class="hm-apps-head">
          <h2 id="apps-title">Ứng dụng</h2>
          <label class="hm-filter">
            <span class="visually-hidden">Lọc ứng dụng</span>
            <BaseIcon name="filter" :size="16" />
            <input v-model="appSearch" type="search" placeholder="Lọc ứng dụng…" autocomplete="off" />
          </label>
        </div>
        <div v-if="apps.length > 1" class="hm-chips" role="group" aria-label="Lọc theo nhóm">
          <button type="button" class="hm-chip" :aria-pressed="category === 'all'" @click="category = 'all'">Tất cả</button>
          <button v-if="pinned.length > 0" type="button" class="hm-chip" :aria-pressed="category === 'pinned'" @click="category = 'pinned'"><BaseIcon name="star" :size="16" />Đã ghim</button>
          <button v-for="c in categories" :key="c" type="button" class="hm-chip" :aria-pressed="category === c" @click="category = c">{{ c }}</button>
        </div>

        <p v-if="cards.length === 0" class="hint hm-empty" data-testid="kpi-empty">Chưa có module nghiệp vụ nào được bật cho vị trí của bạn.</p>
        <ul class="hm-grid" data-testid="home-apps">
          <li v-for="a in shownApps" :key="a.id" class="hm-cell">
            <router-link :to="a.entry" class="hm-tile" :data-app="a.id" :data-kpi="kpiOf(a.id)?.id">
              <span class="hm-ico" :style="{ '--ico': `var(${a.color})` }">
                <BaseIcon :name="a.icon" :size="20" />
                <span v-if="badgeOf(a.id) > 0" class="hm-badge" :aria-label="`${badgeOf(a.id)} việc đang chờ`">{{ badgeOf(a.id) > 99 ? '99+' : badgeOf(a.id) }}</span>
              </span>
              <span class="hm-txt"><strong>{{ a.label }}</strong><small>{{ a.desc }}</small></span>
              <span v-if="kpiOf(a.id)" class="hm-stat"><b>{{ kpiOf(a.id)?.value }}</b> {{ kpiOf(a.id)?.label }}</span>
            </router-link>
            <button type="button" class="hm-pin" :class="{ on: pinned.includes(a.id) }" :aria-pressed="pinned.includes(a.id)" :aria-label="`${pinned.includes(a.id) ? 'Bỏ ghim' : 'Ghim'} ${a.label}`" @click="togglePin(a.id)">
              <BaseIcon name="star" :size="16" />
            </button>
          </li>
        </ul>
        <p v-if="shownApps.length === 0 && apps.length > 0" class="hint hm-empty">Không có ứng dụng khớp bộ lọc.</p>
      </section>
    </div>

    <HomeAside
      :user="bootstrap?.user ?? ''"
      :profile="profile"
      :positions="bootstrap?.position ?? []"
      :permissions="bootstrap?.permissions ?? {}"
      :can-queue="canQueue"
      :queue="queue"
      :queue-error="queueError"
      :loading-queue="loadingQueue"
      :blocks="blocks.filter((b) => b.count > 0).slice(0, 6)"
      :notices="notices.items"
      @open-approval="openApproval"
      @open-task="openTask"
      @open-notice="(n) => openNotice(n.id)"
    />

    <BaseSlideOverDrawer :open="sel !== null" :title="sel?.kind === 'approval' ? 'Phiếu chờ duyệt' : 'Việc hôm nay'" @close="closeDrawer">
      <template v-if="sel?.kind === 'approval'">
        <dl class="hm-dl" data-testid="home-drawer">
          <dt>Phiếu</dt><dd>{{ sel.row.name }}</dd>
          <dt>Chứng từ</dt><dd>{{ sel.row.ref_doctype }} {{ sel.row.ref_name }}</dd>
          <dt>Số tiền</dt><dd class="num">{{ formatVnd(sel.row.amount === undefined || sel.row.amount === null ? null : String(sel.row.amount)) }}</dd>
          <dt>Trạng thái</dt><dd><StatusBadge :status="String(sel.row.status ?? '')" /></dd>
          <dt>Hạn SLA</dt><dd>{{ formatDate(sel.row.sla_deadline, true) }}</dd>
        </dl>
        <router-link :to="`/vita/approvals/${encodeURIComponent(String(sel.row.name))}`" class="bbtn ghost" data-testid="home-drawer-open" @click="closeDrawer"><BaseIcon name="view" :size="16" />Mở chi tiết phiếu</router-link>
        <div v-if="canApprove" class="bfield full hm-reason"><label for="hm-reason">Lý do (bắt buộc khi từ chối)</label><textarea id="hm-reason" v-model="reason" rows="3" /></div>
        <p v-else class="hint">Vị trí của bạn không có quyền duyệt; chỉ xem được phiếu.</p>
      </template>
      <template v-else-if="sel?.kind === 'task'">
        <dl class="hm-dl" data-testid="home-drawer">
          <dt>Việc</dt><dd>{{ sel.item.label }}</dd>
          <dt>Chi tiết</dt><dd>{{ sel.item.sub }}</dd>
        </dl>
        <router-link :to="sel.item.route" class="bbtn primary" data-testid="home-drawer-open" @click="closeDrawer"><BaseIcon name="view" :size="16" />Mở để xử lý</router-link>
      </template>
      <template v-if="sel?.kind === 'approval' && canApprove" #footer>
        <button type="button" class="bbtn danger" :disabled="reason.trim().length < 3 || acting" data-testid="home-drawer-reject" @click="actOn(String(sel.row.name), false)"><BaseIcon name="reject" :size="16" />Từ chối</button>
        <button type="button" class="bbtn primary" :disabled="acting" :data-testid="`approve-${sel.row.name}`" @click="approveTwice(String(sel.row.name))"><BaseIcon name="approve" :size="16" />{{ armed ? 'Bấm lần nữa để duyệt' : 'Duyệt' }}</button>
      </template>
    </BaseSlideOverDrawer>
  </section>
</template>

<style scoped>
.hm { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: var(--space-24); align-items: start; max-width: 1360px; margin: 0 auto; }
.hm-main { min-width: 0; display: flex; flex-direction: column; gap: var(--space-20); }
.hm-head { display: flex; flex-direction: column; gap: var(--space-12); }
.hm-hello h1 { margin: 0; font-size: var(--font-size-24); line-height: 1.25; font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.hm-hello p { margin: var(--space-2) 0 0; font-size: var(--font-size-13); color: var(--color-text-muted); text-transform: capitalize; }
.hm-search { display: flex; align-items: center; gap: var(--space-10); width: 100%; max-width: 560px; height: 44px; padding: 0 var(--space-15); border: 1px solid var(--color-border-strong); border-radius: 10px; background: var(--v-bg-page); color: var(--color-text-muted); font: inherit; font-size: var(--font-size-14); text-align: left; cursor: pointer; transition: border-color var(--duration-fast) ease, box-shadow var(--duration-fast) ease; }
.hm-search:hover { border-color: var(--color-brand-primary); box-shadow: var(--shadow-level1-card); }
.hm-search:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 2px; }
.hm-search span { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hm-search kbd { font: inherit; font-size: var(--font-size-11); color: var(--color-text-subtle); border: 1px solid var(--color-border-strong); border-radius: 4px; padding: 1px var(--space-6); }

.hm-apps { display: flex; flex-direction: column; gap: var(--space-12); }
.hm-apps-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-12); flex-wrap: wrap; }
.hm-apps-head h2 { margin: 0; font-size: var(--font-size-16); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.hm-filter { position: relative; display: flex; align-items: center; }
.hm-filter svg { position: absolute; left: var(--space-10); color: var(--color-text-muted); pointer-events: none; }
.hm-filter input { height: 34px; width: 220px; max-width: 100%; padding: 0 var(--space-10) 0 var(--space-32); border: 1px solid transparent; border-radius: var(--radius-search); background: var(--color-surface-field); font: inherit; font-size: var(--font-size-13); }
.hm-filter input:focus { outline: none; border-color: var(--color-brand-primary); background: var(--v-bg-page); }
.hm-chips { display: flex; flex-wrap: wrap; gap: var(--space-6); }
.hm-chip { display: inline-flex; align-items: center; gap: var(--space-4); height: 30px; padding: 0 var(--space-12); border: 1px solid var(--color-border-medium); border-radius: var(--radius-tag); background: var(--v-bg-page); color: var(--color-text-secondary); font: inherit; font-size: var(--font-size-13); cursor: pointer; transition: background var(--duration-fast) ease, color var(--duration-fast) ease, border-color var(--duration-fast) ease; }
.hm-chip:hover { background: var(--color-surface-hover); }
.hm-chip[aria-pressed='true'] { background: var(--color-text-strong); border-color: var(--color-text-strong); color: var(--color-text-inverse); }
.hm-chip:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 2px; }
.hm-empty { padding: var(--space-8) 0; }

.hm-grid { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(236px, 1fr)); gap: var(--space-12); }
.hm-cell { position: relative; min-width: 0; }
.hm-tile { display: grid; grid-template-columns: 40px minmax(0, 1fr); column-gap: var(--space-12); row-gap: var(--space-8); align-items: center; height: 100%; padding: var(--space-15) var(--space-16); border: 1px solid var(--v-line); border-radius: 12px; background: var(--v-bg-page); color: var(--color-text-secondary); text-decoration: none; transition: transform var(--duration-fast) ease, box-shadow var(--duration-fast) ease, border-color var(--duration-fast) ease; }
.hm-tile:hover { transform: translateY(-2px); border-color: var(--color-border-medium); box-shadow: var(--shadow-level2-popover); }
.hm-tile:active { transform: translateY(0); }
.hm-tile:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 2px; }
.hm-ico { position: relative; grid-row: 1; width: 40px; height: 40px; border-radius: 12px; display: flex; align-items: center; justify-content: center; color: var(--color-text-inverse); background: var(--ico, var(--color-brand-primary)); }
.hm-badge { position: absolute; top: -6px; right: -6px; min-width: 18px; height: 18px; padding: 0 5px; border-radius: 9px; background: var(--color-semantic-danger); color: var(--color-text-inverse); border: 2px solid var(--v-bg-page); font-size: var(--font-size-10); font-weight: var(--font-weight-bold); line-height: 14px; text-align: center; box-sizing: content-box; }
.hm-txt { display: flex; flex-direction: column; min-width: 0; padding-right: var(--space-24); }
.hm-txt strong { font-size: var(--font-size-14); font-weight: var(--font-weight-medium); color: var(--color-text-strong); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hm-txt small { font-size: var(--font-size-12); color: var(--color-text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hm-stat { grid-column: 1 / -1; padding-top: var(--space-8); border-top: 1px solid var(--color-border-subtle); font-size: var(--font-size-12); color: var(--color-text-tertiary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hm-stat b { margin-right: var(--space-2); font-size: var(--font-size-14); font-weight: var(--font-weight-medium); color: var(--color-text-strong); font-variant-numeric: tabular-nums; }
.hm-pin { position: absolute; top: var(--space-8); right: var(--space-8); display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; border: 0; border-radius: var(--radius-button); background: none; color: var(--color-text-faint); cursor: pointer; opacity: 0; transition: opacity var(--duration-fast) ease, background var(--duration-fast) ease, color var(--duration-fast) ease; }
.hm-cell:hover .hm-pin, .hm-pin:focus-visible, .hm-pin.on { opacity: 1; }
.hm-pin:hover { background: var(--color-surface-hover); color: var(--color-text-tertiary); }
.hm-pin.on { color: var(--color-semantic-key); }
.hm-pin.on svg { fill: currentColor; }
.hm-pin:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 1px; }
@media (hover: none) { .hm-pin { opacity: 1; width: 36px; height: 36px; top: var(--space-4); right: var(--space-4); } }

.hm-dl { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: var(--space-8) var(--space-12); margin: 0 0 var(--space-16); font-size: var(--font-size-14); }
.hm-dl dt { color: var(--color-text-muted); }
.hm-dl dd { margin: 0; color: var(--color-text-strong); overflow-wrap: anywhere; }
.hm-dl .num { font-variant-numeric: tabular-nums; }
.hm-reason { margin-top: var(--space-16); }

@media (max-width: 1100px) {
  .hm { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 480px) {
  .hm-grid { grid-template-columns: minmax(0, 1fr); gap: var(--space-8); }
  .hm-filter, .hm-filter input { width: 100%; }
  .hm-apps-head { align-items: stretch; }
  .hm-apps-head h2 { flex: 1 1 100%; }
  .hm-hello h1 { font-size: var(--font-size-20); }
  .hm-chip { height: 36px; }
}
@media (prefers-reduced-motion: reduce) {
  .hm-tile, .hm-pin, .hm-search, .hm-chip { transition: none; }
  .hm-tile:hover { transform: none; }
}
</style>
