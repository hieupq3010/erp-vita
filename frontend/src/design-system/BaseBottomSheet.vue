<script setup lang="ts">
import { nextTick, ref, useId, watch } from 'vue'
import BaseIcon from './BaseIcon.vue'

// Tấm trượt từ dưới lên (mobile 390/768); từ 1280 hiện như hộp thoại giữa màn hình. Khoá focus về nút mở khi đóng.
const props = defineProps<{ open: boolean; title: string }>()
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
    <section ref="panel" class="bsheet" role="dialog" aria-modal="true" :aria-labelledby="`${id}-t`" tabindex="-1" @keydown.esc="emit('close')">
      <header class="bdrawer-head">
        <h2 :id="`${id}-t`">{{ title }}</h2>
        <button type="button" class="btop-btn" aria-label="Đóng" @click="emit('close')"><BaseIcon name="close" /></button>
      </header>
      <div class="bdrawer-body"><slot /></div>
      <footer v-if="$slots['footer']" class="bdrawer-foot"><slot name="footer" /></footer>
    </section>
  </template>
</template>
