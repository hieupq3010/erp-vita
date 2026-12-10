<script setup lang="ts">
import { computed } from 'vue'
import { formatQty, SEGMENT, segmentWidths } from './hubLogic'
import type { Segment } from './hubTypes'

/** Thanh tiến độ MOQ 4 đoạn (nội bộ cần mua, nội bộ chủ động, đối tác cam kết, còn thiếu). Số liệu do server cấp. */
const props = defineProps<{ segments: readonly Segment[]; label: string; legend?: boolean }>()
const parts = computed(() => segmentWidths(props.segments))
const text = computed(() => props.segments.map((s) => `${SEGMENT[s.key].label} ${formatQty(s.qty)}`).join(', '))
</script>

<template>
  <div class="seg-wrap">
    <div class="seg" role="img" :aria-label="`${label}: ${text}`" data-testid="seg-bar">
      <i v-for="p in parts" :key="p.key" :class="`seg-${SEGMENT[p.key].tone}`" :style="{ width: `${p.width}%` }" :data-seg="p.key" />
    </div>
    <ul v-if="legend" class="seg-legend">
      <li v-for="s in segments" :key="s.key"><i :class="`seg-${SEGMENT[s.key].tone}`" />{{ SEGMENT[s.key].label }}: <strong>{{ formatQty(s.qty) }}</strong></li>
    </ul>
  </div>
</template>

<style scoped>
.seg { display: flex; height: 10px; border-radius: var(--radius-button-pill); overflow: hidden; background: var(--color-surface-chip); }
.seg i { display: block; height: 100%; min-width: 0; transition: width var(--duration-fast) ease; }
.seg-required { background: var(--color-brand-primary); }
.seg-planned { background: var(--color-brand-primary-tint); box-shadow: inset 0 0 0 1px var(--color-brand-primary); }
.seg-partner { background: var(--color-semantic-success); }
.seg-gap { background: repeating-linear-gradient(135deg, var(--color-semantic-warning-border) 0 4px, var(--color-semantic-warning-bg) 4px 8px); }
.seg-legend { list-style: none; margin: var(--space-8) 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--space-4) var(--space-16); font-size: var(--font-size-12); color: var(--color-text-muted); }
.seg-legend li { display: inline-flex; align-items: center; gap: var(--space-6); }
.seg-legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; }
.seg-legend strong { color: var(--color-text-strong); font-variant-numeric: tabular-nums; }
</style>
