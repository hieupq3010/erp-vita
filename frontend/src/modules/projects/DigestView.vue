<script setup lang="ts">
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import DigestPanel from './DigestPanel.vue'
import { latestDigest } from './tasksApi'

const load = useAsync(() => latestDigest(), 'Không tải được bản tin.')
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage narrow" data-testid="digest-page">
    <BasePageHeader eyebrow="Việc" title="Bản tin việc 07:00" subtitle="Mỗi sáng 07:00 hệ thống gửi việc quá hạn, đến hạn hôm nay và ngày mai">
      <template #actions><router-link class="bbtn" to="/vita/projects/my">Việc của tôi</router-link></template>
    </BasePageHeader>
    <DigestPanel />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <div v-else-if="!load.data.value" class="bempty"><strong>Chưa có bản tin nào được gửi cho bạn</strong>Bản tin chỉ được tạo khi bạn có việc quá hạn hoặc đến hạn.</div>
    <section v-else aria-label="Bản tin gần nhất">
      <h2 class="h">Bản tin ngày {{ formatDate(load.data.value.date) }}</h2>
      <div class="pills">
        <BaseStatusPill :label="`Quá hạn ${load.data.value.overdue}`" tone="danger" />
        <BaseStatusPill :label="`Hôm nay ${load.data.value.due_today}`" tone="warning" />
        <BaseStatusPill :label="`Ngày mai ${load.data.value.due_tomorrow}`" tone="info" />
      </div>
      <pre class="body">{{ load.data.value.body }}</pre>
    </section>
  </div>
</template>

<style scoped>
.h { font-size: var(--font-size-14); margin: 0 0 var(--space-8); }
.pills { display: flex; flex-wrap: wrap; gap: var(--space-6); margin-bottom: var(--space-8); }
.body { white-space: pre-wrap; font: inherit; font-size: var(--font-size-13); color: var(--color-text-body); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12); }
</style>
