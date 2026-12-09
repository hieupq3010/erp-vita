<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { visibleNav } from './core/access'
import { isMock, mockSetUser } from './core/api'
import { NAV } from './core/nav'
import { session } from './core/session'

const MOCK_USERS = ['demo@vita', 'manager@vita', 'director@vita', 'staff@vita', 'viewer@vita']

const drawer = ref(false)
const route = useRoute()
const items = computed(() => (session.data ? visibleNav(NAV, session.data) : []))
const title = computed(() => String(route.meta['title'] ?? 'Vita ERP'))

function switchUser(e: Event): void {
  mockSetUser((e.target as HTMLSelectElement).value)
  window.location.reload()
}
</script>

<template>
  <div class="shell" :class="{ 'drawer-open': drawer }" data-testid="shell">
    <a class="skip-link" href="#main">Bỏ qua điều hướng</a>
    <nav id="rail" class="rail" aria-label="Điều hướng chính" data-testid="rail">
      <router-link v-for="i in items" :key="i.id" :to="i.route" :data-nav="i.id" @click="drawer = false">
        {{ i.label }}
      </router-link>
    </nav>
    <div v-if="drawer" class="scrim" @click="drawer = false" />
    <div class="main">
      <header class="topbar">
        <button class="menu-btn" aria-label="Mở menu" aria-controls="rail" :aria-expanded="drawer" data-testid="menu-btn" @click="drawer = !drawer">☰</button>
        <strong>{{ title }}</strong>
        <span class="spacer" />
        <label v-if="isMock" class="mock-user">
          <span class="visually-hidden">Người dùng giả lập</span>
          <select :value="session.data?.user" data-testid="mock-user" @change="switchUser">
            <option v-for="u in MOCK_USERS" :key="u" :value="u">{{ u }}</option>
          </select>
        </label>
        <span v-else-if="session.data">{{ session.data.user }}</span>
        <span v-if="isMock && session.data?.position" class="hint" data-testid="position">{{ session.data.position.join(', ') }}</span>
      </header>
      <main id="main" class="content" tabindex="-1">
        <p v-if="session.error" class="alert" role="alert">Không tải được cấu hình: {{ session.error }}</p>
        <router-view />
      </main>
    </div>
  </div>
</template>
