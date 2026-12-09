<script setup lang="ts">
import { computed, ref, useId } from 'vue'

interface ComboOption {
  readonly value: string
  readonly label: string
}

// Ô chọn có tìm: gõ để lọc (không phân biệt dấu/hoa thường), mũi tên + Enter để chọn, Esc để đóng.
const props = withDefaults(defineProps<{ modelValue: string; options: readonly ComboOption[]; label: string; placeholder?: string; disabled?: boolean }>(), {
  placeholder: 'Gõ để tìm…',
  disabled: false,
})
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const id = useId()
const open = ref(false)
const query = ref('')
const active = ref(0)

function fold(s: string): string {
  return s.normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/g, 'd').toLowerCase()
}
const filtered = computed(() => {
  const q = fold(query.value.trim())
  return q === '' ? props.options : props.options.filter((o) => fold(o.label).includes(q))
})
const selectedLabel = computed(() => props.options.find((o) => o.value === props.modelValue)?.label ?? '')

function choose(o: ComboOption): void {
  emit('update:modelValue', o.value)
  query.value = ''
  open.value = false
}
function onKey(e: KeyboardEvent): void {
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    open.value = true
    active.value = Math.min(active.value + 1, Math.max(filtered.value.length - 1, 0))
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    active.value = Math.max(active.value - 1, 0)
  } else if (e.key === 'Enter' && open.value) {
    e.preventDefault()
    const o = filtered.value[active.value]
    if (o) choose(o)
  } else if (e.key === 'Escape') {
    open.value = false
  }
}
function onBlur(): void {
  window.setTimeout(() => {
    open.value = false
  }, 120)
}
</script>

<template>
  <div class="bfield bcombo">
    <label :for="id">{{ label }}</label>
    <input
      :id="id"
      :value="open ? query : selectedLabel"
      type="text"
      role="combobox"
      aria-autocomplete="list"
      spellcheck="false"
      autocomplete="off"
      :placeholder="props.placeholder"
      :disabled="props.disabled"
      :aria-expanded="open"
      :aria-controls="`${id}-l`"
      :aria-activedescendant="open && filtered[active] ? `${id}-o${active}` : ''"
      @focus="open = true"
      @input="(e) => { query = (e.target as HTMLInputElement).value; active = 0; open = true }"
      @keydown="onKey"
      @blur="onBlur"
    />
    <ul v-if="open" :id="`${id}-l`" class="bcombo-list" role="listbox">
      <li v-for="(o, i) in filtered" :id="`${id}-o${i}`" :key="o.value" role="option" :aria-selected="o.value === modelValue" :class="{ on: i === active }" @mousedown.prevent="choose(o)">{{ o.label }}</li>
      <li v-if="filtered.length === 0" class="hint" role="presentation">Không có kết quả.</li>
    </ul>
  </div>
</template>
