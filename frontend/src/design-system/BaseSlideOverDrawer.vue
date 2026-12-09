<script setup lang="ts">
import { nextTick, ref, useId, watch } from 'vue'
import BaseIcon from './BaseIcon.vue'

export interface ActivityEntry {
  readonly at: string
  readonly who: string
  readonly text: string
}

const props = defineProps<{ open: boolean; title: string; activity?: readonly ActivityEntry[] }>()
const emit = defineEmits<{ close: [] }>()
const id = useId()
const panel = ref<HTMLElement | null>(null)
let opener: HTMLElement | null = null

watch(
  () => props.open,
  (o) => {
    if (o) {
      opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
      void nextTick(() => panel.value?.focus())
    } else {
      opener?.focus()
    }
  },
)
</script>

<template>
  <template v-if="open">
    <div class="bdrawer-scrim" @click="emit('close')" />
    <aside ref="panel" class="bdrawer" role="dialog" aria-modal="true" :aria-labelledby="`${id}-t`" tabindex="-1" @keydown.esc="emit('close')">
      <header class="bdrawer-head">
        <h2 :id="`${id}-t`">{{ title }}</h2>
        <button type="button" class="btop-btn" aria-label="Đóng" @click="emit('close')"><BaseIcon name="close" /></button>
      </header>
      <div class="bdrawer-body">
        <slot />
        <template v-if="activity !== undefined && activity.length > 0">
          <span class="blabel">Hoạt động</span>
          <ul class="bactivity">
            <li v-for="(a, i) in activity" :key="i"><time>{{ a.at }}</time><strong>{{ a.who }}</strong> {{ a.text }}</li>
          </ul>
        </template>
      </div>
      <footer v-if="$slots['footer']" class="bdrawer-foot"><slot name="footer" /></footer>
    </aside>
  </template>
</template>
