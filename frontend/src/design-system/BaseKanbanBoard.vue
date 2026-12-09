<script setup lang="ts" generic="T extends object">
import { ref, shallowRef } from 'vue'

/**
 * Bảng Kanban dùng chung (Base.vn): cột theo `columns`, thẻ do slot `card` vẽ.
 * Kéo-thả HTML5 + ô "Chuyển tới…" cho bàn phím/màn hình cảm ứng. Component chỉ phát sự kiện `move`;
 * lưu DB và kiểm quyền do trang cha + server làm (FE không phải nguồn chân lý).
 */
export interface KanbanColumn {
  readonly key: string
  readonly label: string
  readonly hint?: string
}

const props = defineProps<{
  columns: readonly KanbanColumn[]
  cards: readonly T[]
  cardKey: (card: T) => string
  columnOf: (card: T) => string | null
  canDrag?: (card: T) => boolean
  canDrop?: (card: T, to: string) => boolean
  label?: string
  emptyText?: string
}>()
const emit = defineEmits<{ move: [card: T, to: string]; open: [card: T] }>()

const dragged = shallowRef<T | null>(null)
const over = ref<string | null>(null)
const draggable = (card: T): boolean => props.canDrag?.(card) ?? false
const droppable = (card: T, to: string): boolean => props.canDrop?.(card, to) ?? true
function startDrag(card: T): void {
  dragged.value = card
}
function endDrag(): void {
  dragged.value = null
  over.value = null
}

function inColumn(key: string): T[] {
  return props.cards.filter((c) => props.columnOf(c) === key)
}
function targets(card: T): KanbanColumn[] {
  const cur = props.columnOf(card)
  return props.columns.filter((c) => c.key !== cur && droppable(card, c.key))
}
function drop(to: string): void {
  const card = dragged.value
  dragged.value = null
  over.value = null
  if (card !== null && props.columnOf(card) !== to && droppable(card, to)) emit('move', card, to)
}
function pick(card: T, e: Event): void {
  const sel = e.target as HTMLSelectElement
  const to = sel.value
  sel.value = ''
  if (to !== '') emit('move', card, to)
}
</script>

<template>
  <div class="bkanban" role="group" :aria-label="label ?? 'Bảng Kanban'" data-testid="kanban">
    <section
      v-for="col in columns"
      :key="col.key"
      class="bkanban-col"
      :class="{ over: over === col.key }"
      :aria-label="col.label"
      :data-column="col.key"
      @dragover.prevent="over = col.key"
      @dragleave="over = null"
      @drop.prevent="drop(col.key)"
    >
      <h3>
        <span>{{ col.label }}</span>
        <span class="count">{{ inColumn(col.key).length }}</span>
      </h3>
      <p v-if="col.hint" class="khint">{{ col.hint }}</p>
      <p v-if="inColumn(col.key).length === 0" class="khint empty">{{ emptyText ?? 'Không có thẻ' }}</p>
      <article
        v-for="card in inColumn(col.key)"
        :key="cardKey(card)"
        class="kcard"
        :class="{ grab: draggable(card) }"
        :draggable="draggable(card)"
        @dragstart="startDrag(card)"
        @dragend="endDrag"
      >
        <div class="kbody" role="button" tabindex="0" @click="emit('open', card)" @keydown.enter.prevent="emit('open', card)">
          <slot name="card" :card="card" />
        </div>
        <label v-if="draggable(card) && targets(card).length > 0" class="kmove">
          <span class="visually-hidden">Chuyển thẻ tới cột</span>
          <select aria-label="Chuyển tới cột" @change="pick(card, $event)">
            <option value="">Chuyển tới…</option>
            <option v-for="t in targets(card)" :key="t.key" :value="t.key">{{ t.label }}</option>
          </select>
        </label>
      </article>
    </section>
  </div>
</template>

<style scoped>
.bkanban-col.over { outline: 2px dashed var(--color-brand-primary); outline-offset: -2px; }
.count { font-variant-numeric: tabular-nums; }
.khint { margin: 0 0 var(--space-8); font-size: var(--font-size-12); color: var(--color-text-subtle); }
.khint.empty { text-align: center; padding: var(--space-12) 0; }
.kcard { background: var(--v-bg-page); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); margin-bottom: var(--space-8); }
.kcard:hover { border-color: var(--color-border-medium); }
.kcard.grab { cursor: grab; }
.kbody { padding: var(--space-10); font-size: var(--font-size-13); color: var(--color-text-body); cursor: pointer; display: flex; flex-direction: column; gap: var(--space-4); }
.kbody:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: -2px; }
.kmove { display: block; padding: 0 var(--space-10) var(--space-8); }
.kmove select { width: 100%; font: inherit; font-size: var(--font-size-12); min-height: 28px; border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--v-bg-page); color: var(--color-text-body); }
@media (max-width: 768px) {
  .bkanban { grid-auto-flow: row; grid-auto-columns: auto; }
  .kmove select { min-height: 44px; }
}
</style>
