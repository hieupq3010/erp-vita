<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { describeError } from '../../core/apiError'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError } from '../../design-system/toast'
import CustomerSegments from './CustomerSegments.vue'
import { customersByTab, OWNERSHIP_LABEL, type CustomerOps } from './opsApi'

const COLUMNS = [
  { key: 'customer_name', label: 'Khách hàng' },
  { key: 'customer_type', label: 'Loại' },
  { key: 'tax_id', label: 'Mã số thuế' },
  { key: 'customer_group', label: 'Nhóm' },
  { key: 'owner_user', label: 'Người phụ trách' },
  { key: 'ownership', label: 'Sở hữu' },
  { key: 'care', label: 'Cần chăm' },
  { key: 'open_deals', label: 'Deal mở', align: 'right' as const },
]
const TABS = [
  { id: 'all', label: 'Tất cả' },
  { id: 'care', label: 'Cần chăm' },
  { id: 'mine', label: 'Của tôi' },
  { id: 'dealer', label: 'Đại lý' },
  { id: 'segments', label: 'Nhóm động' },
] as const
type TabId = (typeof TABS)[number]['id']
const router = useRouter()
const tab = ref<TabId>('all')
const rows = ref<CustomerOps[]>([])
const search = ref('')
const loading = ref(false)

async function load(): Promise<void> {
  if (tab.value === 'segments') return
  loading.value = true
  try {
    rows.value = await customersByTab(tab.value, search.value.trim())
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
watch(tab, () => void load())
onMounted(() => void load())
</script>

<template>
  <div class="bpage" data-testid="customer-list">
    <BasePageHeader title="Khách hàng" subtitle="Danh sách công ty theo phạm vi quyền của bạn. Mở một khách để xem deal, gói thầu, liên hệ, quyền sở hữu và đề nghị sửa dữ liệu nhạy cảm." />
    <div class="bchips" role="group" aria-label="Nhóm hiển thị">
      <button v-for="t in TABS" :key="t.id" type="button" class="bchip" :aria-pressed="tab === t.id" :data-testid="`ctab-${t.id}`" @click="tab = t.id">{{ t.label }}</button>
    </div>
    <CustomerSegments v-if="tab === 'segments'" />
    <template v-else>
      <BaseFilterBar v-model:search="search" placeholder="Tìm tên công ty hoặc mã số thuế…"><template #end><span class="hint">{{ rows.length }} khách</span></template></BaseFilterBar>
      <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: CustomerOps) => r.name" :loading="loading" clickable empty-title="Không có khách hàng phù hợp" @row-click="(r: CustomerOps) => router.push(`/vita/crm/customers/${encodeURIComponent(r.name)}`)">
        <template #cell-ownership="{ row }"><BaseStatusPill :label="OWNERSHIP_LABEL[row.ownership] ?? row.ownership" :tone="row.ownership === 'EXPIRED' ? 'danger' : row.ownership === 'EXPIRING' ? 'warning' : 'neutral'" /></template>
        <template #cell-care="{ row }">{{ row.care.join(', ') || '—' }}</template>
      </BaseDataTable>
    </template>
  </div>
</template>
