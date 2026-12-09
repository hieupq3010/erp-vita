<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { describeError } from '../../core/apiError'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError } from '../../design-system/toast'
import { listContacts } from './wapi'
import type { ContactRow } from './wtypes'

const COLUMNS = [
  { key: 'first_name', label: 'Người liên hệ' },
  { key: 'customer', label: 'Khách hàng' },
  { key: 'phone', label: 'Điện thoại' },
  { key: 'email', label: 'Email' },
]
const rows = ref<ContactRow[]>([])
const search = ref('')
const loading = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await listContacts(search.value.trim())
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách liên hệ.'))
  } finally {
    loading.value = false
  }
}
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load(), 250)
})
onMounted(() => void load())
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Liên hệ" subtitle="Người liên hệ của khách hàng." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm tên, điện thoại, email…"><template #end><span class="hint">{{ rows.length }} liên hệ</span></template></BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: ContactRow) => r.name" :loading="loading" empty-title="Không có liên hệ phù hợp" />
  </div>
</template>
