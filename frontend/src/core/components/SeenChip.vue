<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { formatDate } from '../format'
import { markSeen, seenState, type SeenState } from '../shellApi'

const props = defineProps<{ refDoctype: string; refName: string }>()
const state = ref<SeenState | null>(null)

// Mở bản ghi = đã xem. Lỗi (không quyền, mạng) bỏ qua: dấu đã xem không được làm hỏng trang chi tiết.
onMounted(async () => {
  try {
    await markSeen(props.refDoctype, props.refName)
    state.value = await seenState(props.refDoctype, props.refName)
  } catch {
    state.value = null
  }
})
</script>

<template>
  <p v-if="state && state.seen_by.length > 0" class="hint" data-testid="seen-chip" :title="state.seen_by.map((s) => `${s.user} ${formatDate(s.seen_at, true)}`).join('\n')">
    Đã xem bởi {{ state.seen_by.length }} người · gần nhất {{ state.seen_by[0]?.user }}
  </p>
</template>
