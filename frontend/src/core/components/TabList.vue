<script setup lang="ts">
import { useId } from 'vue'

const props = defineProps<{ tabs: readonly { id: string; label: string }[]; modelValue: string; label: string }>()
const emit = defineEmits<{ 'update:modelValue': [id: string] }>()
const uid = useId()

function onKey(e: KeyboardEvent, index: number): void {
  const n = props.tabs.length
  let next = index
  if (e.key === 'ArrowRight') next = (index + 1) % n
  else if (e.key === 'ArrowLeft') next = (index - 1 + n) % n
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = n - 1
  else return
  e.preventDefault()
  const t = props.tabs[next]
  if (t) {
    emit('update:modelValue', t.id)
    document.getElementById(`${uid}-${t.id}`)?.focus()
  }
}
</script>

<template>
  <div class="tabs" role="tablist" :aria-label="label">
    <button
      v-for="(t, i) in tabs"
      :id="`${uid}-${t.id}`"
      :key="t.id"
      type="button"
      role="tab"
      class="tab"
      :aria-selected="t.id === modelValue"
      :tabindex="t.id === modelValue ? 0 : -1"
      :data-tab="t.id"
      @click="emit('update:modelValue', t.id)"
      @keydown="onKey($event, i)"
    >
      {{ t.label }}
    </button>
  </div>
</template>
