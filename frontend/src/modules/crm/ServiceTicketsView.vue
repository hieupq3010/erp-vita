<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../../core/access'
import { session } from '../../core/session'
import { describeError } from '../../core/apiError'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseField from '../../design-system/BaseField.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { createTicket, getTicket, listTickets, setTicketStatus, TICKET_PRIORITIES, TICKET_STATES, TICKET_TYPES, type Ticket } from './opsApi'

const COLUMNS = [
  { key: 'name', label: 'Mã' },
  { key: 'subject', label: 'Nội dung' },
  { key: 'customer', label: 'Khách hàng' },
  { key: 'ticket_type', label: 'Loại' },
  { key: 'priority', label: 'Ưu tiên' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'technician', label: 'Kỹ thuật viên' },
]
const SCOPES = [
  { id: 'all', label: 'Tất cả' },
  { id: 'opened', label: 'Tôi tạo' },
  { id: 'mine', label: 'Được giao cho tôi' },
] as const
const blank = () => ({ customer: '', subject: '', ticket_type: 'REPAIR', priority: 'NORMAL', device: '', scheduled_on: '', description: '' })
const route = useRoute()
const scope = ref<(typeof SCOPES)[number]['id']>('all')
const rows = ref<Ticket[]>([])
const loading = ref(false)
const open = ref<Ticket | null>(null)
const creating = ref(false)
const form = ref(blank())
const tech = ref('')
const resolution = ref('')
const busy = ref(false)
const err = ref('')
const isManager = computed(() => session.data !== null && can(session.data, 'mod_crm', 'approve'))
// Chỉ quản lý giao/đóng phiếu (server cũng chặn); kỹ thuật viên chỉ thấy các bước xử lý.
const nextStates = computed(() => (open.value?.next ?? []).filter((s) => isManager.value || (s !== 'CLOSED' && s !== 'ASSIGNED' && s !== 'CANCELLED')))

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await listTickets(scope.value)
    err.value = ''
  } catch (e) {
    err.value = describeError(e, 'Không tải được phiếu kỹ thuật.')
  } finally {
    loading.value = false
  }
}
watch(scope, () => void load())

async function show(name: string): Promise<void> {
  try {
    open.value = await getTicket(name)
    tech.value = open.value.technician
    resolution.value = open.value.resolution
  } catch (e) {
    toastError(describeError(e, 'Không mở được phiếu.'))
  }
}
async function save(): Promise<void> {
  busy.value = true
  try {
    const t = await createTicket({ ...form.value })
    toastOk(`Đã tạo phiếu ${t.name}`)
    creating.value = false
    form.value = blank()
    await load()
    await show(t.name)
  } catch (e) {
    toastError(describeError(e, 'Không tạo được phiếu.'))
  } finally {
    busy.value = false
  }
}
async function move(status: string): Promise<void> {
  if (open.value === null) return
  busy.value = true
  try {
    open.value = await setTicketStatus(open.value.name, status, tech.value, resolution.value)
    toastOk(`Phiếu chuyển sang ${TICKET_STATES[status] ?? status}`)
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không đổi được trạng thái.'))
  } finally {
    busy.value = false
  }
}
onMounted(async () => {
  await load()
  const q = route.query.open
  if (typeof q === 'string' && q !== '') await show(q)
})
</script>

<template>
  <div class="bpage" data-testid="service-tickets">
    <BasePageHeader title="Phiếu kỹ thuật" subtitle="Lắp đặt, sửa chữa, bảo trì thiết bị đã bán. Chỉ quản lý giao việc và đóng phiếu.">
      <template #actions><button type="button" class="bbtn primary" data-testid="ticket-new" @click="creating = true">Tạo phiếu</button></template>
    </BasePageHeader>
    <div class="bchips" role="group" aria-label="Phạm vi">
      <button v-for="s in SCOPES" :key="s.id" type="button" class="bchip" :aria-pressed="scope === s.id" @click="scope = s.id">{{ s.label }}</button>
    </div>
    <p v-if="err" class="bnote error" role="alert">{{ err }}</p>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: Ticket) => r.name" :loading="loading" empty-title="Chưa có phiếu kỹ thuật" @row-click="(r: Ticket) => show(r.name)">
      <template #cell-ticket_type="{ row }">{{ TICKET_TYPES[row.ticket_type] ?? row.ticket_type }}</template>
      <template #cell-priority="{ row }">{{ TICKET_PRIORITIES[row.priority] ?? row.priority }}</template>
      <template #cell-status="{ row }"><BaseStatusPill :label="TICKET_STATES[row.status] ?? row.status" /></template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="creating" title="Tạo phiếu kỹ thuật" @close="creating = false">
      <form class="bform" data-testid="ticket-form" @submit.prevent="save">
        <BaseField label="Khách hàng (mã)" full><input v-model="form.customer" required /></BaseField>
        <BaseField label="Nội dung" full><input v-model="form.subject" required maxlength="140" /></BaseField>
        <BaseField label="Loại"><select v-model="form.ticket_type"><option v-for="(l, k) in TICKET_TYPES" :key="k" :value="k">{{ l }}</option></select></BaseField>
        <BaseField label="Ưu tiên"><select v-model="form.priority"><option v-for="(l, k) in TICKET_PRIORITIES" :key="k" :value="k">{{ l }}</option></select></BaseField>
        <BaseField label="Thiết bị"><input v-model="form.device" /></BaseField>
        <BaseField label="Ngày hẹn"><input v-model="form.scheduled_on" type="date" /></BaseField>
        <BaseField label="Mô tả" full><textarea v-model="form.description" rows="3" /></BaseField>
        <button type="submit" class="bbtn primary" :disabled="busy">Tạo phiếu</button>
      </form>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="open !== null" :title="open?.name ?? ''" @close="open = null">
      <div v-if="open" class="bform" data-testid="ticket-detail">
        <p><strong>{{ open.subject }}</strong></p>
        <p class="hint">{{ open.customer }} · {{ TICKET_TYPES[open.ticket_type] }} · {{ TICKET_PRIORITIES[open.priority] }} · {{ TICKET_STATES[open.status] }}</p>
        <p v-if="open.description">{{ open.description }}</p>
        <BaseField label="Kỹ thuật viên (tài khoản)" full><input v-model="tech" data-testid="ticket-tech" /></BaseField>
        <BaseField label="Kết quả xử lý" full><textarea v-model="resolution" rows="3" /></BaseField>
        <div class="bactions">
          <button v-for="s in nextStates" :key="s" type="button" class="bbtn" :disabled="busy" :data-testid="`ticket-to-${s}`" @click="move(s)">{{ TICKET_STATES[s] ?? s }}</button>
        </div>
      </div>
    </BaseSlideOverDrawer>
  </div>
</template>
