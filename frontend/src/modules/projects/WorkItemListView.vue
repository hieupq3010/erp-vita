<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'
import { board as loadBoard, counters as loadCounters } from './api'
import { COLUMN_LABEL, filterItems, progressTone, sortByUrgency } from './logic'
import type { Counters, WorkItem } from './types'

const items = ref<WorkItem[]>([])
const counts = ref<Counters | null>(null)
const q = ref('')
const onlyOverdue = ref(false)
const loading = ref(false)
const error = ref<string | null>(null)

const rows = computed(() => sortByUrgency(filterItems(items.value, q.value, onlyOverdue.value)))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [b, c] = await Promise.all([loadBoard(''), loadCounters()])
    items.value = b.items
    counts.value = c
  } catch (e) {
    error.value = isForbidden(e) ? 'Bạn không có quyền xem danh sách việc.' : describeError(e, 'Không tải được danh sách việc.')
  } finally {
    loading.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <section aria-labelledby="list-h">
    <header class="page-head">
      <h1 id="list-h">Danh sách việc</h1>
      <div class="head-actions">
        <label class="field">
          <span class="hint">Tìm</span>
          <input v-model="q" type="search" placeholder="Tên việc hoặc người làm" />
        </label>
        <label class="field">
          <input v-model="onlyOverdue" type="checkbox" />
          <span>Chỉ quá hạn</span>
        </label>
      </div>
    </header>

    <p v-if="counts" class="hint" data-testid="counters">
      Đang mở {{ counts.open }} · Quá hạn {{ counts.overdue }} · Hạn hôm nay {{ counts.due_today }} · Chờ tôi duyệt {{ counts.waiting_my_review }}
    </p>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <table v-else class="tbl" data-testid="work-list">
      <caption class="sr-only">Danh sách việc</caption>
      <thead>
        <tr><th scope="col">Việc</th><th scope="col">Người làm</th><th scope="col">Cột</th><th scope="col">Hạn</th><th scope="col">Tiến độ</th></tr>
      </thead>
      <tbody>
        <tr v-for="it in rows" :key="it.name">
          <td data-label="Việc">{{ it.title }}<span v-if="it.overdue" class="late"> · Quá hạn</span></td>
          <td data-label="Người làm">{{ it.assignee ?? '' }}</td>
          <td data-label="Cột">{{ it.column ? COLUMN_LABEL[it.column] : 'Đã hủy' }}</td>
          <td data-label="Hạn">{{ it.due_date ?? '' }}</td>
          <td data-label="Tiến độ" :data-tone="progressTone(it.progress)">{{ it.progress }}%</td>
        </tr>
        <tr v-if="rows.length === 0"><td colspan="5" class="hint">Không có việc phù hợp.</td></tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
.tbl { width: 100%; border-collapse: collapse; }
.tbl th, .tbl td { text-align: left; padding: var(--space-6) var(--space-8); border-bottom: 1px solid var(--color-border-subtle); }
.late { color: var(--color-semantic-danger-text); }
.field { display: inline-flex; align-items: center; gap: var(--space-6); }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media (max-width: 768px) {
  .tbl thead { display: none; }
  .tbl tr { display: block; border-bottom: 1px solid var(--color-border-subtle); padding: var(--space-6) 0; }
  .tbl td { display: flex; justify-content: space-between; border: 0; }
  .tbl td::before { content: attr(data-label); color: var(--color-text-muted); }
}
</style>
