<script setup lang="ts">
defineProps<{ label: string; error?: string | undefined; full?: boolean }>()
</script>

<template>
  <div class="bfield" :class="{ full }">
    <label class="bfield-wrap">
      <span class="bfield-label">{{ label }}</span>
      <slot />
    </label>
    <span v-if="error" class="err" role="alert">{{ error }}</span>
  </div>
</template>

<style scoped>
.bfield-wrap { display: flex; flex-direction: column; gap: var(--space-4); }
.bfield-label { font-size: var(--font-size-12); color: var(--color-text-tertiary); }
</style>
