<script setup lang="ts">
import { useRoute } from 'vue-router'
import BaseIcon from './BaseIcon.vue'
import type { ShellMenuItem } from './shellTypes'

defineProps<{ items: readonly ShellMenuItem[] }>()
const route = useRoute()
</script>

<template>
  <nav v-if="items.length > 0" class="bbottom" aria-label="Thanh điều hướng nhanh" data-testid="bottom-nav">
    <router-link v-for="i in items" :key="i.route" :to="i.route" :class="{ active: route.path === i.route || route.path.startsWith(`${i.route}/`) }" :aria-current="route.path === i.route ? 'page' : undefined">
      <BaseIcon :name="i.icon" /><span>{{ i.label }}</span>
    </router-link>
  </nav>
</template>

<style scoped>
.bbottom { display: none; }
@media (max-width: 768px) {
  .bbottom { position: fixed; inset: auto 0 0 0; z-index: 25; display: flex; background: var(--v-bg-page); border-top: 1px solid var(--color-border-subtle); padding-bottom: env(safe-area-inset-bottom, 0); }
  .bbottom a { flex: 1 1 0; min-width: 0; min-height: 56px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-2); color: var(--color-text-subtle); font-size: var(--font-size-11); text-decoration: none; }
  .bbottom svg { width: 22px; height: 22px; flex: none; fill: currentColor; }
  .bbottom a.active { color: var(--color-brand-primary-strong); }
  .bbottom span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
}
</style>
