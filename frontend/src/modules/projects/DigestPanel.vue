<script setup lang="ts">
import { computed } from 'vue'
import { formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { myDigest } from './tasksApi'
import { sumDigest } from './tasksLogic'

const load = useAsync(() => myDigest(), 'Không tải được bản tin việc.')
const total = computed(() => (load.data.value ? sumDigest(load.data.value) : 0))
const blocks = computed(() => {
  const d = load.data.value
  if (!d) return []
  return [
    { key: 'overdue', label: 'Quá hạn', tone: 'danger' as const, rows: d.overdue },
    { key: 'today', label: 'Đến hạn hôm nay', tone: 'warning' as const, rows: d.today },
    { key: 'tomorrow', label: 'Đến hạn ngày mai', tone: 'info' as const, rows: d.tomorrow },
  ].filter((b) => b.rows.length > 0)
})
</script>

<template>
  <section class="digest" aria-label="Bản tin việc 07:00" data-testid="digest-panel">
    <header>
      <strong>Bản tin việc hôm nay</strong>
      <span v-if="load.data.value" class="muted">{{ formatDate(load.data.value.date) }}</span>
      <router-link class="bbtn ghost" to="/vita/projects/digest">Xem bản tin 07:00</router-link>
    </header>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <p v-else-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-else-if="total === 0" class="muted">Không có việc quá hạn hoặc đến hạn hôm nay, ngày mai.</p>
    <div v-else class="blocks">
      <div v-for="b in blocks" :key="b.key">
        <BaseStatusPill :label="`${b.label} (${b.rows.length})`" :tone="b.tone" />
        <ul>
          <li v-for="r in b.rows" :key="r.name">
            <router-link :to="`/vita/projects/task/${r.name}`">{{ r.title }}</router-link>
            <span class="muted">{{ formatDate(r.due_date) }}</span>
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>

<style scoped>
.digest { border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12); margin-bottom: var(--space-12); }
header { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-8); margin-bottom: var(--space-8); }
header .bbtn { margin-left: auto; }
.muted { color: var(--color-text-muted); font-size: var(--font-size-12); }
.blocks { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: var(--space-12); }
ul { list-style: none; margin: var(--space-6) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
li { display: flex; justify-content: space-between; gap: var(--space-8); font-size: var(--font-size-13); }
</style>
