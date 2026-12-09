<script setup lang="ts">
import { formatDate } from '../format'

export interface ChatterEntry {
  readonly at: string
  readonly actor: string
  readonly text: string
}

defineProps<{ entries: readonly ChatterEntry[] }>()
</script>

<template>
  <section class="panel" data-testid="chatter" aria-labelledby="chatter-title">
    <h2 id="chatter-title">Lịch sử và ghi chú</h2>
    <p v-if="entries.length === 0" class="hint">Chưa có hoạt động.</p>
    <ol v-else class="timeline">
      <li v-for="(e, i) in entries" :key="i" data-testid="chatter-entry">
        <time :datetime="e.at">{{ formatDate(e.at, true) }}</time>
        <span class="who">{{ e.actor }}</span>: {{ e.text }}
      </li>
    </ol>
  </section>
</template>
