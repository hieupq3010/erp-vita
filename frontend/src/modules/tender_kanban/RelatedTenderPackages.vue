<script setup lang="ts">
import { computed } from 'vue'
import { formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { packagesForCustomer } from './packageApi'

/** Danh sách gói thầu liên quan tới một khách hàng; module CRM nhúng vào thẻ Deal/Khách. */
const props = defineProps<{ customer: string; exclude?: string }>()
const load = useAsync(() => packagesForCustomer(props.customer), 'Không tải được gói thầu liên quan.')
const rows = computed(() => (load.data.value ?? []).filter((r) => r.name !== props.exclude))
</script>

<template>
  <div data-testid="related-packages">
    <p v-if="load.forbidden.value" class="meta">Bạn không có quyền xem gói thầu liên quan.</p>
    <p v-else-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-else-if="load.loading.value" class="meta" aria-busy="true">Đang tải…</p>
    <p v-else-if="rows.length === 0" class="meta">Không có gói thầu liên quan.</p>
    <ul v-else class="rel">
      <li v-for="r in rows" :key="r.name">
        <router-link :to="`/vita/tender/kanban/${r.name}`">{{ r.tender_name }}</router-link>
        <BaseStatusPill :label="r.status" tone="info" />
        <span class="meta">Hạn đóng {{ formatDate(r.bid_close) }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); margin: 0; }
.rel { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.rel li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); }
</style>
