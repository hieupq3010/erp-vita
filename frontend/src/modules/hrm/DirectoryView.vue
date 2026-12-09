<script setup lang="ts">
import { computed, ref } from 'vue'
import { can } from '../../core/access'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fold, toCsv } from '../../core/format'
import { session } from '../../core/session'
import BaseAvatar from '../../design-system/BaseAvatar.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastOk } from '../../design-system/toast'
import { fetchEmployees } from './api'
import { toPerson, type Person } from './employees'
import PersonDrawer from './PersonDrawer.vue'
import { useLoad } from './useLoad'

const COLUMNS: TableColumn[] = [
  { key: 'name', label: 'Họ và tên' },
  { key: 'designation', label: 'Chức danh' },
  { key: 'department', label: 'Phòng ban' },
  { key: 'email', label: 'Liên hệ' },
  { key: 'status', label: 'Trạng thái' },
]

const load = useLoad(async () => (await fetchEmployees()).map(toPerson), 'Không tải được danh bạ nhân sự.')
const q = ref('')
const dept = ref('')
const status = ref('')
const picked = ref<string | null>(null)

const people = computed(() => load.data.value ?? [])
const departments = computed(() => [...new Set(people.value.map((p) => p.department).filter((d) => d !== ''))].sort())
const statuses = computed(() => [...new Set(people.value.map((p) => p.status).filter((d) => d !== ''))].sort())
const rows = computed(() => {
  const n = fold(q.value.trim())
  return people.value.filter(
    (p) => (dept.value === '' || p.department === dept.value) && (status.value === '' || p.status === status.value) && (n === '' || fold(`${p.name} ${p.id} ${p.designation} ${p.department} ${p.email}`).includes(n)),
  )
})
const current = computed<Person | null>(() => people.value.find((p) => p.id === picked.value) ?? null)
const manager = computed<Person | null>(() => people.value.find((p) => p.id === current.value?.reportsTo) ?? null)
const canExport = computed(() => session.data !== null && can(session.data, 'mod_hrm', 'export'))

function exportCsv(): void {
  const csv = toCsv(rows.value.map((p) => ({ ...p })), [{ key: 'id', label: 'Mã' }, ...COLUMNS])
  const url = URL.createObjectURL(new Blob([`﻿${csv}`], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'danh-ba-nhan-su.csv'
  a.click()
  URL.revokeObjectURL(url)
  toastOk(`Đã xuất ${rows.value.length} nhân sự.`)
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="directory">
    <BasePageHeader eyebrow="Nhân sự" title="Danh bạ nhân sự" :subtitle="load.data.value ? `${rows.length}/${people.length} nhân sự` : ''">
      <template #actions>
        <router-link to="/vita/hrm/org" class="bbtn">Sơ đồ tổ chức</router-link>
        <button v-if="canExport" type="button" class="bbtn" :disabled="rows.length === 0" @click="exportCsv">Xuất CSV</button>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <BaseFilterBar v-model:search="q" placeholder="Tìm tên, chức danh, phòng ban…">
      <select v-model="dept" aria-label="Lọc theo phòng ban">
        <option value="">Mọi phòng ban</option>
        <option v-for="d in departments" :key="d" :value="d">{{ d }}</option>
      </select>
      <select v-model="status" aria-label="Lọc theo trạng thái">
        <option value="">Mọi trạng thái</option>
        <option v-for="s in statuses" :key="s" :value="s">{{ s }}</option>
      </select>
    </BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: Person) => r.id" :loading="load.loading.value" clickable empty-title="Không có nhân sự phù hợp" empty-text="Thử bỏ bớt bộ lọc hoặc đổi từ khóa." @row-click="(r: Person) => (picked = r.id)">
      <template #cell-name="{ row }">
        <span style="display: inline-flex; align-items: center; gap: var(--space-8)"><BaseAvatar :name="row.name" :size="28" /><strong>{{ row.name }}</strong></span>
      </template>
      <template #cell-status="{ row }"><BaseStatusPill :label="row.status || '—'" :tone="row.status === 'Active' ? 'success' : 'neutral'" /></template>
    </BaseDataTable>
    <PersonDrawer :person="current" :manager="manager" @close="picked = null" @pick="(id: string) => (picked = id)" />
  </div>
</template>
