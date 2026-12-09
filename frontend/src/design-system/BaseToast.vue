<script setup lang="ts">
import { toasts } from './toast'
</script>

<template>
  <div class="btoasts" aria-live="polite" role="status">
    <div v-for="t in toasts.items" :key="t.id" class="btoast" :class="{ error: t.kind === 'error' }">{{ t.text }}</div>
  </div>
</template>
