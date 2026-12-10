<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { runAction, useAsync } from '../../core/useAsync'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { loadBriefing, loadOverview, runOneTouch } from './hubApi'
import {
  ACTION_DONE,
  ACTION_LABEL,
  actionHint,
  compactVnd,
  countByGroup,
  daysText,
  filterQueue,
  formatPct,
  formatQty,
  LOT_STATE,
  QUEUE_GROUPS,
  SEVERITY,
} from './hubLogic'
import type { Briefing, QueueItem, WatchLot } from './hubTypes'

const router = useRouter()
const load = useAsync(loadOverview, 'Không tải được Control Tower.')
const o = computed(() => load.data.value)
const group = ref('all')
const queue = computed(() => (o.value === null ? [] : filterQueue(o.value.queue, group.value)))
const busyKey = ref<string | null>(null)

const copilotOpen = ref(true)
const briefing = ref<Briefing | null>(null)
const briefingBusy = ref(false)
const briefingError = ref<string | null>(null)

const LOT_COLS: TableColumn[] = [
  { key: 'lot', label: 'Lô' },
  { key: 'item_name', label: 'Mặt hàng' },
  { key: 'warehouse', label: 'Kho' },
  { key: 'on_hand', label: 'Tồn', align: 'right' },
  { key: 'expiry', label: 'Hạn dùng' },
  { key: 'state', label: 'Chuẩn Date' },
]
const lotKey = (l: WatchLot): string => `${l.lot}|${l.warehouse}`

async function act(item: QueueItem): Promise<void> {
  const a = item.action
  if (a === null || !a.allowed) return
  busyKey.value = item.key
  const ok = await runAction(() => runOneTouch(a.key, a.method, a.params), toastError, 'Không thực hiện được thao tác.')
  busyKey.value = null
  if (ok) {
    toastOk(ACTION_DONE[a.key] ?? 'Đã thực hiện')
    await load.reload()
  }
}

async function summarize(): Promise<void> {
  briefingBusy.value = true
  briefingError.value = null
  await runAction(async () => (briefing.value = await loadBriefing()), (m) => (briefingError.value = m), 'Không tạo được bản tóm tắt.')
  briefingBusy.value = false
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage wide dash" data-testid="tender-dashboard">
    <BasePageHeader eyebrow="Thầu và MOQ" title="Tháp điều khiển thầu" :subtitle="o ? `Cập nhật theo ngày máy chủ ${formatDate(o.server_today)}` : ''">
      <template #actions>
        <router-link class="bbtn" to="/vita/tender/contracts"><BaseIcon name="gavel" :size="16" />Hợp đồng thầu</router-link>
        <router-link class="bbtn" to="/vita/tender/replenishment"><BaseIcon name="scale" :size="16" />Bổ sung hàng</router-link>
        <router-link class="bbtn" to="/vita/tender/moq-pooling"><BaseIcon name="boxes" :size="16" />Gom hàng MOQ</router-link>
        <button v-if="o?.ai.module_on" type="button" class="bbtn" :aria-expanded="copilotOpen" aria-controls="copilot-panel" data-testid="copilot-toggle" @click="copilotOpen = !copilotOpen">
          <BaseIcon name="sparkles" :size="16" />AI Copilot
        </button>
        <button type="button" class="bbtn" :disabled="load.loading.value" @click="load.reload()"><BaseIcon name="refresh" :size="16" />Làm mới</button>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload()">Thử lại</button></p>
    <p v-if="load.loading.value && !o" class="bnote" aria-busy="true">Đang tải…</p>

    <div v-if="o" class="dash-grid" :class="{ 'with-ai': o.ai.module_on && copilotOpen }">
      <div class="dash-main">
        <div class="kpis" role="group" aria-label="Chỉ số điều hành">
          <router-link class="kpi" to="/vita/tender/contracts" data-testid="kpi-contract">
            <span class="kpi-label">Giá trị hợp đồng đang chạy</span>
            <strong class="kpi-value">{{ compactVnd(o.kpi.contract.total_value) }}</strong>
            <span class="kpi-sub">Đã gọi {{ compactVnd(o.kpi.contract.called_value) }} ({{ formatPct(o.kpi.contract.called_pct) }}), {{ o.kpi.contract.count }} hợp đồng</span>
            <span class="kpi-bar" role="img" :aria-label="`Đã gọi ${formatPct(o.kpi.contract.called_pct)} giá trị`"><i :style="{ width: `${Math.min(100, Number(o.kpi.contract.called_pct) || 0)}%` }" /></span>
          </router-link>
          <router-link class="kpi" :class="{ alert: o.kpi.call_offs.flagged > 0 }" to="/vita/tender/contracts" data-testid="kpi-calloffs">
            <span class="kpi-label">Đơn gọi hàng Đỏ / Thiếu hàng</span>
            <strong class="kpi-value">{{ o.kpi.call_offs.flagged }}</strong>
            <span class="kpi-sub">{{ o.kpi.call_offs.red }} Đỏ, {{ o.kpi.call_offs.shortage }} thiếu hàng, {{ o.kpi.call_offs.open }} đơn đang mở</span>
          </router-link>
          <router-link class="kpi" :class="{ alert: o.kpi.pools.urgent > 0 }" to="/vita/tender/moq-pooling" data-testid="kpi-pools">
            <span class="kpi-label">Rổ MOQ sắp tới hạn 72 giờ</span>
            <strong class="kpi-value">{{ o.kpi.pools.urgent }}</strong>
            <span class="kpi-sub">{{ o.kpi.pools.open }} rổ đang mở<template v-if="o.kpi.pools.hours_min !== null">, gần nhất còn {{ o.kpi.pools.hours_min }} giờ</template></span>
          </router-link>
          <a class="kpi" :class="{ alert: o.kpi.lots.soon > 0 }" href="#lot-watch" data-testid="kpi-lots">
            <span class="kpi-label">Lô sắp dưới chuẩn Date thầu</span>
            <strong class="kpi-value">{{ o.kpi.lots.soon }}</strong>
            <span class="kpi-sub">Trong {{ o.kpi.lots.horizon_days }} ngày tới, đã dưới chuẩn: {{ o.kpi.lots.below }}</span>
          </a>
        </div>

        <section aria-labelledby="queue-h">
          <div class="sec-head">
            <h2 id="queue-h">Việc cần xử lý <span class="count">{{ o.queue.length }}</span></h2>
            <div class="bchips" role="group" aria-label="Lọc theo loại việc">
              <button v-for="g in QUEUE_GROUPS" :key="g.key" type="button" class="bchip" :aria-pressed="group === g.key" @click="group = g.key">
                {{ g.label }} ({{ countByGroup(o.queue, g.key) }})
              </button>
            </div>
          </div>
          <p v-if="queue.length === 0" class="bempty" data-testid="queue-empty"><strong>Không có việc tồn đọng</strong>Nhóm này chưa có việc cần xử lý.</p>
          <ul v-else class="queue" data-testid="action-queue">
            <li v-for="q in queue" :key="q.key" class="q-row" :data-kind="q.kind" :data-severity="q.severity">
              <BaseStatusPill :label="SEVERITY[q.severity].label" :tone="SEVERITY[q.severity].tone" />
              <div class="q-body">
                <router-link class="q-title" :to="q.route">{{ q.title }}</router-link>
                <span class="q-detail">{{ q.detail }}</span>
                <span v-if="actionHint(q)" class="q-hint" data-testid="action-hint">{{ actionHint(q) }}</span>
              </div>
              <span class="q-due">{{ daysText(q.due_in_days) }}</span>
              <div class="q-act">
                <button
                  v-if="q.action"
                  type="button"
                  class="bbtn primary"
                  :disabled="!q.action.allowed || busyKey !== null"
                  :data-action="q.action.key"
                  :aria-label="`${ACTION_LABEL[q.action.key] ?? q.action.key}: ${q.title}`"
                  @click="act(q)"
                >
                  {{ busyKey === q.key ? 'Đang xử lý…' : (ACTION_LABEL[q.action.key] ?? q.action.key) }}
                </button>
                <button v-else type="button" class="bbtn" @click="router.push(q.route)">Mở</button>
              </div>
            </li>
          </ul>
        </section>

        <section id="lot-watch" aria-labelledby="lots-h">
          <div class="sec-head"><h2 id="lots-h">Lô theo dõi chuẩn Date thầu <span class="count">{{ o.lots.length }}</span></h2></div>
          <BaseDataTable :columns="LOT_COLS" :rows="o.lots" :row-key="lotKey" empty-title="Chưa có lô nào cần theo dõi" empty-text="Mọi lô còn đạt chuẩn Date của các thầu đang chạy.">
            <template #cell-item_name="{ row }">{{ row.item_name }}<span class="sub">{{ row.item }}</span></template>
            <template #cell-on_hand="{ row }">{{ formatQty(row.on_hand) }}</template>
            <template #cell-expiry="{ row }">{{ formatDate(row.expiry) }}<span class="sub">{{ daysText(row.days) }}</span></template>
            <template #cell-state="{ row }">
              <BaseStatusPill :label="LOT_STATE[row.state]?.label ?? row.state" :tone="LOT_STATE[row.state]?.tone ?? 'neutral'" />
              <span class="sub">Còn đạt chuẩn tới {{ formatDate(row.last_compliant) }}</span>
            </template>
          </BaseDataTable>
        </section>
      </div>

      <aside v-if="o.ai.module_on && copilotOpen" id="copilot-panel" class="copilot" aria-labelledby="copilot-h" data-testid="copilot-panel">
        <header>
          <h2 id="copilot-h"><BaseIcon name="sparkles" :size="16" />AI Copilot</h2>
          <button type="button" class="bbtn ghost" aria-label="Thu gọn AI Copilot" @click="copilotOpen = false"><BaseIcon name="close" :size="16" /></button>
        </header>
        <p v-if="!o.ai.available" class="bnote warn">{{ o.ai.reason }}</p>
        <template v-else>
          <p class="hint">Copilot chỉ tóm tắt số liệu đã có trên màn này, không tự thực hiện thao tác.</p>
          <button type="button" class="bbtn primary" :disabled="briefingBusy" data-testid="copilot-run" @click="summarize">{{ briefingBusy ? 'Đang tổng hợp…' : 'Tóm tắt tình hình hôm nay' }}</button>
          <p v-if="briefingError" class="bnote error" role="alert">{{ briefingError }}</p>
          <div v-if="briefing" class="brief" data-testid="copilot-result">
            <ul><li v-for="f in briefing.facts" :key="f">{{ f }}</li></ul>
            <p v-if="briefing.narrative">{{ briefing.narrative }}</p>
          </div>
        </template>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.dash.wide { max-width: 1440px; }
.dash-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-16); align-items: start; }
.dash-grid.with-ai { grid-template-columns: minmax(0, 1fr) 320px; }
.dash-main { display: grid; gap: var(--space-20); min-width: 0; }
.kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-12); margin: 0; }
.kpi { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-12) var(--space-16); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--v-bg-page); color: inherit; text-decoration: none; transition: transform var(--duration-fast) ease, border-color var(--duration-fast) ease; }
.kpi:hover { transform: translateY(-2px); border-color: var(--color-border-medium); }
.kpi:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: 2px; }
.kpi-label { font-size: var(--font-size-12); color: var(--color-text-subtle); text-transform: uppercase; }
.kpi-value { font-size: var(--font-size-24, 24px); font-weight: var(--font-weight-medium); color: var(--color-text-strong); font-variant-numeric: tabular-nums; }
.kpi.alert .kpi-value { color: var(--color-semantic-danger-text); }
.kpi-sub { font-size: var(--font-size-12); color: var(--color-text-muted); }
.kpi-bar { display: block; height: 6px; margin-top: var(--space-4); border-radius: var(--radius-button-pill); background: var(--color-surface-chip); overflow: hidden; }
.kpi-bar i { display: block; height: 100%; background: var(--color-brand-primary); }
.sec-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-8) var(--space-16); margin-bottom: var(--space-8); }
.sec-head h2 { margin: 0; font-size: var(--font-size-16); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.count { color: var(--color-text-subtle); font-weight: var(--font-weight-regular, 400); margin-left: var(--space-4); }
.queue { list-style: none; margin: 0; padding: 0; border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.q-row { display: grid; grid-template-columns: 76px minmax(0, 1fr) 112px auto; align-items: center; gap: var(--space-12); padding: var(--space-10) var(--space-12); border-bottom: 1px solid var(--color-border-subtle); }
.q-row:last-child { border-bottom: 0; }
.q-body { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; }
.q-title { color: var(--color-text-strong); font-weight: var(--font-weight-medium); font-size: var(--font-size-14); text-decoration: none; overflow-wrap: anywhere; }
.q-title:hover { text-decoration: underline; }
.q-detail { color: var(--color-text-muted); font-size: var(--font-size-12); overflow-wrap: anywhere; }
.q-hint { color: var(--color-semantic-danger-text); font-size: var(--font-size-12); }
.q-due { color: var(--color-text-tertiary); font-size: var(--font-size-12); text-align: right; font-variant-numeric: tabular-nums; }
.q-act { display: flex; justify-content: flex-end; }
.sub { display: block; font-size: var(--font-size-12); color: var(--color-text-muted); }
.copilot { position: sticky; top: var(--space-12); display: flex; flex-direction: column; gap: var(--space-12); padding: var(--space-16); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--color-surface-muted); }
.copilot header { display: flex; align-items: center; justify-content: space-between; }
.copilot h2 { display: inline-flex; align-items: center; gap: var(--space-6); margin: 0; font-size: var(--font-size-14); font-weight: var(--font-weight-medium); }
.copilot .hint { margin: 0; font-size: var(--font-size-12); color: var(--color-text-muted); }
.brief ul { margin: 0 0 var(--space-8); padding-left: var(--space-16); display: grid; gap: var(--space-4); font-size: var(--font-size-13); }
.brief p { margin: 0; font-size: var(--font-size-13); color: var(--color-text-body); }
@media (max-width: 1280px) {
  .dash-grid.with-ai { grid-template-columns: minmax(0, 1fr); }
  .copilot { position: static; }
  .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 768px) {
  .q-row { grid-template-columns: minmax(0, 1fr) auto; }
  .q-row > :first-child { grid-column: 1; }
  .q-due { grid-column: 2; grid-row: 1; }
  .q-body { grid-column: 1 / -1; }
  .q-act { grid-column: 1 / -1; justify-content: stretch; }
  .q-act .bbtn { width: 100%; }
}
@media (max-width: 480px) { .kpis { grid-template-columns: minmax(0, 1fr); } }
</style>
