<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{ name: string; size?: number; src?: string | undefined }>(), { size: 32, src: '' })

// Màu lấy từ bảng theme của token (không hard-code); chọn ổn định theo tên.
const THEME_VARS = ['--theme-1-primary', '--theme-3-primary', '--theme-4-primary', '--theme-6-primary', '--theme-7-primary', '--theme-8-primary']
const initials = computed(() => {
  const parts = props.name.trim().split(/\s+/).filter((p) => p !== '')
  if (parts.length === 0) return '?'
  const first = parts[0] ?? ''
  const last = parts[parts.length - 1] ?? ''
  return (parts.length === 1 ? first.slice(0, 2) : (first.charAt(0) + last.charAt(0))).toUpperCase()
})
const bg = computed(() => {
  let h = 0
  for (const ch of props.name) h = (h * 31 + ch.charCodeAt(0)) % THEME_VARS.length
  return `var(${THEME_VARS[h] ?? THEME_VARS[0]})`
})
</script>

<template>
  <span class="bavatar" :style="{ '--av': `${size}px`, '--av-bg': bg }" role="img" :aria-label="name"><img v-if="src" class="bavatar-img" :src="src" alt="" />
    <template v-else>{{ initials }}</template></span>
</template>
