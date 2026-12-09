<script setup lang="ts" generic="C extends { id: string }">
export interface KanbanColumn {
  readonly key: string
  readonly label: string
}

defineProps<{ columns: readonly KanbanColumn[]; cards: readonly (C & { column: string })[] }>()
const emit = defineEmits<{ select: [card: C] }>()
</script>

<template>
  <div class="bkanban">
    <section v-for="col in columns" :key="col.key" class="bkanban-col" :aria-label="col.label">
      <h3>{{ col.label }} <span>{{ cards.filter((c) => c.column === col.key).length }}</span></h3>
      <button v-for="c in cards.filter((x) => x.column === col.key)" :key="c.id" type="button" class="bkanban-card" @click="emit('select', c)">
        <slot :card="c">{{ c.id }}</slot>
      </button>
    </section>
  </div>
</template>
