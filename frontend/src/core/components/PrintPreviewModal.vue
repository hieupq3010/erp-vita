<script setup lang="ts">
import AppDialog from './AppDialog.vue'

defineProps<{ title: string }>()
const emit = defineEmits<{ close: [] }>()

function print(): void {
  window.print()
}
</script>

<template>
  <AppDialog :title="`Xem trước khi in: ${title}`" @close="emit('close')">
    <div class="print-area" data-testid="print-area"><slot /></div>
    <template #actions>
      <button type="button" class="btn" data-testid="print-close" @click="emit('close')">Đóng</button>
      <button type="button" class="btn primary" data-autofocus data-testid="print-go" @click="print">In</button>
    </template>
  </AppDialog>
</template>
