<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { describeError } from '../../core/apiError'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError } from '../../design-system/toast'
import { listCustomers } from './wapi'
import type { CustomerRow } from './wtypes'

const COLUMNS = [
  { key: 'customer_name', label: 'Khách hàng' },
  { key: 'customer_type', label: 'Loại' },
  { key: 'tax_id', label: 'Mã số thuế' },
  { key: 'customer_group', label: 'Nhóm' },
  { key: 'open_deals', label: 'Deal mở', align: 'right' as const },
]
const router = useRouter()
const rows = ref<CustomerRow[]>([])
const search = ref('')
const loading = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await listCustomers(search.value.trim())
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách khách hàng.'))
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
    <BasePageHeader title="Khách hàng" subtitle="Danh sách công ty. Mở một khách để xem deal, gói thầu, liên hệ và hồ sơ 360." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm tên công ty hoặc mã số thuế…"><template #end><span class="hint">{{ rows.length }} khách</span></template></BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: CustomerRow) => r.name" :loading="loading" clickable empty-title="Không có khách hàng phù hợp" @row-click="(r: CustomerRow) => router.push(`/vita/crm/customers/${encodeURIComponent(r.name)}`)" />
  </div>
</template>
