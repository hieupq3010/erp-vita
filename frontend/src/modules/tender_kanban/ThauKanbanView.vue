<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { loadBoard, moveTender } from './api'
import { SLA_LABEL, canDrag, canDropOn, columnOfCard, defaultStatus, deadlineTone, needsResult, statusChoices } from './logic'
import type { Board, BoardKind, BoardQuery, ColumnKey, KetQua, SlaBucket, TenderCard } from './types'

const KINDS: readonly { key: BoardKind; label: string }[] = [
  { key: 'tat_ca', label: 'Tất cả' },
  { key: 'dang_theo', label: 'Đang theo' },
  { key: 'cho_ket_qua', label: 'Chờ kết quả' },
  { key: 'cua_toi', label: 'Của tôi' },
]

const query = reactive<BoardQuery>({ kind: 'dang_theo', search: '', hospital: '', sla: '', owner: '' })
const board = ref<Board | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref(false)
const dragged = ref<TenderCard | null>(null)
const pending = ref<{ card: TenderCard; column: ColumnKey } | null>(null)
const ketQua = ref<KetQua>('thang')
const trangThai = ref('')

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_tender_kanban', 'write'))
const choices = computed(() => statusChoices(ketQua.value))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    board.value = await loadBoard(query)
  } catch (e) {
    forbidden.value = isForbidden(e)
    error.value = forbidden.value ? 'Bạn không có quyền xem kanban gói thầu.' : describeError(e, 'Thao tác thất bại, thử lại sau.')
  } finally {
    loading.value = false
  }
}

async function commit(card: TenderCard, column: ColumnKey, kq: KetQua | '', status: string): Promise<void> {
  try {
    await moveTender(card.name, column, kq, status)
    await load()
  } catch (e) {
    error.value = describeError(e, 'Thao tác thất bại, thử lại sau.')
  }
}

function drop(column: ColumnKey): void {
  const card = dragged.value
  dragged.value = null
  if (!card || !canDropOn(card, column, canWrite.value)) return
  if (needsResult(column)) {
    ketQua.value = 'thang'
    trangThai.value = defaultStatus('thang')
    pending.value = { card, column }
    return
  }
  void commit(card, column, '', '')
}

function pickMove(card: TenderCard, e: Event): void {
  const col = (e.target as HTMLSelectElement).value as ColumnKey | ''
  if (col === '') return
  dragged.value = card
  drop(col)
}

function confirmResult(): void {
  const p = pending.value
  pending.value = null
  if (p) void commit(p.card, p.column, ketQua.value, trangThai.value)
}

function onKetQua(): void {
  trangThai.value = defaultStatus(ketQua.value)
}

onMounted(() => void load())
</script>

<template>
  <section class="kanban" aria-labelledby="tk-h">
    <header class="page-head">
      <h1 id="tk-h">Kanban gói thầu</h1>
    </header>

    <form class="filters" @submit.prevent="load">
      <div class="seg" role="group" aria-label="Bộ lọc nhanh">
        <button v-for="k in KINDS" :key="k.key" type="button" class="chip" :aria-pressed="query.kind === k.key" @click="((query.kind = k.key), load())">{{ k.label }}</button>
      </div>
      <label><span class="hint">Tìm kiếm</span><input v-model="query.search" type="search" /></label>
      <label><span class="hint">Bệnh viện</span><input v-model="query.hospital" type="text" /></label>
      <label><span class="hint">Phụ trách</span><input v-model="query.owner" type="text" /></label>
      <label>
        <span class="hint">SLA hạn đóng thầu</span>
        <select v-model="query.sla" @change="load">
          <option value="">Tất cả</option>
          <option v-for="(label, k) in SLA_LABEL" :key="k" :value="k as SlaBucket">{{ label }}</option>
        </select>
      </label>
      <button type="submit" class="btn">Lọc</button>
    </form>

    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <div v-else-if="board" class="lanes" data-testid="tender-board">
      <section v-for="col in board.columns" :key="col.key" class="lane" :data-color="col.color" :aria-label="col.label" @dragover.prevent @drop="drop(col.key)">
        <header class="lane-head">
          <h2>{{ col.label }}</h2>
          <span class="hint">{{ col.cards.length }}</span>
        </header>
        <article v-for="c in col.cards" :key="c.name" class="card" :draggable="canDrag(c, canWrite)" @dragstart="dragged = c">
          <strong>{{ c.tender_name }}</strong>
          <span class="hint">{{ c.customer }}<template v-if="c.notice_no"> · {{ c.notice_no }}</template></span>
          <span v-if="c.deadline.kind !== 'none' && c.deadline.kind !== 'hidden'" class="deadline" :data-tone="deadlineTone(c.deadline.kind)">
            {{ c.deadline.text }}<span v-if="c.bid_close" class="sr-only"> (hạn đóng {{ formatDate(c.bid_close) }})</span>
          </span>
          <span v-if="c.bid_value !== null" class="hint">{{ formatVnd(c.bid_value) }}</span>
          <span v-else-if="c.restricted" class="hint">Chỉ xem rút gọn</span>
          <label v-if="canDrag(c, canWrite)" class="move">
            <span class="sr-only">Chuyển {{ c.tender_name }} tới cột</span>
            <select @change="pickMove(c, $event)">
              <option value="">Chuyển tới…</option>
              <template v-for="t in board.columns" :key="t.key">
                <option v-if="canDropOn(c, t.key, canWrite) && t.key !== columnOfCard(c)" :value="t.key">{{ t.label }}</option>
              </template>
            </select>
          </label>
        </article>
      </section>
    </div>

    <div v-if="pending" class="dialog" role="dialog" aria-modal="true" aria-labelledby="kq-h">
      <form class="panel" @submit.prevent="confirmResult">
        <h2 id="kq-h">Kết quả gói thầu</h2>
        <fieldset>
          <legend class="hint">Kết quả</legend>
          <label><input v-model="ketQua" type="radio" value="thang" @change="onKetQua" /> Thắng</label>
          <label><input v-model="ketQua" type="radio" value="thua" @change="onKetQua" /> Thua</label>
        </fieldset>
        <label>
          <span class="hint">Trạng thái</span>
          <select v-model="trangThai">
            <option v-for="s in choices" :key="s" :value="s">{{ s }}</option>
          </select>
        </label>
        <div class="form-actions">
          <button type="button" class="btn" @click="pending = null">Hủy</button>
          <button type="submit" class="btn primary">Xác nhận</button>
        </div>
      </form>
    </div>
  </section>
</template>

<style scoped>
.filters { display: flex; flex-wrap: wrap; gap: var(--space-12); align-items: flex-end; margin-bottom: var(--space-12); }
.seg { display: inline-flex; gap: var(--space-4); }
.lanes { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(240px, 1fr); gap: var(--space-12); overflow-x: auto; padding-bottom: var(--space-8); }
.lane { background: var(--color-surface-muted); border-radius: var(--radius-card); padding: var(--space-8); display: flex; flex-direction: column; gap: var(--space-8); min-height: 160px; }
.lane-head { display: flex; justify-content: space-between; align-items: baseline; }
.lane-head h2 { font-size: var(--font-size-13); font-weight: var(--font-weight-bold); margin: 0; }
.card { background: var(--color-surface-page); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-8); display: flex; flex-direction: column; gap: var(--space-4); }
.card[draggable='true'] { cursor: grab; }
.deadline[data-tone='late'] { color: var(--color-semantic-danger-text); }
.deadline[data-tone='warn'] { color: var(--color-semantic-warning); }
.deadline[data-tone='ok'] { color: var(--color-semantic-success-text); }
.dialog { position: fixed; inset: 0; background: var(--color-overlay-modal-backdrop); display: grid; place-items: center; z-index: 10; }
.dialog .panel { display: flex; flex-direction: column; gap: var(--space-12); min-width: 280px; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media (max-width: 768px) {
  .lanes { grid-auto-flow: row; grid-auto-columns: auto; }
}
</style>
