<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { forbiddenText } from './guard'

const props = defineProps<{ code?: string }>()
const route = useRoute()
const shown = computed(() => props.code ?? (typeof route.query['code'] === 'string' ? route.query['code'] : ''))
</script>

<template>
  <section class="card" data-testid="forbidden" role="alert">
    <h1>Không có quyền truy cập</h1>
    <p>{{ forbiddenText(shown) }}</p>
    <p v-if="shown">Mã lỗi: <code translate="no" data-testid="forbidden-code">{{ shown }}</code></p>
  </section>
</template>
