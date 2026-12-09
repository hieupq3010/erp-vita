<script setup lang="ts">
import { nextTick, ref, useId, watch } from 'vue'

const props = withDefaults(defineProps<{ open: boolean; title: string; message: string; confirmLabel?: string; danger?: boolean; busy?: boolean }>(), {
  confirmLabel: 'Xác nhận',
  danger: false,
  busy: false,
})
const emit = defineEmits<{ confirm: []; cancel: [] }>()
const id = useId()
const ok = ref<HTMLButtonElement | null>(null)

watch(
  () => props.open,
  (o) => {
    if (o) void nextTick(() => ok.value?.focus())
  },
)
</script>

<template>
  <template v-if="open">
    <div class="bmodal-scrim" @click="emit('cancel')" />
    <div class="bmodal" role="alertdialog" aria-modal="true" :aria-labelledby="`${id}-t`" :aria-describedby="`${id}-d`" @keydown.esc="emit('cancel')">
      <h2 :id="`${id}-t`">{{ title }}</h2>
      <div class="bmodal-body"><p :id="`${id}-d`">{{ message }}</p></div>
      <div class="bmodal-foot">
        <button type="button" class="bbtn" @click="emit('cancel')">Hủy</button>
        <button ref="ok" type="button" class="bbtn" :class="danger ? 'danger' : 'primary'" :disabled="busy === true" @click="emit('confirm')">{{ confirmLabel }}</button>
      </div>
    </div>
  </template>
</template>
