<script setup lang="ts">
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <section class="card" data-testid="module-page">
    <h1>{{ route.meta['title'] }}</h1>
    <p>Module <code>{{ route.meta['module'] }}</code> đang bật. Màn hình nghiệp vụ được dựng ở các pha sau.</p>
  </section>
</template>
