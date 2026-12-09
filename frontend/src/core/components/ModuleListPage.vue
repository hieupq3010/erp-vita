<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ColumnDef } from '../docConfig'
import { statusInfo } from '../status'
import CellValue from './CellValue.vue'
import TabList from './TabList.vue'

type Row = Readonly<Record<string, unknown>>

const props = defineProps<{
  title: string
  rows: readonly Row[]
  columns: readonly ColumnDef[]
  statusFilters: readonly string[]
  searchKeys: readonly string[]
  loading: boolean
  error: string | null
  emptyText: string
  tabs: readonly { id: string; label: string }[]
  activeTab: string
  createTo: string | null
  createLabel: string
  canExport: boolean
  rowTo: (row: Row) => string
  /** Bấm tên dòng mở ngăn trượt thay vì chuyển trang. */
  peek?: boolean
}>()
const emit = defineEmits<{ 'update:activeTab': [id: string]; retry: []; export: [rows: readonly Row[]]; open: [row: Row] }>()

const search = ref('')
const status = ref('')
const searchId = 'list-search'

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase()
  return props.rows.filter((r) => {
    if (status.value !== '' && String(r['status'] ?? '') !== status.value) return false
    if (q === '') return true
    return props.searchKeys.some((k) => String(r[k] ?? '').toLowerCase().includes(q))
  })
})
const first = computed(() => props.columns[0])
const rest = computed(() => props.columns.slice(1))
function peekClick(e: MouseEvent, r: Row): void {
  if (!props.peek || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return
  e.preventDefault()
  emit('open', r)
}
const filtering = computed(() => search.value.trim() !== '' || status.value !== '')
</script>

<template>
  <section aria-labelledby="list-title" data-testid="module-list">
    <div class="page-head">
      <h1 id="list-title">{{ title }}</h1>
      <div class="page-actions">
        <slot name="actions" />
        <button v-if="canExport" type="button" class="btn" data-testid="export-btn" :disabled="filtered.length === 0" @click="emit('export', filtered)">Xuất CSV</button>
        <router-link v-if="createTo" :to="createTo" class="btn primary" data-testid="create-btn">{{ createLabel }}</router-link>
      </div>
    </div>

    <TabList v-if="tabs.length > 1" :tabs="tabs" :model-value="activeTab" label="Nguồn danh sách" @update:model-value="emit('update:activeTab', $event)" />

    <div class="toolbar" role="search">
      <div class="field search">
        <label :for="searchId">Tìm kiếm</label>
        <input :id="searchId" v-model="search" type="search" autocomplete="off" placeholder="Mã, tên, đối tác…" name="q" spellcheck="false" data-testid="list-search" />
      </div>
      <div v-if="statusFilters.length > 0" class="chips" role="group" aria-label="Lọc theo trạng thái">
        <button type="button" class="chip" :aria-pressed="status === ''" data-testid="chip-all" @click="status = ''">Tất cả</button>
        <button v-for="s in statusFilters" :key="s" type="button" class="chip" :aria-pressed="status === s" :data-chip="s" @click="status = status === s ? '' : s">
          {{ statusInfo(s).label }}
        </button>
      </div>
    </div>

    <div role="tabpanel" :aria-busy="loading">
      <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…" data-testid="list-loading"><i /><i /><i /></div>
      <div v-else-if="error" class="state error" role="alert" data-testid="list-error">
        <p>{{ error }}</p>
        <button type="button" class="btn" @click="emit('retry')">Thử lại</button>
      </div>
      <p v-else-if="filtered.length === 0" class="state" data-testid="list-empty">{{ filtering ? 'Không có kết quả phù hợp bộ lọc.' : emptyText }}</p>
      <template v-else>
        <table class="data-table" data-testid="list-table">
          <caption class="visually-hidden">{{ title }}</caption>
          <thead>
            <tr><th v-for="c in columns" :key="c.key" scope="col" :class="{ num: c.format === 'money' }">{{ c.label }}</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in filtered" :key="String(r['name'])" data-testid="list-row">
              <td v-for="(c, i) in columns" :key="c.key" :class="{ num: c.format === 'money' }">
                <router-link v-if="i === 0" v-slot="{ href }" custom :to="rowTo(r)">
                  <a :href="href" :data-row-link="String(r['name'])" @click="peekClick($event, r)"><CellValue :column="c" :row="r" /></a>
                </router-link>
                <CellValue v-else :column="c" :row="r" />
              </td>
            </tr>
          </tbody>
        </table>
        <ul class="cards" data-testid="list-cards" :aria-label="title">
          <li v-for="r in filtered" :key="String(r['name'])" data-testid="list-card">
            <router-link v-if="first" v-slot="{ href }" custom :to="rowTo(r)">
              <a :href="href" class="card-title" @click="peekClick($event, r)"><CellValue :column="first" :row="r" /></a>
            </router-link>
            <dl>
              <template v-for="c in rest" :key="c.key">
                <dt>{{ c.label }}</dt>
                <dd><CellValue :column="c" :row="r" /></dd>
              </template>
            </dl>
          </li>
        </ul>
      </template>
    </div>
  </section>
</template>
