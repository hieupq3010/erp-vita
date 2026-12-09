<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import BaseIcon from './BaseIcon.vue'
import type { ShellApp } from './shellTypes'

const props = defineProps<{ apps: readonly ShellApp[] }>()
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
      <input ref="input" v-model="q" type="search" placeholder="Tìm kiếm ứng dụng" aria-label="Tìm kiếm ứng dụng" />
      <button type="button" class="btop-btn" aria-label="Đóng" @click="emit('close')"><BaseIcon name="close" /></button>
    </div>
    <p v-if="groups.length === 0" class="bmenu-empty">Không có ứng dụng nào khớp.</p>
    <section v-for="[cat, list] in groups" :key="cat" class="bswitch-group">
      <h3>{{ cat }}</h3>
      <ul class="bswitch-grid">
        <li v-for="a in list" :key="a.id">
          <router-link :to="a.entry" class="bswitch-app" @click="emit('pick', a)">
            <span class="bapp-ico" :style="{ '--ico': `var(${a.color})` }"><BaseIcon :name="a.icon" /></span>
            {{ a.label }}<small>{{ a.desc }}</small>
          </router-link>
        </li>
      </ul>
    </section>
  </div>
</template>
