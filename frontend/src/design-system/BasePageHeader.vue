<script setup lang="ts">
defineProps<{ title: string; eyebrow?: string | undefined; subtitle?: string }>()
</script>

<template>
  <div class="bpage-head">
    <div>
      <h1 class="visually-hidden">{{ title }}</h1>
      <p v-if="subtitle">{{ subtitle }}</p>
    </div>
    <div v-if="$slots['actions']" class="bpage-actions"><slot name="actions" /></div>
  </div>
</template>
