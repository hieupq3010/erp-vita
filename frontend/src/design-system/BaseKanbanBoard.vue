<script setup lang="ts" generic="T extends object">
import Sortable from 'sortablejs'
import { computed, nextTick, onBeforeUnmount, onMounted, onUpdated, ref, shallowRef, useId, watch } from 'vue'
import { ApiError, describeError } from '../core/apiError'
import { EMPTY_LOCAL, adjacentColumn, applyMove, groupCards, revertMove, runMove, settleMove, type KanbanLocal, type KanbanMoveRecord } from './kanbanLogic'
import { toastError } from './toast'

/**
 * Bảng Kanban DUY NHẤT của Vita (kéo-thả bằng SortableJS, kiểu Base.vn): kéo trong cột, sang cột khác, vào cột rỗng; chuột + cảm ứng.
 * Lưu: optimistic UI. Thẻ nhảy sang cột đích ngay, rồi gọi `onMove` của trang (API thật). `onMove` ném lỗi (RBAC/guard
 * chuyển trạng thái bị server từ chối) hoặc trả `false` thì thẻ hoàn tác về đúng cột/vị trí cũ; lỗi hiện qua toast kèm lý do của server.
 * Trang nên `await` tải lại dữ liệu trước khi resolve để `cards` đã phản ánh cột mới. Thứ tự trong cột chỉ nhớ trong phiên.
 * Bàn phím: Tab tới thẻ, Enter mở, Alt+mũi tên trái/phải chuyển cột; ô "Chuyển tới…" là đường thay thế cho trình đọc màn hình.
 */
export interface KanbanColumn {
  readonly key: string
  readonly label: string
  /** Dòng phụ dưới tên cột (ví dụ xác suất, tổng tiền). */
  readonly hint?: string
}

export interface KanbanMove<I> {
  readonly card: I
  readonly from: string
  readonly to: string
  /** Vị trí thẻ trong cột đích sau khi thả (0 = đầu cột). */
  readonly index: number
}

const props = defineProps<{
  columns: readonly KanbanColumn[]
  cards: readonly T[]
  cardKey: (card: T) => string
  columnOf: (card: T) => string | null
  /** Thẻ này kéo được không. Mặc định: kéo được khi có `onMove`. Server vẫn kiểm lại. */
  canDrag?: (card: T) => boolean
  /** Cột đích có nhận thẻ này không (cột không nhận bị làm mờ, không thả vào được). */
  canDrop?: (card: T, to: string) => boolean
  /** Lưu việc chuyển cột. Ném lỗi hoặc trả `false` = hoàn tác. */
  onMove?: (move: KanbanMove<T>) => Promise<boolean | void> | boolean | void
  label?: string
  emptyText?: string
}>()
const emit = defineEmits<{ open: [card: T] }>()

const uid = useId()
const root = ref<HTMLElement | null>(null)
const local = shallowRef<KanbanLocal>(EMPTY_LOCAL)
const saving = shallowRef<ReadonlySet<string>>(new Set())
const dragging = ref(false)
const overCol = ref<string | null>(null)
const draggedKey = ref<string | null>(null)
const live = ref('')
const sortables = new Map<HTMLElement, Sortable>()
let lastDragEnd = 0

const columnKeys = computed(() => props.columns.map((c) => c.key))
const grouped = computed(() => groupCards(props.cards, props.cardKey, props.columnOf, columnKeys.value, local.value))
const byKey = computed(() => new Map(props.cards.map((c) => [props.cardKey(c), c] as const)))
const colLabel = (key: string): string => props.columns.find((c) => c.key === key)?.label ?? key

const canDragCard = (card: T): boolean => props.canDrag?.(card) ?? props.onMove !== undefined
const accepts = (card: T, to: string): boolean => props.canDrop?.(card, to) ?? true
const isLocked = (card: T): boolean => !canDragCard(card) || saving.value.has(props.cardKey(card))
const draggedCard = computed(() => (draggedKey.value === null ? undefined : byKey.value.get(draggedKey.value)))
const isBlocked = (col: string): boolean => {
  const c = draggedCard.value
  return dragging.value && c !== undefined && props.columnOf(c) !== col && !accepts(c, col)
}
function targets(card: T): KanbanColumn[] {
  const cur = currentColumn(card)
  return props.columns.filter((c) => c.key !== cur && accepts(card, c.key))
}
function currentColumn(card: T): string | null {
  return local.value.overrides[props.cardKey(card)] ?? props.columnOf(card)
}

// ---- DOM helpers: SortableJS đã dời nút DOM; ta đọc thứ tự rồi đặt lại như cũ để Vue render theo state.
const cardEl = (n: Element): n is HTMLElement => n instanceof HTMLElement && n.dataset['key'] !== undefined
const keysIn = (list: HTMLElement): string[] => Array.from(list.children).filter(cardEl).map((e) => e.dataset['key'] ?? '')
function placeAt(list: HTMLElement, el: HTMLElement, index: number): void {
  const others = Array.from(list.children).filter((e): e is HTMLElement => cardEl(e) && e !== el)
  const before = others[index]
  const last = others[others.length - 1]
  list.insertBefore(el, before ?? (last !== undefined ? last.nextSibling : list.lastChild))
}

function create(el: HTMLElement): Sortable {
  return Sortable.create(el, {
    group: {
      name: uid,
      pull: true,
      put: (to, _from, dragEl) => {
        const card = byKey.value.get(dragEl.dataset['key'] ?? '')
        return card !== undefined && accepts(card, (to.el as HTMLElement).dataset['list'] ?? '')
      },
    },
    draggable: '.bk-card',
    filter: '.is-locked',
    preventOnFilter: false,
    animation: 160,
    easing: 'cubic-bezier(0.2, 0, 0, 1)',
    ghostClass: 'is-ghost',
    chosenClass: 'is-chosen',
    dragClass: 'is-drag',
    delay: 140,
    delayOnTouchOnly: true,
    touchStartThreshold: 6,
    fallbackTolerance: 4,
    emptyInsertThreshold: 28,
    scroll: true,
    bubbleScroll: true,
    scrollSensitivity: 90,
    scrollSpeed: 16,
    onStart: (evt) => {
      draggedKey.value = evt.item.dataset['key'] ?? null
      dragging.value = true
    },
    onMove: (evt) => {
      overCol.value = (evt.to as HTMLElement).dataset['list'] ?? null
      return undefined
    },
    onEnd: (evt) => {
      dragging.value = false
      overCol.value = null
      draggedKey.value = null
      lastDragEnd = performance.now()
      const item = evt.item
      const key = item.dataset['key'] ?? ''
      const from = (evt.from as HTMLElement).dataset['list'] ?? ''
      const to = (evt.to as HTMLElement).dataset['list'] ?? ''
      const toOrder = keysIn(evt.to as HTMLElement)
      const fromOrder = evt.from === evt.to ? toOrder : keysIn(evt.from as HTMLElement)
      const fromIndex = evt.oldIndex ?? 0
      // trả DOM về như Vue mong đợi trước khi đổi state
      placeAt(evt.from as HTMLElement, item, fromIndex)
      if (key === '' || (from === to && fromIndex === (evt.newIndex ?? fromIndex))) return
      void commit({ key, from, to, fromIndex, toOrder, fromOrder })
    },
  })
}

function syncSortables(): void {
  for (const [el, s] of sortables) {
    if (el.isConnected) continue
    s.destroy()
    sortables.delete(el)
  }
  root.value?.querySelectorAll<HTMLElement>('[data-list]').forEach((el) => {
    if (!sortables.has(el)) sortables.set(el, create(el))
  })
}
onMounted(syncSortables)
onUpdated(syncSortables)
onBeforeUnmount(() => {
  sortables.forEach((s) => s.destroy())
  sortables.clear()
})

// Dữ liệu server mới về: bản optimistic không còn chờ lưu thì bỏ, server là nguồn chân lý.
watch(
  () => props.cards,
  () => {
    const keep = Object.fromEntries(Object.entries(local.value.overrides).filter(([k]) => saving.value.has(k)))
    if (Object.keys(keep).length !== Object.keys(local.value.overrides).length) local.value = { overrides: keep, order: local.value.order }
  },
)

function setSaving(key: string, on: boolean): void {
  const next = new Set(saving.value)
  if (on) next.add(key)
  else next.delete(key)
  saving.value = next
}

async function commit(rec: KanbanMoveRecord): Promise<void> {
  const card = byKey.value.get(rec.key)
  if (card === undefined) return
  local.value = applyMove(local.value, rec)
  if (rec.from === rec.to) return
  setSaving(rec.key, true)
  const outcome = await runMove(props.onMove, { card, from: rec.from, to: rec.to, index: rec.toOrder.indexOf(rec.key) })
  setSaving(rec.key, false)
  if (outcome.ok) {
    const fresh = byKey.value.get(rec.key)
    if (fresh === undefined || props.columnOf(fresh) === rec.to) local.value = settleMove(local.value, rec.key)
    live.value = `Đã chuyển thẻ sang cột ${colLabel(rec.to)}`
    return
  }
  local.value = revertMove(local.value, rec)
  const e = outcome.error
  if (e !== null) toastError(e instanceof ApiError ? describeError(e, '') : e instanceof Error && e.message !== '' ? e.message : 'Không chuyển được thẻ.')
  live.value = `Không chuyển được thẻ, đã đưa về cột ${colLabel(rec.from)}`
}

/** Chuyển bằng bàn phím/ô chọn: thẻ vào cuối cột đích. */
async function moveTo(card: T, to: string): Promise<void> {
  const key = props.cardKey(card)
  const from = currentColumn(card)
  if (from === null || from === to || saving.value.has(key) || !canDragCard(card) || !accepts(card, to)) return
  const fromKeys = (grouped.value[from] ?? []).map(props.cardKey)
  const rec: KanbanMoveRecord = {
    key,
    from,
    to,
    fromIndex: Math.max(0, fromKeys.indexOf(key)),
    fromOrder: fromKeys.filter((k) => k !== key),
    toOrder: [...(grouped.value[to] ?? []).map(props.cardKey), key],
  }
  await commit(rec)
  await nextTick()
  root.value?.querySelector<HTMLElement>(`[data-key="${CSS.escape(key)}"] .bk-body`)?.focus()
}

function onKey(card: T, e: KeyboardEvent): void {
  if (e.target !== e.currentTarget) return
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    emit('open', card)
    return
  }
  if (!e.altKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return
  e.preventDefault()
  const cur = currentColumn(card)
  if (cur === null) return
  const to = adjacentColumn(columnKeys.value, cur, e.key === 'ArrowLeft' ? -1 : 1, (k) => accepts(card, k))
  if (to !== null) void moveTo(card, to)
}
function onOpen(card: T): void {
  if (performance.now() - lastDragEnd < 300) return // thả chuột sau khi kéo không tính là bấm mở
  emit('open', card)
}
function onPick(card: T, e: Event): void {
  const sel = e.target as HTMLSelectElement
  const to = sel.value
  sel.value = ''
  if (to !== '') void moveTo(card, to)
}
</script>

<template>
  <div ref="root" class="bk" :class="{ 'is-dragging': dragging }" role="group" :aria-label="label ?? 'Bảng Kanban'" data-testid="kanban">
    <p :id="`${uid}-help`" class="visually-hidden">Enter để mở thẻ. Giữ Alt và bấm mũi tên trái hoặc phải để chuyển thẻ sang cột khác. Có thể kéo thả bằng chuột hoặc chạm giữ.</p>
    <p class="visually-hidden" role="status" aria-live="polite">{{ live }}</p>
    <section
      v-for="col in columns"
      :key="col.key"
      class="bk-col"
      :class="{ 'is-over': overCol === col.key && !isBlocked(col.key), 'is-blocked': isBlocked(col.key) }"
      :aria-label="col.label"
      :data-column="col.key"
    >
      <header class="bk-head">
        <h3>{{ col.label }}</h3>
        <span class="bk-count" :aria-label="`${grouped[col.key]?.length ?? 0} thẻ`">{{ grouped[col.key]?.length ?? 0 }}</span>
      </header>
      <p v-if="col.hint" class="bk-hint">{{ col.hint }}</p>
      <div class="bk-zone">
        <ul class="bk-list" :data-list="col.key">
          <li
            v-for="card in grouped[col.key] ?? []"
            :key="cardKey(card)"
            class="bk-card"
            :class="{ 'is-locked': isLocked(card), 'can-drag': !isLocked(card), 'is-saving': saving.has(cardKey(card)) }"
            :data-key="cardKey(card)"
            data-testid="kanban-card"
          >
            <div
              class="bk-body"
              role="button"
              tabindex="0"
              :aria-describedby="`${uid}-help`"
              :aria-keyshortcuts="canDragCard(card) ? 'Alt+ArrowLeft Alt+ArrowRight' : 'Enter'"
              :aria-busy="saving.has(cardKey(card))"
              @click="onOpen(card)"
              @keydown="onKey(card, $event)"
            >
              <slot name="card" :card="card" :column="col.key" />
            </div>
            <label v-if="!isLocked(card) && targets(card).length > 0" class="bk-move">
              <span class="visually-hidden">Chuyển thẻ tới cột</span>
              <select aria-label="Chuyển tới cột" @change="onPick(card, $event)">
                <option value="">Chuyển tới…</option>
                <option v-for="t in targets(card)" :key="t.key" :value="t.key">{{ t.label }}</option>
              </select>
            </label>
          </li>
        </ul>
        <p v-if="(grouped[col.key]?.length ?? 0) === 0" class="bk-empty">{{ emptyText ?? 'Không có thẻ' }}</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.bk {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(260px, 1fr);
  gap: var(--space-12);
  align-items: start;
  overflow-x: auto;
  overscroll-behavior-x: contain;
  padding-bottom: var(--space-8);
  scrollbar-gutter: stable;
}
.bk-col {
  background: var(--color-surface-muted);
  border: 1px solid transparent;
  border-radius: var(--radius-card);
  padding: var(--space-8);
  display: flex;
  flex-direction: column;
  gap: var(--space-8);
  min-width: 0;
  transition: border-color var(--duration-fast) ease, opacity var(--duration-fast) ease, background-color var(--duration-fast) ease;
}
.bk-col.is-over { border-color: var(--color-brand-primary-strong); background: var(--color-brand-primary-tint); }
.bk-col.is-blocked { opacity: 0.5; }
.bk-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-8); }
.bk-head h3 { margin: 0; font-size: var(--font-size-12); text-transform: uppercase; color: var(--color-text-subtle); overflow-wrap: anywhere; }
.bk-count { font-variant-numeric: tabular-nums; font-size: var(--font-size-12); color: var(--color-text-muted); }
.bk-hint { margin: 0; font-size: var(--font-size-12); color: var(--color-text-subtle); }
.bk-zone { position: relative; display: flex; flex-direction: column; }
.bk-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-8); min-height: 240px; flex: 1; }
.bk-empty { position: absolute; inset: 0; display: grid; place-items: center; margin: 0; pointer-events: none; font-size: var(--font-size-12); color: var(--color-text-subtle); }
.bk-card {
  background: var(--color-surface-page);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-card);
  transition: border-color var(--duration-fast) ease, box-shadow var(--duration-fast) ease, opacity var(--duration-fast) ease;
}
.bk-card:hover { border-color: var(--color-border-medium); }
.bk-card.can-drag { cursor: grab; }
.bk-card.is-saving { opacity: 0.6; cursor: progress; }
.bk-card.is-chosen { box-shadow: var(--shadow-level2-popover); cursor: grabbing; }
.bk-card.is-ghost { opacity: 0.35; border-style: dashed; border-color: var(--color-brand-primary-strong); background: var(--color-brand-primary-tint); }
.bk-card.is-drag { box-shadow: var(--shadow-level3-dropdown); opacity: 0.95; }
.is-dragging, .is-dragging * { cursor: grabbing; }
.bk-body { padding: var(--space-8); font-size: var(--font-size-13); color: var(--color-text-body); cursor: inherit; display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; overflow-wrap: anywhere; }
.bk-body:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: -2px; border-radius: var(--radius-card); }
.bk-move { display: block; padding: 0 var(--space-8) var(--space-8); }
.bk-move select { width: 100%; font: inherit; font-size: var(--font-size-12); min-height: 28px; border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--color-surface-page); color: var(--color-text-body); }
/* Chuột: ô chọn chỉ lộ khi thẻ được focus (đã có kéo-thả); cảm ứng/không hover: luôn hiện làm đường thay thế. */
@media (hover: hover) and (pointer: fine) {
  .bk-move { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); }
  .bk-card:focus-within .bk-move { position: static; width: auto; height: auto; margin: 0; overflow: visible; clip: auto; padding: 0 var(--space-8) var(--space-8); }
}
@media (max-width: 768px) {
  .bk { grid-auto-columns: minmax(78%, 1fr); gap: var(--space-8); }
  .bk-move select { min-height: 44px; }
}
@media (prefers-reduced-motion: reduce) {
  .bk-col, .bk-card { transition: none; }
}
</style>
