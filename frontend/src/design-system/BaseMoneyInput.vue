<script setup lang="ts">
import { computed, useId } from 'vue'

// Nhập tiền VND: hiển thị có dấu chấm ngăn nghìn, giá trị phát ra là chuỗi số nguyên không dấu (không dùng float).
const props = withDefaults(defineProps<{ modelValue: string; label: string; disabled?: boolean; error?: string }>(), {
  disabled: false,
  error: '',
})
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const id = useId()

function group(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, '.')
}
const shown = computed(() => group(props.modelValue))

function onInput(e: Event): void {
  const el = e.target as HTMLInputElement
  const digits = el.value.replace(/\D/g, '').replace(/^0+(?=\d)/, '').slice(0, 15)
  el.value = group(digits)
  emit('update:modelValue', digits)
}
</script>

<template>
  <div class="bfield">
    <label :for="id">{{ label }}</label>
    <input :id="id" :value="shown" type="text" inputmode="numeric" autocomplete="off" spellcheck="false" :disabled="props.disabled" :aria-invalid="props.error !== ''" :aria-describedby="props.error ? `${id}-e` : ''" @input="onInput" />
    <p v-if="props.error" :id="`${id}-e`" class="err" role="alert">{{ props.error }}</p>
  </div>
</template>
