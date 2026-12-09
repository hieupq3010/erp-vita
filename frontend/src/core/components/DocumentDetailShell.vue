<script setup lang="ts">
import TabList from './TabList.vue'
import StatusBadge from './StatusBadge.vue'

defineProps<{
  title: string
  subtitle: string
  status: string
  backTo: string
  backLabel: string
  tabs: readonly { id: string; label: string }[]
  activeTab: string
  /** Trong ngăn trượt: bỏ đường dẫn quay lại và xếp cột phụ xuống dưới. */
  embedded?: boolean | undefined
}>()
const emit = defineEmits<{ 'update:activeTab': [id: string] }>()
</script>

<template>
  <article class="detail-wrap" :class="{ embedded }" data-testid="doc-detail">
    <router-link v-if="!embedded" :to="backTo" class="crumb">&larr; {{ backLabel }}</router-link>
    <div class="detail" :class="{ stacked: embedded }">
      <div class="detail-main">
        <header class="detail-head">
          <h1>{{ title }}</h1>
          <StatusBadge :status="status" />
          <span class="hint">{{ subtitle }}</span>
          <span class="page-actions no-print"><slot name="toolbar" /></span>
        </header>
        <div v-if="$slots['actions']" class="panel"><slot name="actions" /></div>
        <TabList v-if="tabs.length > 1" :tabs="tabs" :model-value="activeTab" label="Phần chứng từ" @update:model-value="emit('update:activeTab', $event)" />
        <section class="panel" role="tabpanel" :aria-label="tabs.find((t) => t.id === activeTab)?.label ?? title">
          <slot :name="`tab-${activeTab}`" />
        </section>
      </div>
      <aside class="detail-side no-print" aria-label="Lịch sử và ghi chú"><slot name="side" /></aside>
    </div>
  </article>
</template>
