<script setup lang="ts">
import { computed } from 'vue'
import { statusInfo, type StatusTone } from '../status'

const props = defineProps<{ status?: string; label?: string; tone?: StatusTone }>()
const info = computed(() => {
  if (props.label !== undefined) return { label: props.label, tone: props.tone ?? 'neutral' }
  return statusInfo(props.status ?? '')
})
</script>

<template>
  <span class="status" :class="`tone-${info.tone}`" data-testid="status-badge" :data-status="status">{{ info.label }}</span>
</template>
