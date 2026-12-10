<script setup lang="ts">
import { reactive } from 'vue'
import { useRoute } from 'vue-router'
import BaseIcon from './BaseIcon.vue'
import type { ShellMenuGroup } from './shellTypes'

defineProps<{ title: string; subtitle?: string; groups: readonly ShellMenuGroup[] }>()
const emit = defineEmits<{ navigate: [] }>()
const route = useRoute()
const collapsed = reactive<Record<string, boolean>>({})

const isActive = (r: string): boolean => route.path === r || route.path.startsWith(`${r}/`)
</script>

<template>
  <nav class="bside" aria-label="Menu phân hệ">
    <div class="bside-head">
      <strong>{{ title }}</strong>
      <span v-if="subtitle">{{ subtitle }}</span>
    </div>
    <div v-for="g in groups" :key="g.title" class="bside-group">
      <button type="button" class="bside-title" :aria-expanded="collapsed[g.title] !== true" @click="collapsed[g.title] = collapsed[g.title] !== true">
        {{ g.title }}<BaseIcon name="down" :size="16" />
      </button>
      <ul v-show="collapsed[g.title] !== true" class="bside-links">
        <li v-for="i in g.items" :key="i.route">
          <router-link :to="i.route" class="bside-link nav-item" :class="{ active: isActive(i.route) }" :aria-current="isActive(i.route) ? 'page' : undefined" @click="emit('navigate')">
            <BaseIcon :name="i.icon" :size="18" />{{ i.label }}
          </router-link>
        </li>
      </ul>
    </div>
  </nav>
</template>
