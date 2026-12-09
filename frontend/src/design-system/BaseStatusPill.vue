<script setup lang="ts">
import { computed } from 'vue'
import { statusInfo, type StatusTone } from '../core/status'

const props = defineProps<{ status?: string; label?: string; tone?: StatusTone }>()
const info = computed(() => (props.label !== undefined ? { label: props.label, tone: props.tone ?? 'neutral' } : statusInfo(props.status ?? '')))
</script>

<template>
  <span class="bpill" :class="`tone-${info.tone}`" :data-status="status">{{ info.label }}</span>
</template>
