<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import type { ShellSearchItem } from './shellTypes'

const props = defineProps<{ items: readonly ShellSearchItem[] }>()
const emit = defineEmits<{ close: []; go: [route: string] }>()
const q = ref('')
const sel = ref(0)
const input = ref<HTMLInputElement | null>(null)

function fold(s: string): string {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').toLowerCase()
}
const results = computed(() => {
  const n = fold(q.value.trim())
  return props.items.filter((i) => n === '' || fold(i.label).includes(n) || fold(i.group).includes(n)).slice(0, 30)
})
watch(q, () => (sel.value = 0))
onMounted(() => void nextTick(() => input.value?.focus()))

function move(d: number): void {
  const len = results.value.length
  if (len > 0) sel.value = (sel.value + d + len) % len
}
function choose(i: ShellSearchItem | undefined): void {
  if (i !== undefined) emit('go', i.route)
}
</script>

<template>
  <div class="bpop-scrim" @click="emit('close')" />
  <div class="bpalette" role="dialog" aria-label="Tìm nhanh" @keydown.esc="emit('close')">
    <input
      ref="input"
      v-model="q"
      type="text"
      role="combobox"
      aria-expanded="true"
      aria-controls="palette-list"
      placeholder="Tìm màn hình hoặc chức năng… (không cần gõ dấu)"
      aria-label="Tìm màn hình hoặc chức năng"
      @keydown.down.prevent="move(1)"
      @keydown.up.prevent="move(-1)"
      @keydown.enter.prevent="choose(results[sel])"
    />
    <ul id="palette-list" role="listbox">
      <li v-for="(r, i) in results" :key="r.route + r.label" role="presentation">
        <button type="button" role="option" :aria-selected="i === sel" @click="choose(r)" @mousemove="sel = i">{{ r.label }}<small>{{ r.group }}</small></button>
      </li>
    </ul>
    <p v-if="results.length === 0">Không có kết quả khớp “{{ q }}”.</p>
  </div>
</template>
