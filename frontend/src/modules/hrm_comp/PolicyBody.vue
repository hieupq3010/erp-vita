<script setup lang="ts">
import { computed } from 'vue'
import { sanitizeHtml } from '../../core/sanitizeHtml'
import './policyProse.css'

/** Hiển thị nội dung chính sách: luôn qua bộ làm sạch (danh sách trắng thẻ) trước khi gắn vào trang. */
const props = defineProps<{ html: string }>()
const clean = computed(() => sanitizeHtml(props.html))
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html -- đã qua sanitizeHtml (danh sách trắng) -->
  <div class="policy-prose" data-testid="policy-body" v-html="clean" />
</template>
