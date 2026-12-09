<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { session } from '../../core/session'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { usePageAction } from '../../design-system/shellState'
import { listLeads } from './api'
import { LEAD_STATUS_LABEL } from './logic'
import type { LeadRow } from './types'
import { createLead } from './wapi'

type Kind = 'dang_mo' | 'cua_toi' | 'tat_ca'
const KINDS: readonly { id: Kind; label: string }[] = [
  { id: 'dang_mo', label: 'Đang mở' },
  { id: 'cua_toi', label: 'Của tôi' },
  { id: 'tat_ca', label: 'Tất cả' },
]
const COLUMNS = [
  { key: 'lead_name', label: 'Lead' },
  { key: 'company_name', label: 'Công ty' },
  { key: 'mobile_no', label: 'Điện thoại' },
  { key: 'source', label: 'Nguồn' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'score', label: 'Điểm', align: 'right' as const },
]

const router = useRouter()
const route = useRoute()
const kind = ref<Kind>('dang_mo')
const search = ref('')
const rows = ref<LeadRow[]>([])
const loading = ref(false)
const drawer = ref(false)
const form = ref<Record<string, string>>({ lead_name: '', company_name: '', mobile_no: '', email_id: '', city: '', source: '' })
const saving = ref(false)
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_crm', 'create'))

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await listLeads(kind.value, search.value.trim())
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách lead.'))
  } finally {
    loading.value = false
  }
}
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(timer)
  timer = setTimeout(() => void load(), 250)
})
watch(kind, () => void load())

async function save(): Promise<void> {
  saving.value = true
  try {
    const r = await createLead({ ...form.value })
    toastOk('Đã tạo lead')
    drawer.value = false
    void router.push(`/vita/crm/leads/${encodeURIComponent(r.name)}`)
  } catch (e) {
    toastError(describeError(e, 'Không tạo được lead.'))
  } finally {
    saving.value = false
  }
}

if (canCreate.value) usePageAction({ label: 'Tạo lead', run: () => (drawer.value = true) })
onMounted(() => {
  void load()
  if (route.query['new'] === '1' && canCreate.value) drawer.value = true
})
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Lead" subtitle="Danh sách lead theo vai trò. Chọn một dòng để xem chi tiết và chuyển thành khách hàng." />
    <BaseFilterBar v-model:search="search" placeholder="Tìm tên, công ty, điện thoại, email…">
      <div class="bchips" role="group" aria-label="Bộ lọc lead">
        <button v-for="k in KINDS" :key="k.id" type="button" class="bchip" :aria-pressed="kind === k.id" @click="kind = k.id">{{ k.label }}</button>
      </div>
      <template #end><span class="hint">{{ rows.length }} lead</span></template>
    </BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: LeadRow) => r.name" :loading="loading" clickable empty-title="Không có lead phù hợp" @row-click="(r: LeadRow) => router.push(`/vita/crm/leads/${encodeURIComponent(r.name)}`)">
      <template #cell-status="{ row }"><BaseStatusPill :label="LEAD_STATUS_LABEL[row.status] ?? row.status" :tone="row.status === 'Converted' ? 'success' : row.status === 'Do Not Contact' || row.status === 'Lost Quotation' ? 'danger' : 'info'" /></template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="drawer" title="Tạo lead" @close="drawer = false">
      <form id="lead-form" class="bform" novalidate @submit.prevent="save">
        <div class="bfield full"><label for="lf-name">Tên người liên hệ</label><input id="lf-name" v-model="form['lead_name']" required /></div>
        <div class="bfield full"><label for="lf-co">Công ty / đơn vị</label><input id="lf-co" v-model="form['company_name']" /></div>
        <div class="bfield"><label for="lf-ph">Điện thoại</label><input id="lf-ph" v-model="form['mobile_no']" inputmode="tel" /></div>
        <div class="bfield"><label for="lf-em">Email</label><input id="lf-em" v-model="form['email_id']" type="email" /></div>
        <div class="bfield"><label for="lf-city">Tỉnh / thành</label><input id="lf-city" v-model="form['city']" /></div>
        <div class="bfield"><label for="lf-src">Nguồn</label><input id="lf-src" v-model="form['source']" /></div>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="drawer = false">Hủy</button>
        <button type="submit" form="lead-form" class="bbtn primary" :disabled="saving">Lưu lead</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>
