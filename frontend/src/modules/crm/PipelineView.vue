<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { convertLead, dealBoard, listLeads, moveDeal, setLeadStatus, simulateConvert } from './api'
import {
  LEAD_STATUSES,
  LEAD_STATUS_LABEL,
  PIPELINES,
  canDropDeal,
  canDropLead,
  columnTotal,
  groupLeads,
  needsLostReason,
  slaLabel,
  slaTone,
} from './logic'
import type { ConvertOptions, DealBoard, DealCard, LeadRow } from './types'

type Tab = 'lead' | 'deal'

const tab = ref<Tab>('deal')
const pipeline = ref<string>(PIPELINES[0])
const leads = ref<LeadRow[]>([])
const board = ref<DealBoard | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const dragging = ref<{ kind: Tab; name: string; from: string } | null>(null)

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_crm', 'write'))
const leadGroups = computed(() => groupLeads(leads.value))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    if (tab.value === 'lead') leads.value = await listLeads('tat_ca')
    else board.value = await dealBoard(pipeline.value)
  } catch (e) {
    error.value = isForbidden(e) ? 'Bạn không có quyền xem CRM.' : describeError(e, 'Thao tác thất bại, thử lại sau.')
  } finally {
    loading.value = false
  }
}

function startDrag(kind: Tab, name: string, from: string): void {
  dragging.value = { kind, name, from }
}

async function dropLead(to: string): Promise<void> {
  const d = dragging.value
  dragging.value = null
  if (!d || d.kind !== 'lead' || !canWrite.value || !canDropLead(d.from, to)) return
  await run(async () => {
    await setLeadStatus(d.name, to)
  })
}

async function dropDeal(card: DealCard | undefined, to: string): Promise<void> {
  const d = dragging.value
  dragging.value = null
  if (!d || d.kind !== 'deal' || !canWrite.value || !card || !canDropDeal(card, to)) return
  let reason = ''
  if (needsLostReason(to)) {
    reason = window.prompt('Lý do thua (bắt buộc):', '')?.trim() ?? ''
    if (reason === '') {
      notice.value = 'Chuyển sang Thua cần nhập lý do.'
      return
    }
  }
  await run(async () => {
    await moveDeal(card.name, to, reason)
  })
}

function cardOf(name: string): DealCard | undefined {
  return board.value?.columns.flatMap((c) => c.deals).find((x) => x.name === name)
}

async function convert(lead: LeadRow): Promise<void> {
  const opts: ConvertOptions = {
    with_deal: true,
    pipeline: pipeline.value,
    force_create: false,
    link_customer_id: '',
    want_quotation: false,
    want_contract: false,
  }
  await run(async () => {
    const sim = await simulateConvert(lead.name, opts)
    if (sim.status === 'ALREADY_CONVERTED') {
      notice.value = 'Lead này đã được chuyển đổi trước đó.'
      return
    }
    if (sim.status === 'DUPLICATES') {
      const ids = sim.duplicates.map((x) => x.party_id).join(', ')
      if (!window.confirm(`Có thể trùng khách: ${ids}. Vẫn tạo mới?`)) return
      opts.force_create = true
    }
    const res = await convertLead(lead.name, opts)
    notice.value = res.status === 'CREATE' ? `Đã chuyển đổi: khách ${res.customer ?? ''}, deal ${res.deal ?? ''}` : 'Đã chuyển đổi trước đó.'
  })
}

async function run(fn: () => Promise<void>): Promise<void> {
  error.value = null
  notice.value = null
  try {
    await fn()
    await load()
  } catch (e) {
    error.value = describeError(e, 'Thao tác thất bại, thử lại sau.')
  }
}

function setTab(t: Tab): void {
  tab.value = t
  void load()
}

onMounted(() => void load())
</script>

<template>
  <section class="crm" aria-labelledby="crm-h">
    <header class="page-head">
      <h1 id="crm-h">CRM</h1>
      <div class="head-actions" role="tablist" aria-label="Chế độ xem">
        <button type="button" role="tab" class="chip" :aria-selected="tab === 'deal'" :aria-pressed="tab === 'deal'" @click="setTab('deal')">Deal</button>
        <button type="button" role="tab" class="chip" :aria-selected="tab === 'lead'" :aria-pressed="tab === 'lead'" @click="setTab('lead')">Lead</button>
        <label v-if="tab === 'deal'" class="pipe-select">
          <span class="hint">Luồng</span>
          <select v-model="pipeline" @change="load">
            <option v-for="p in PIPELINES" :key="p" :value="p">{{ p }}</option>
          </select>
        </label>
      </div>
    </header>

    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <div v-else-if="tab === 'deal' && board" class="lanes" data-testid="deal-board">
      <section
        v-for="col in board.columns"
        :key="col.stage"
        class="lane"
        :aria-label="col.stage"
        @dragover.prevent
        @drop="dropDeal(cardOf(dragging?.name ?? ''), col.stage)"
      >
        <header class="lane-head">
          <h2>{{ col.stage }}</h2>
          <span class="hint">{{ col.probability }}% · {{ col.deals.length }} deal · {{ formatVnd(columnTotal(col)) }}</span>
        </header>
        <article
          v-for="d in col.deals"
          :key="d.name"
          class="card"
          :draggable="canWrite && d.status === 'Open'"
          @dragstart="startDrag('deal', d.name, col.stage)"
        >
          <strong>{{ d.title }}</strong>
          <span class="hint">{{ d.customer }} · {{ formatVnd(d.amount) }}</span>
          <span v-if="slaLabel(d)" class="sla" :data-tone="slaTone(d)">{{ slaLabel(d) }}</span>
          <label v-if="canWrite && d.reachable.length" class="move">
            <span class="sr-only">Chuyển {{ d.title }} tới bước</span>
            <select @change="(e) => { dragging = { kind: 'deal', name: d.name, from: col.stage }; void dropDeal(d, (e.target as HTMLSelectElement).value) }">
              <option value="">Chuyển tới…</option>
              <option v-for="s in d.reachable" :key="s" :value="s">{{ s }}</option>
            </select>
          </label>
        </article>
      </section>
    </div>

    <div v-else-if="tab === 'lead'" class="lanes" data-testid="lead-board">
      <section v-for="s in LEAD_STATUSES" :key="s" class="lane" :aria-label="LEAD_STATUS_LABEL[s] ?? s" @dragover.prevent @drop="dropLead(s)">
        <header class="lane-head">
          <h2>{{ LEAD_STATUS_LABEL[s] }}</h2>
          <span class="hint">{{ leadGroups[s]?.length ?? 0 }}</span>
        </header>
        <article
          v-for="l in leadGroups[s] ?? []"
          :key="l.name"
          class="card"
          :draggable="canWrite && s !== 'Converted'"
          @dragstart="startDrag('lead', l.name, s)"
        >
          <strong>{{ l.company_name || l.lead_name }}</strong>
          <span class="hint">{{ l.source || 'Chưa rõ nguồn' }} · {{ l.mobile_no }}</span>
          <span class="score" :data-band="l.band">Điểm {{ l.score }}</span>
          <button v-if="canWrite && s !== 'Converted'" type="button" class="btn" @click="convert(l)">Chuyển đổi</button>
        </article>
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
.sla[data-tone='late'] { color: var(--color-semantic-danger-text); }
.sla[data-tone='ok'] { color: var(--color-text-body); }
.score[data-band='HOT'] { color: var(--color-semantic-danger-text); }
.pipe-select { display: inline-flex; align-items: center; gap: var(--space-6); }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media (max-width: 768px) {
  .lanes { grid-auto-flow: row; grid-auto-columns: auto; }
}
</style>
