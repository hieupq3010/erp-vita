<script setup lang="ts">
import { computed } from 'vue'
import { barPct } from './towerLogic'

const props = defineProps<{ pct: string; tone?: 'success' | 'warning' | 'danger' | 'info'; label: string }>()
const width = computed(() => `${barPct(props.pct)}%`)
</script>

<template>
  <div class="meter" :data-tone="tone ?? 'info'" role="img" :aria-label="label">
    <i :style="{ width }" />
  </div>
</template>

<style scoped>
.meter { height: 8px; min-width: 120px; border-radius: var(--radius-button-pill); background: var(--color-surface-chip); overflow: hidden; margin-bottom: var(--space-4); }
.meter i { display: block; height: 100%; background: var(--color-brand-primary); }
.meter[data-tone='success'] i { background: var(--color-semantic-success); }
.meter[data-tone='warning'] i { background: var(--color-semantic-warning); }
.meter[data-tone='danger'] i { background: var(--color-semantic-danger); }
</style>
