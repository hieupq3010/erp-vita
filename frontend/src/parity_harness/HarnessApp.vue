<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { session } from '../core/session'
import { filterParityNav, groupParityNav, PARITY_NAV } from '../router/parity_routes'

const route = useRoute()
const groups = computed(() => groupParityNav(filterParityNav(PARITY_NAV, session.data)))
const title = computed(() => String(route.meta['title'] ?? 'Vita ERP'))
</script>

<template>
  <div class="shell" data-testid="shell">
    <nav id="rail" class="rail" aria-label="Điều hướng chính" data-testid="rail">
      <router-link to="/vita/settings/parity" data-nav="settings-parity">Module mở rộng</router-link>
      <template v-for="g in groups" :key="g.category">
        <small class="hint">{{ g.category }}</small>
        <router-link v-for="i in g.items" :key="i.id" :to="i.route" :data-nav="i.id">{{ i.label }}</router-link>
      </template>
    </nav>
    <div class="main">
      <header class="topbar"><strong>{{ title }}</strong></header>
      <main id="main" class="content" tabindex="-1">
        <p v-if="session.error" class="alert" role="alert">Không tải được cấu hình: {{ session.error }}</p>
        <router-view />
      </main>
    </div>
  </div>
</template>
