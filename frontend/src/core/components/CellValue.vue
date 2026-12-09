<script setup lang="ts">
import { computed } from 'vue'
import type { ColumnDef } from '../docConfig'
import { formatCell } from '../format'
import { cocqInfo, dateExpiryBadge, expiryBadge, LOT_WARN_DAYS } from '../status'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{ column: ColumnDef; row: Readonly<Record<string, unknown>> }>()
const value = computed(() => props.row[props.column.key])
const expiry = computed(() => {
  if (props.column.format === 'expiry') return expiryBadge(String(props.row['status'] ?? ''), props.row['end_date'] as string | null | undefined, new Date())
  if (props.column.format === 'dateExpiry') return dateExpiryBadge(value.value as string | null | undefined, new Date(), LOT_WARN_DAYS)
  return null
})
const cocq = computed(() => cocqInfo(typeof value.value === 'string' ? value.value : null))
</script>

<template>
  <StatusBadge v-if="column.format === 'status'" :status="String(value ?? '')" />
  <StatusBadge v-else-if="column.format === 'cocq'" :label="cocq.label" :tone="cocq.tone" data-testid="cocq-badge" />
  <template v-else-if="column.format === 'expiry' || column.format === 'dateExpiry'">
    <template v-if="column.format === 'dateExpiry'">
      <span>{{ formatCell(value, 'date') }}</span>
      <StatusBadge v-if="expiry" class="after-text" :label="expiry.label" :tone="expiry.tone" data-testid="expiry-badge" />
    </template>
    <StatusBadge v-else-if="expiry" :label="expiry.label" :tone="expiry.tone" data-testid="expiry-badge" />
    <span v-else>—</span>
  </template>
  <template v-else>{{ formatCell(value, column.format, column.labels) }}</template>
</template>
