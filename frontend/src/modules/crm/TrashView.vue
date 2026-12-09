<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { describeError } from '../../core/apiError'
import { formatDate } from '../../core/format'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { purgeTrash, restoreTrash, trashList } from './wapi'
import type { TrashKind, TrashRow } from './wtypes'

const COLUMNS = [
  { key: 'kind', label: 'Loại' },
  { key: 'label', label: 'Tên' },
  { key: 'deleted_reason', label: 'Lý do xoá' },
  { key: 'deleted_by', label: 'Người xoá' },
  { key: 'deleted_at', label: 'Lúc xoá' },
  { key: 'actions', label: '' },
]
const KINDS: readonly { id: TrashKind | 'all'; label: string }[] = [
  { id: 'all', label: 'Tất cả' },
  { id: 'deal', label: 'Deal' },
  { id: 'lead', label: 'Lead' },
]
const kind = ref<TrashKind | 'all'>('all')
const rows = ref<TrashRow[]>([])
const loading = ref(false)
const purging = ref<TrashRow | null>(null)
const forbidden = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await trashList(kind.value)
    forbidden.value = false
  } catch (e) {
    forbidden.value = true
    toastError(describeError(e, 'Chỉ quản lý kinh doanh được xem thùng rác.'))
  } finally {
    loading.value = false
  }
}
watch(kind, () => void load())

async function restore(r: TrashRow): Promise<void> {
  try {
    await restoreTrash(r.kind, r.name)
    toastOk('Đã khôi phục')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không khôi phục được.'))
  }
}
async function purge(): Promise<void> {
  const r = purging.value
  purging.value = null
  if (r === null) return
  try {
    await purgeTrash(r.kind, r.name)
    toastOk('Đã xoá hẳn')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không xoá hẳn được.'))
  }
}
onMounted(() => void load())
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Thùng rác CRM" subtitle="Lead và deal đã xoá mềm. Khôi phục được; xoá hẳn không hoàn tác." />
    <div class="bchips" role="group" aria-label="Loại bản ghi">
      <button v-for="k in KINDS" :key="k.id" type="button" class="bchip" :aria-pressed="kind === k.id" @click="kind = k.id">{{ k.label }}</button>
    </div>
    <p v-if="forbidden" class="bnote error" role="alert">Bạn không có quyền xem thùng rác CRM.</p>
    <BaseDataTable v-else :columns="COLUMNS" :rows="rows" :row-key="(r: TrashRow) => `${r.kind}-${r.name}`" :loading="loading" empty-title="Thùng rác trống">
      <template #cell-kind="{ row }">{{ row.kind === 'deal' ? 'Deal' : 'Lead' }}</template>
      <template #cell-deleted_at="{ row }">{{ formatDate(row.deleted_at, true) }}</template>
      <template #cell-actions="{ row }">
        <button type="button" class="bbtn" @click="restore(row)">Khôi phục</button>
        <button type="button" class="bbtn danger" @click="purging = row">Xoá hẳn</button>
      </template>
    </BaseDataTable>
    <BaseConfirmModal :open="purging !== null" title="Xoá hẳn bản ghi" :message="`“${purging?.label ?? ''}” sẽ bị xoá vĩnh viễn và không thể khôi phục.`" confirm-label="Xoá hẳn" danger @confirm="purge" @cancel="purging = null" />
  </div>
</template>
