<script setup lang="ts">
import { computed } from 'vue'
import type { ColumnDef } from '../docConfig'
import { formatCell } from '../format'
import { expiryBadge } from '../status'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{ column: ColumnDef; row: Readonly<Record<string, unknown>> }>()
const value = computed(() => props.row[props.column.key])
const expiry = computed(() =>
  props.column.format === 'expiry' ? expiryBadge(String(props.row['status'] ?? ''), props.row['end_date'] as string | null | undefined, new Date()) : null,
)
</script>

<template>
  <StatusBadge v-if="column.format === 'status'" :status="String(value ?? '')" />
  <template v-else-if="column.format === 'expiry'">
    <StatusBadge v-if="expiry" :label="expiry.label" :tone="expiry.tone" data-testid="expiry-badge" />
    <span v-else>—</span>
  </template>
  <template v-else>{{ formatCell(value, column.format) }}</template>
</template>
