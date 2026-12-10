<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import BaseIcon from './BaseIcon.vue'
import type { ShellApp } from './shellTypes'

const props = defineProps<{ apps: readonly ShellApp[]; activeId?: string }>()
const emit = defineEmits<{ close: []; pick: [app: ShellApp] }>()
const q = ref('')
const input = ref<HTMLInputElement | null>(null)

const groups = computed(() => {
  const needle = q.value.trim().toLowerCase()
  const list = props.apps.filter((a) => needle === '' || a.label.toLowerCase().includes(needle) || a.desc.toLowerCase().includes(needle))
  const by = new Map<string, ShellApp[]>()
  for (const a of list) by.set(a.category, [...(by.get(a.category) ?? []), a])
  return [...by.entries()]
})

onMounted(() => void nextTick(() => input.value?.focus()))
</script>

<template>
  <div class="bpop-scrim" @click="emit('close')" />
  <div class="bswitch" role="dialog" aria-label="Chuyển ứng dụng" @keydown.esc="emit('close')">
    <div class="bswitch-head">
      <span class="bswitch-search">
        <BaseIcon name="search" :size="16" />
        <input ref="input" v-model="q" type="search" placeholder="Tìm ứng dụng" aria-label="Tìm kiếm ứng dụng" />
      </span>
      <button type="button" class="btop-btn" aria-label="Đóng" @click="emit('close')"><BaseIcon name="close" :size="18" /></button>
    </div>
    <p v-if="groups.length === 0" class="bmenu-empty">Không có ứng dụng nào khớp.</p>
    <section v-for="[cat, list] in groups" :key="cat" class="bswitch-group">
      <h3>{{ cat }}</h3>
      <ul class="bswitch-grid">
        <li v-for="a in list" :key="a.id">
          <router-link :to="a.entry" class="bswitch-app nav-item" :class="{ current: a.id === activeId }" @click="emit('pick', a)">
            <span class="bapp-ico" :style="{ '--ico': `var(${a.color})` }"><BaseIcon :name="a.icon" :size="20" /></span>
            <span class="bswitch-txt"><strong>{{ a.label }}</strong><small>{{ a.desc }}</small></span>
          </router-link>
        </li>
      </ul>
    </section>
  </div>
</template>
