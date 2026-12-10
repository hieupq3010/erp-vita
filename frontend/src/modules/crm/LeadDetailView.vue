<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import NotesThread from '../../core/components/NotesThread.vue'
import SeenChip from '../../core/components/SeenChip.vue'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import LeadOpsPanel from './LeadOpsPanel.vue'
import { convertLead, setLeadStatus, simulateConvert } from './api'
import { LEAD_STATUSES, LEAD_STATUS_LABEL, PIPELINES } from './logic'
import type { ConvertOptions, ConvertResult } from './types'
import { getLead, softDelete, updateLead } from './wapi'
import type { LeadDetail } from './wtypes'

const route = useRoute()
const router = useRouter()
const name = computed(() => String(route.params['name'] ?? ''))
const data = ref<LeadDetail | null>(null)
const edit = ref<Record<string, string>>({})
const loading = ref(true)
const error = ref<string | null>(null)
const busy = ref(false)

const convertOpen = ref(false)
const sim = ref<ConvertResult | null>(null)
const pipeline = ref<string>(PIPELINES[0])
const withDeal = ref(true)
const deleteOpen = ref(false)
const deleteReason = ref('')

const lead = computed(() => data.value?.lead ?? {})
const isOpen = computed(() => lead.value['open'] === '1')
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_crm', 'write'))
const canDelete = computed(() => session.data !== null && can(session.data, 'mod_crm', 'delete'))
const FIELDS: readonly { key: string; label: string }[] = [
  { key: 'lead_name', label: 'Người liên hệ' },
  { key: 'company_name', label: 'Công ty' },
  { key: 'mobile_no', label: 'Điện thoại' },
  { key: 'email_id', label: 'Email' },
  { key: 'city', label: 'Tỉnh / thành' },
  { key: 'source', label: 'Nguồn' },
  { key: 'tax_id', label: 'Mã số thuế' },
]

async function load(): Promise<void> {
  loading.value = true
  try {
    data.value = await getLead(name.value)
    edit.value = Object.fromEntries(FIELDS.map((f) => [f.key, data.value?.lead[f.key] ?? '']))
    error.value = null
  } catch (e) {
    error.value = describeError(e, 'Không tải được lead.')
  } finally {
    loading.value = false
  }
}

async function run(fn: () => Promise<void>, ok: string): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    await load()
  } catch (e) {
    toastError(describeError(e, 'Thao tác thất bại.'))
  } finally {
    busy.value = false
  }
}

const save = (): Promise<void> => run(async () => void (await updateLead(name.value, edit.value)), 'Đã lưu lead')
const changeStatus = (e: Event): Promise<void> =>
  run(async () => void (await setLeadStatus(name.value, (e.target as HTMLSelectElement).value)), 'Đã đổi trạng thái')

function opts(force: boolean, link: string): ConvertOptions {
  return { with_deal: withDeal.value, pipeline: withDeal.value ? pipeline.value : '', force_create: force, link_customer_id: link, want_quotation: false, want_contract: false }
}

async function openConvert(): Promise<void> {
  convertOpen.value = true
  sim.value = null
  try {
    sim.value = await simulateConvert(name.value, opts(false, ''))
  } catch (e) {
    toastError(describeError(e, 'Không kiểm tra được trùng khách.'))
  }
}

async function doConvert(force: boolean, link: string): Promise<void> {
  busy.value = true
  try {
    const r = await convertLead(name.value, opts(force, link))
    if (r.status === 'DUPLICATES') {
      sim.value = r
      return
    }
    toastOk(r.status === 'CREATE' ? `Đã chuyển đổi: khách ${r.customer ?? ''}${r.deal ? `, deal ${r.deal}` : ''}` : 'Lead đã được chuyển đổi trước đó')
    convertOpen.value = false
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không chuyển đổi được.'))
  } finally {
    busy.value = false
  }
}

async function doDelete(): Promise<void> {
  busy.value = true
  try {
    await softDelete('lead', name.value, deleteReason.value)
    toastOk('Đã chuyển lead vào thùng rác')
    void router.push('/vita/crm/leads')
  } catch (e) {
    toastError(describeError(e, 'Không xoá được lead.'))
  } finally {
    busy.value = false
    deleteOpen.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Chi tiết lead" :subtitle="lead['lead_name'] ?? ''">
      <template #actions>
        <button v-if="canWrite && isOpen" type="button" class="bbtn primary" :disabled="busy" @click="openConvert">Chuyển thành khách hàng</button>
        <button v-if="canDelete" type="button" class="bbtn danger" :disabled="busy" @click="deleteOpen = true">Xoá lead</button>
      </template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-else-if="loading" class="hint" role="status">Đang tải…</p>
    <template v-else>
      <p class="hint">
        <BaseStatusPill :label="LEAD_STATUS_LABEL[lead['status'] ?? ''] ?? lead['status'] ?? ''" tone="info" /> Điểm {{ lead['score'] }} ({{ lead['band'] }}) · phụ trách {{ lead['lead_owner'] || '—' }}
      </p>
      <SeenChip ref-doctype="Vita Lead" :ref-name="name" />
      <p v-if="data?.conversion" class="bnote">
        Đã chuyển đổi thành khách <router-link :to="`/vita/crm/customers/${encodeURIComponent(data.conversion.customer)}`">{{ data.conversion.customer }}</router-link>
        <template v-if="data.conversion.deal">, deal <router-link :to="`/vita/crm/deals/${encodeURIComponent(data.conversion.deal)}`">{{ data.conversion.deal }}</router-link></template>.
      </p>
      <form class="bform" novalidate @submit.prevent="save">
        <div v-for="f in FIELDS" :key="f.key" class="bfield">
          <label :for="`ld-${f.key}`">{{ f.label }}</label>
          <input :id="`ld-${f.key}`" v-model="edit[f.key]" :disabled="!canWrite || lead['status'] === 'Converted'" />
        </div>
        <div v-if="canWrite && lead['status'] !== 'Converted'" class="bfield">
          <label for="ld-status">Trạng thái</label>
          <select id="ld-status" :value="lead['status']" :disabled="busy" @change="changeStatus">
            <option v-for="s in LEAD_STATUSES.filter((x) => x !== 'Converted')" :key="s" :value="s">{{ LEAD_STATUS_LABEL[s] }}</option>
          </select>
        </div>
        <div v-if="canWrite && lead['status'] !== 'Converted'" class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy">Lưu thay đổi</button></div></div>
      </form>
      <LeadOpsPanel :key="`${name}-${lead['lead_owner'] ?? ''}`" :name="name" :tags="lead['tags'] ?? ''" :owner="lead['lead_owner'] ?? ''" :escalation="Number(lead['escalation_level'] ?? 0)" :open="isOpen" @changed="load" />
      <NotesThread ref-doctype="Vita Lead" :ref-name="name" />
    </template>

    <BaseSlideOverDrawer :open="convertOpen" title="Chuyển thành khách hàng" @close="convertOpen = false">
      <div class="bform">
        <div class="bfield full"><label><input v-model="withDeal" type="checkbox" /> Tạo deal kèm theo</label></div>
        <div v-if="withDeal" class="bfield full">
          <label for="cv-pipe">Luồng bán hàng</label>
          <select id="cv-pipe" v-model="pipeline" @change="openConvert"><option v-for="p in PIPELINES" :key="p" :value="p">{{ p }}</option></select>
        </div>
      </div>
      <p v-if="sim === null" class="hint" role="status">Đang kiểm tra trùng khách…</p>
      <p v-else-if="sim.status === 'ALREADY_CONVERTED'" class="bnote">Lead này đã được chuyển đổi trước đó.</p>
      <template v-else-if="sim.status === 'DUPLICATES'">
        <p class="bnote error" role="alert">Có thể trùng với khách đã có (so tên chuẩn hóa, 9 số cuối SĐT, mã số thuế):</p>
        <ul class="bchips">
          <li v-for="d in sim.duplicates" :key="d.party_id" style="list-style: none">
            <strong>{{ d.party_id }}</strong> <span class="hint">{{ d.reasons.join(', ') }}</span>
            <button type="button" class="bbtn" :disabled="busy" @click="doConvert(false, d.party_id)">Gắn vào khách này</button>
          </li>
        </ul>
      </template>
      <p v-else class="hint">Không phát hiện khách trùng. Hệ thống sẽ tạo khách hàng mới{{ withDeal ? ' và deal' : '' }}.</p>
      <template #footer>
        <button type="button" class="bbtn" @click="convertOpen = false">Đóng</button>
        <button v-if="sim?.status === 'DUPLICATES'" type="button" class="bbtn danger" :disabled="busy" @click="doConvert(true, '')">Vẫn tạo khách hàng mới</button>
        <button v-else-if="sim?.status === 'CREATE'" type="button" class="bbtn primary" :disabled="busy" @click="doConvert(false, '')">Chuyển đổi</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="deleteOpen" title="Xoá lead" @close="deleteOpen = false">
      <div class="bfield full"><label for="dl-reason">Lý do xoá (bắt buộc)</label><textarea id="dl-reason" v-model="deleteReason" rows="3" /></div>
      <p class="hint">Lead được chuyển vào thùng rác CRM, có thể khôi phục.</p>
      <template #footer>
        <button type="button" class="bbtn" @click="deleteOpen = false">Hủy</button>
        <button type="button" class="bbtn danger" :disabled="busy || deleteReason.trim().length < 3" @click="doDelete">Chuyển vào thùng rác</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>
