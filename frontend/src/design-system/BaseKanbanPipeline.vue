<script setup lang="ts" generic="T extends object">
import { ref, shallowRef } from 'vue'

export interface KanbanColumn<I> {
  readonly id: string
  readonly title: string
  readonly meta?: string
  readonly items: readonly I[]
}

const props = defineProps<{
  columns: readonly KanbanColumn<T>[]
  itemKey: (item: T) => string
  /** Cho phép kéo thẻ này (server vẫn kiểm lại khi di chuyển). */
  canDrag?: (item: T, columnId: string) => boolean
  /** Cột đích có nhận thẻ này không (tô vùng thả). */
  canDrop?: (item: T, fromId: string, toId: string) => boolean
}>()
const emit = defineEmits<{ move: [item: T, from: string, to: string]; open: [item: T] }>()

const dragged = shallowRef<{ item: T; from: string } | null>(null)
const over = ref<string | null>(null)

function droppable(col: string): boolean {
  const d = dragged.value
  if (d === null || d.from === col) return false
  return props.canDrop === undefined || props.canDrop(d.item, d.from, col)
}
function onDrop(col: string): void {
  const d = dragged.value
  dragged.value = null
  over.value = null
  if (d !== null && d.from !== col && (props.canDrop === undefined || props.canDrop(d.item, d.from, col))) emit('move', d.item, d.from, col)
}
</script>

<template>
  <div class="bkb" data-testid="kanban">
    <section
      v-for="col in columns"
      :key="col.id"
      class="bkb-col"
      :class="{ 'is-over': over === col.id && droppable(col.id), 'is-blocked': dragged !== null && !droppable(col.id) && dragged.from !== col.id }"
      :aria-label="col.title"
      @dragover.prevent="over = col.id"
      @dragleave="over = null"
      @drop.prevent="onDrop(col.id)"
    >
      <header class="bkb-head">
        <h2>{{ col.title }}</h2>
        <span v-if="col.meta">{{ col.meta }}</span>
      </header>
      <ul class="bkb-list">
        <li
          v-for="it in col.items"
          :key="itemKey(it)"
          class="bkb-card"
          :draggable="canDrag === undefined || canDrag(it, col.id)"
          @dragstart="dragged = { item: it, from: col.id }"
          @dragend="dragged = null; over = null"
        >
          <button type="button" class="bkb-open" @click="emit('open', it)"><slot name="card" :item="it" :column="col.id" /></button>
          <slot name="card-extra" :item="it" :column="col.id" />
        </li>
      </ul>
      <p v-if="col.items.length === 0" class="bkb-empty">Chưa có thẻ nào</p>
    </section>
  </div>
</template>

<style scoped>
.bkb { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(250px, 1fr); gap: var(--space-12); overflow-x: auto; padding-bottom: var(--space-8); }
.bkb-col { background: var(--color-surface-muted); border-radius: var(--radius-card); padding: var(--space-8); display: flex; flex-direction: column; gap: var(--space-8); min-height: 160px; border: 1px solid transparent; }
.bkb-col.is-over { border-color: var(--color-brand-primary-strong); }
.bkb-col.is-blocked { opacity: 0.6; }
.bkb-head { display: flex; flex-direction: column; gap: var(--space-2); }
.bkb-head h2 { margin: 0; font-size: var(--font-size-13); font-weight: var(--font-weight-bold); color: var(--color-text-strong); }
.bkb-head span { font-size: var(--font-size-12); color: var(--color-text-muted); }
.bkb-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-8); }
.bkb-card { background: var(--color-surface-page); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); display: flex; flex-direction: column; gap: var(--space-4); transition: transform var(--duration-fast) ease; }
.bkb-card[draggable='true'] { cursor: grab; }
.bkb-card:hover { transform: translateY(-2px); }
.bkb-open { all: unset; box-sizing: border-box; display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-8); cursor: pointer; }
.bkb-open:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: 2px; }
.bkb-empty { margin: 0; color: var(--color-text-subtle); font-size: var(--font-size-12); }
@media (max-width: 768px) {
  .bkb { grid-auto-flow: row; grid-auto-columns: auto; }
}
</style>
