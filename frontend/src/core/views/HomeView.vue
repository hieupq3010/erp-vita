<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { can, visibleNav } from '../access'
import { callMethod, listDocs } from '../api'
import { describeError } from '../apiError'
import { methodPath } from '../docConfig'
import { formatDate } from '../format'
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

watch(bootstrap, () => void load(), { immediate: true })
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
        </li>
      </ul>
      <router-link v-if="queue.length > QUEUE_SHOWN" to="/vita/approvals" class="hint">Xem tất cả {{ queue.length }} phiếu</router-link>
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
      <ul class="app-grid" data-testid="app-switcher">
        <li v-for="a in apps" :key="a.id">
          <router-link :to="a.route" class="app-tile" :data-app="a.id">{{ a.label }}</router-link>
        </li>
      </ul>
    </section>
  </section>
</template>
