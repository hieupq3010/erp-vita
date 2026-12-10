<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../../core/apiError'
import { formatVnd } from '../../core/money'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import CustomerOpsPanel from './CustomerOpsPanel.vue'
import { customerTabs } from './wapi'
import type { ContactRow, CustomerTabs, DealRow, TenderRow } from './wtypes'

type Tab = 'deals' | 'tenders' | 'contacts'
const route = useRoute()
const router = useRouter()
const name = computed(() => String(route.params['name'] ?? ''))
const tab = ref<Tab>('deals')
const data = ref<CustomerTabs | null>(null)
const error = ref<string | null>(null)

const TABS: readonly { id: Tab; label: string }[] = [
  { id: 'deals', label: 'Deal' },
  { id: 'tenders', label: 'Gói thầu' },
  { id: 'contacts', label: 'Liên hệ' },
]
const count = (t: Tab): number => data.value?.[t].length ?? 0

onMounted(async () => {
  try {
    data.value = await customerTabs(name.value)
  } catch (e) {
    error.value = describeError(e, 'Không tải được hồ sơ khách hàng.')
  }
})
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Chi tiết khách hàng" :subtitle="name">
      <template #actions>
        <router-link class="bbtn" :to="{ path: '/vita/crm/customer360', query: { customer: name } }">Hồ sơ 360°</router-link>
      </template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-else-if="data === null" class="hint" role="status">Đang tải…</p>
    <template v-else>
      <div class="btabs" role="tablist" aria-label="Thông tin khách hàng">
        <button v-for="t in TABS" :id="`ct-${t.id}`" :key="t.id" type="button" class="btab" role="tab" :aria-selected="tab === t.id" :aria-controls="`ctp-${t.id}`" @click="tab = t.id">{{ t.label }} ({{ count(t.id) }})</button>
      </div>
      <div :id="`ctp-${tab}`" role="tabpanel" :aria-labelledby="`ct-${tab}`">
        <BaseDataTable v-if="tab === 'deals'" :columns="[{ key: 'title', label: 'Deal' }, { key: 'stage', label: 'Bước' }, { key: 'status', label: 'Trạng thái' }, { key: 'amount', label: 'Giá trị', align: 'right' }]" :rows="data.deals" :row-key="(r: DealRow) => r.name" clickable empty-title="Khách chưa có deal" @row-click="(r: DealRow) => router.push(`/vita/crm/deals/${encodeURIComponent(r.name)}`)">
          <template #cell-amount="{ row }">{{ formatVnd(row.amount) }}</template>
        </BaseDataTable>
        <BaseDataTable v-else-if="tab === 'tenders'" :columns="[{ key: 'tender_name', label: 'Gói thầu' }, { key: 'status', label: 'Trạng thái' }, { key: 'won_qty', label: 'SL trúng', align: 'right' }, { key: 'called_qty', label: 'SL đã gọi', align: 'right' }]" :rows="data.tenders" :row-key="(r: TenderRow) => r.name" empty-title="Chưa có gói thầu" empty-text="Cần bật module Thầu và MOQ để xem gói thầu của khách.">
          <template #cell-status="{ row }"><BaseStatusPill :status="row.status" /></template>
        </BaseDataTable>
        <BaseDataTable v-else :columns="[{ key: 'first_name', label: 'Người liên hệ' }, { key: 'phone', label: 'Điện thoại' }, { key: 'email', label: 'Email' }]" :rows="data.contacts" :row-key="(r: ContactRow) => r.name" empty-title="Chưa có liên hệ" />
      </div>
      <CustomerOpsPanel :customer="name" />
    </template>
  </div>
</template>
