<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { can, visibleNav } from '../access'
import { callMethod, listDocs } from '../api'
import { describeError } from '../apiError'
import { methodPath } from '../docConfig'
import { fold, formatDate } from '../format'
import { getPins, homeBlocks, setPins, type HomeBlock } from '../shellApi'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { buildKpiCards, KPI_DEFS } from '../kpi'
import { formatVnd } from '../money'
import { NAV } from '../nav'
import { session } from '../session'
import StatusBadge from '../components/StatusBadge.vue'

type Row = Record<string, unknown>

const QUEUE_SHOWN = 5
const queue = ref<Row[]>([])
const counts = ref<Record<string, number | null>>({})
const queueError = ref<string | null>(null)
const loadingQueue = ref(false)

const bootstrap = computed(() => session.data)
const canQueue = computed(() => bootstrap.value !== null && can(bootstrap.value, 'mod_approvals', 'read'))
const cards = computed(() => (bootstrap.value ? buildKpiCards(KPI_DEFS, bootstrap.value, counts.value) : []))
const apps = computed(() => (bootstrap.value ? visibleNav(NAV, bootstrap.value).filter((i) => i.id !== 'home') : []))
const canary = computed(() => bootstrap.value?.canary ?? null)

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
      callMethod<{ items: Row[] }>(methodPath('mod_approvals', 'endpoints.my_queue'))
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
      listDocs<Row>(def.doctype, def.filters ?? {})
        .then((r) => void (next[d.id] = r.length))
        .catch(() => void (next[d.id] = null)),
    )
  }
  await Promise.all(jobs)
  counts.value = next
}

// ---- khối nghiệp vụ theo vị trí (server lọc theo module bật + scope)
const blocks = ref<HomeBlock[]>([])
async function loadBlocks(): Promise<void> {
  try {
    blocks.value = (await homeBlocks()).blocks
  } catch {
    blocks.value = []
  }
}

// ---- duyệt an toàn: bấm 2 lần để duyệt; từ chối qua bảng trượt có lý do
const armed = ref<string | null>(null)
const rejecting = ref<string | null>(null)
const rejectReason = ref('')
const acting = ref(false)
let armTimer: ReturnType<typeof setTimeout> | undefined

async function actOn(name: string, approve: boolean, reason = ''): Promise<void> {
  acting.value = true
  try {
    await callMethod(methodPath('mod_approvals', approve ? 'endpoints.approve' : 'endpoints.reject'), approve ? { name } : { name, reason })
    toastOk(approve ? 'Đã duyệt phiếu' : 'Đã từ chối phiếu')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không xử lý được phiếu.'))
  } finally {
    acting.value = false
  }
}
function approveTwice(name: string): void {
  if (armed.value === name) {
    clearTimeout(armTimer)
    armed.value = null
    void actOn(name, true)
    return
  }
  armed.value = name
  clearTimeout(armTimer)
  armTimer = setTimeout(() => (armed.value = null), 4000)
}
async function confirmReject(): Promise<void> {
  const n = rejecting.value
  if (n === null || rejectReason.value.trim().length < 3) return
  rejecting.value = null
  await actOn(n, false, rejectReason.value.trim())
}
const canApprove = computed(() => bootstrap.value !== null && can(bootstrap.value, 'mod_approvals', 'approve'))

// ---- trình khởi chạy: tìm ứng dụng + ghim
const appSearch = ref('')
const pinned = ref<string[]>([])
const shownApps = computed(() => {
  const n = fold(appSearch.value.trim())
  return apps.value.filter((a) => n === '' || fold(a.label).includes(n))
})
const pinnedApps = computed(() => pinned.value.map((id) => apps.value.find((a) => a.id === id)).filter((a): a is NonNullable<typeof a> => a !== undefined))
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

watch(
  bootstrap,
  () => {
    void load()
    void loadBlocks()
    void loadPins()
  },
  { immediate: true },
)
</script>

<template>
  <section aria-labelledby="home-title" data-testid="home">
    <div class="page-head"><h1 id="home-title">Tổng quan</h1></div>

    <p v-if="canary && canary.percent < 100" class="notice" role="note" data-testid="canary-note">
      Hệ thống đang triển khai thử nghiệm ở mức {{ canary.percent }}%. {{ canary.in_canary ? 'Tài khoản của bạn nằm trong nhóm thử nghiệm.' : 'Tài khoản của bạn chưa nằm trong nhóm thử nghiệm.' }}
    </p>

    <section v-if="canQueue" class="panel home-block" aria-labelledby="queue-title" data-testid="home-queue">
      <h2 id="queue-title">Chờ tôi duyệt</h2>
      <p v-if="queueError" class="state error" role="alert">{{ queueError }}</p>
      <p v-else-if="loadingQueue" class="hint">Đang tải…</p>
      <p v-else-if="queue.length === 0" class="hint" data-testid="home-queue-empty">Không có phiếu nào đang chờ bạn duyệt.</p>
      <ul v-else class="queue-list">
        <li v-for="r in queue.slice(0, QUEUE_SHOWN)" :key="String(r['name'])" data-testid="home-queue-row">
          <router-link :to="`/vita/approvals/${encodeURIComponent(String(r['name']))}`">{{ r['name'] }}</router-link>
          <span>{{ r['ref_name'] }}</span>
          <span class="num">{{ formatVnd(r['amount'] === undefined ? null : String(r['amount'])) }}</span>
          <StatusBadge :status="String(r['status'])" />
          <span class="hint">Hạn SLA {{ formatDate(r['sla_deadline'], true) }}</span>
          <span v-if="canApprove" class="bchips">
            <button type="button" class="bbtn primary" :disabled="acting" :data-testid="`approve-${r['name']}`" @click="approveTwice(String(r['name']))">{{ armed === String(r['name']) ? 'Bấm lần nữa để duyệt' : 'Duyệt' }}</button>
            <button type="button" class="bbtn" :disabled="acting" @click="((rejecting = String(r['name'])), (rejectReason = ''))">Từ chối</button>
          </span>
        </li>
      </ul>
      <router-link v-if="queue.length > QUEUE_SHOWN" to="/vita/approvals" class="hint">Xem tất cả {{ queue.length }} phiếu</router-link>
    </section>

    <section v-if="blocks.length > 0" class="home-block" aria-labelledby="blocks-title" data-testid="home-blocks">
      <h2 id="blocks-title">Việc cần chú ý</h2>
      <ul class="kpi-grid">
        <li v-for="b in blocks" :key="b.id">
          <div class="kpi-card">
            <router-link :to="b.route"><strong class="kpi-value">{{ b.count }}</strong> <span>{{ b.title }}</span></router-link>
            <span v-if="b.alert" class="hint" style="color: var(--color-semantic-danger-text)">{{ b.alert }} quá hạn</span>
            <ul style="list-style: none; margin: 0; padding: 0">
              <li v-for="it in b.items" :key="it.route + it.label"><router-link :to="it.route">{{ it.label }}</router-link> <span class="hint">{{ it.sub }}</span></li>
            </ul>
          </div>
        </li>
      </ul>
    </section>

    <section class="home-block" aria-labelledby="kpi-title">
      <h2 id="kpi-title">Chỉ số theo module</h2>
      <p v-if="cards.length === 0" class="hint" data-testid="kpi-empty">Chưa có module nghiệp vụ nào được bật cho vị trí của bạn.</p>
      <ul v-else class="kpi-grid" data-testid="kpi-grid">
        <li v-for="c in cards" :key="c.id">
          <router-link :to="c.route" class="kpi-card" :data-kpi="c.id">
            <strong class="kpi-value">{{ c.value }}</strong>
            <span>{{ c.label }}</span>
          </router-link>
        </li>
      </ul>
    </section>

    <section class="home-block" aria-labelledby="apps-title">
      <h2 id="apps-title">Ứng dụng</h2>
      <label class="bfield"><span class="visually-hidden">Tìm ứng dụng</span><input v-model="appSearch" type="search" placeholder="Tìm ứng dụng…" autocomplete="off" /></label>
      <template v-if="pinnedApps.length > 0 && appSearch === ''">
        <h3 class="blabel">Dùng nhiều</h3>
        <ul class="app-grid" data-testid="app-pinned">
          <li v-for="a in pinnedApps" :key="a.id"><router-link :to="a.route" class="app-tile">{{ a.label }}</router-link></li>
        </ul>
      </template>
      <ul class="app-grid" data-testid="app-switcher">
        <li v-for="a in shownApps" :key="a.id">
          <router-link :to="a.route" class="app-tile" :data-app="a.id">{{ a.label }}<span v-if="a.id === 'approvals' && counts['approvals']" class="btop-badge" style="position: static; margin-left: var(--space-6)">{{ counts['approvals'] }}</span></router-link>
          <button type="button" class="bchip" :aria-pressed="pinned.includes(a.id)" :aria-label="`${pinned.includes(a.id) ? 'Bỏ ghim' : 'Ghim'} ${a.label}`" @click="togglePin(a.id)">{{ pinned.includes(a.id) ? 'Đã ghim' : 'Ghim' }}</button>
        </li>
      </ul>
      <p v-if="shownApps.length === 0" class="hint">Không có ứng dụng khớp “{{ appSearch }}”.</p>
    </section>

    <BaseSlideOverDrawer :open="rejecting !== null" title="Từ chối phiếu" @close="rejecting = null">
      <p>Phiếu <strong>{{ rejecting }}</strong> sẽ bị từ chối. Lý do là bắt buộc và được ghi vào nhật ký.</p>
      <div class="bfield full"><label for="rj-reason">Lý do từ chối</label><textarea id="rj-reason" v-model="rejectReason" rows="3" /></div>
      <template #footer>
        <button type="button" class="bbtn" @click="rejecting = null">Hủy</button>
        <button type="button" class="bbtn danger" :disabled="rejectReason.trim().length < 3 || acting" @click="confirmReject">Từ chối phiếu</button>
      </template>
    </BaseSlideOverDrawer>
  </section>
</template>
