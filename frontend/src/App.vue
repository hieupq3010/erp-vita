<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { visibleNav } from './core/access'
import { NAV } from './core/nav'
import { session } from './core/session'

const drawer = ref(false)
const route = useRoute()
const items = computed(() => (session.data ? visibleNav(NAV, session.data) : []))
const title = computed(() => String(route.meta['title'] ?? 'Vita ERP'))
</script>

<template>
  <div class="shell" :class="{ 'drawer-open': drawer }" data-testid="shell">
    <nav class="rail" aria-label="Điều hướng chính" data-testid="rail">
      <router-link v-for="i in items" :key="i.id" :to="i.route" :data-nav="i.id" @click="drawer = false">
        {{ i.label }}
      </router-link>
    </nav>
    <div v-if="drawer" class="scrim" @click="drawer = false" />
    <div class="main">
      <header class="topbar">
        <button class="menu-btn" aria-label="Mở menu" data-testid="menu-btn" @click="drawer = !drawer">☰</button>
        <strong>{{ title }}</strong>
        <span class="spacer" />
        <span v-if="session.data">{{ session.data.user }}</span>
      </header>
      <main class="content">
        <p v-if="session.error" class="alert" role="alert">Không tải được cấu hình: {{ session.error }}</p>
        <router-view />
      </main>
    </div>
  </div>
</template>
