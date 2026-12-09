<script setup lang="ts">
import type { ActionDef } from '../actions'
import StatusBadge from './StatusBadge.vue'

defineProps<{
  /** Đã lọc theo quyền + trạng thái + cờ server (allowedActions). */
  actions: readonly ActionDef[]
  busy: boolean
  /** Chữ cấp duyệt hiện tại (pendingLevelText). */
  progress: string | null
  approvalStatus: string | null
  reminder: string | null
  notes: readonly string[]
}>()
const emit = defineEmits<{ run: [action: ActionDef] }>()
</script>

<template>
  <div class="action-bar" data-testid="action-bar">
    <p v-if="progress" class="progress" data-testid="approval-progress">
      <StatusBadge v-if="approvalStatus" :status="approvalStatus" />
      {{ progress }}
    </p>
    <p v-if="reminder" class="reminder" role="note" data-testid="t5-reminder">{{ reminder }}</p>
    <p v-for="(n, i) in notes" :key="i" class="notice" role="note" data-testid="action-note">{{ n }}</p>
    <div v-if="actions.length > 0" class="buttons" role="group" aria-label="Hành động">
      <button
        v-for="a in actions"
        :key="a.id"
        type="button"
        class="btn"
        :class="a.tone ?? 'neutral'"
        :disabled="busy"
        :data-action="a.id"
        @click="emit('run', a)"
      >
        {{ a.label }}
      </button>
    </div>
  </div>
</template>
