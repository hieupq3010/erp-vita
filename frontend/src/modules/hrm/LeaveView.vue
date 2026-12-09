<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { cancelLeave, decideLeave, fetchLeaves, fetchMyBalance, requestLeave, simulateLeave, type Balance, type LeaveArgs, type LeaveSim, type Row } from './api'
import { LEAVE_TYPES } from './labels'
import { useLoad } from './useLoad'

const COLUMNS: TableColumn[] = [
  { key: 'name', label: 'Mã' },
  { key: 'employee', label: 'Nhân viên' },
  { key: 'leave_type', label: 'Loại nghỉ' },
  { key: 'from_date', label: 'Từ ngày' },
  { key: 'to_date', label: 'Đến ngày' },
  { key: 'days', label: 'Số ngày', align: 'right' },
  { key: 'status', label: 'Trạng thái' },
]
const STATUS_FILTERS = ['Pending Approval', 'Approved', 'Rejected']

const route = useRoute()
const router = useRouter()
const scope = ref<'mine' | 'all'>('mine')
const status = ref('')
const q = ref('')
const picked = ref<Row | null>(null)
const formOpen = ref(false)
const busy = ref(false)
const confirm = ref<{ kind: 'reject' | 'cancel'; row: Row } | null>(null)
const sim = ref<LeaveSim | null>(null)
const errors = ref<Record<string, string>>({})
const form = reactive({ leave_type: LEAVE_TYPES[0] ?? '', from_date: '', to_date: '', from_half: false, to_half: false })

const user = computed(() => session.data?.user ?? '')
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_hrm', 'create'))
const canApprove = computed(() => session.data !== null && can(session.data, 'mod_hrm', 'approve'))
const canCancel = computed(() => session.data !== null && can(session.data, 'mod_hrm', 'cancel'))

const list = useLoad(() => fetchLeaves(scope.value === 'mine' ? user.value : null), 'Không tải được đơn nghỉ.')
const balance = useLoad<Balance>(() => fetchMyBalance(), 'Không tải được quỹ phép.')
watch(scope, () => void list.reload())

const rows = computed(() => {
  const n = q.value.trim().toLowerCase()
  return (list.data.value ?? []).filter((r) => (status.value === '' || r['status'] === status.value) && (n === '' || `${String(r['name'])} ${String(r['employee'] ?? '')} ${String(r['leave_type'])}`.toLowerCase().includes(n)))
})

function openForm(): void {
  errors.value = {}
  sim.value = null
  form.from_date = ''
  form.to_date = ''
  form.from_half = false
  form.to_half = false
  formOpen.value = true
}
if (canCreate.value) usePageAction({ label: 'Tạo đơn nghỉ', run: openForm })
if (route.query['new'] === '1' && canCreate.value) {
  openForm()
  void router.replace({ path: route.path })
}

const args = (): LeaveArgs => ({ leave_type: form.leave_type, from_date: form.from_date, to_date: form.to_date, from_half: form.from_half ? 1 : 0, to_half: form.to_half ? 1 : 0 })
function validate(): boolean {
  const e: Record<string, string> = {}
  if (!form.leave_type) e['leave_type'] = 'Chọn loại nghỉ'
  if (!form.from_date) e['from_date'] = 'Chọn ngày bắt đầu'
  if (!form.to_date) e['to_date'] = 'Chọn ngày kết thúc'
  else if (form.from_date && form.to_date < form.from_date) e['to_date'] = 'Ngày kết thúc không được trước ngày bắt đầu'
  errors.value = e
  return Object.keys(e).length === 0
}
async function preview(): Promise<void> {
  if (!validate()) return
  busy.value = true
  try {
    sim.value = await simulateLeave(args())
  } catch (e) {
    toastError(describeError(e, 'Không tính thử được số ngày nghỉ.'))
  } finally {
    busy.value = false
  }
}
async function submit(): Promise<void> {
  if (!validate()) return
  busy.value = true
  try {
    const r = await requestLeave(args())
    toastOk(`Đã gửi đơn nghỉ ${r.name}.`)
    formOpen.value = false
    await Promise.all([list.reload(), balance.reload()])
  } catch (e) {
    toastError(describeError(e, 'Không gửi được đơn nghỉ.'))
  } finally {
    busy.value = false
  }
}
async function act(kind: 'approve' | 'reject' | 'cancel', row: Row): Promise<void> {
  busy.value = true
  const name = String(row['name'])
  try {
    if (kind === 'cancel') await cancelLeave(name)
    else await decideLeave(name, kind === 'approve')
    toastOk(kind === 'approve' ? 'Đã duyệt đơn nghỉ.' : kind === 'reject' ? 'Đã từ chối đơn nghỉ.' : 'Đã huỷ đơn nghỉ và hoàn phép.')
    confirm.value = null
    picked.value = null
    await Promise.all([list.reload(), balance.reload()])
  } catch (e) {
    toastError(describeError(e, 'Thao tác chưa thành công.'))
  } finally {
    busy.value = false
  }
}
const pending = (r: Row): boolean => r['status'] === 'Pending Approval'
const confirmTitle = computed(() => (confirm.value?.kind === 'reject' ? 'Từ chối đơn nghỉ?' : 'Huỷ đơn nghỉ?'))
const confirmText = computed(() => (confirm.value?.kind === 'reject' ? 'Đơn sẽ chuyển sang trạng thái Bị từ chối.' : 'Huỷ đơn nghỉ và hoàn lại phép. Đơn chuyển sang trạng thái Bị từ chối.'))
</script>

<template>
  <ForbiddenView v-if="list.forbidden.value" :code="list.forbidden.value" />
  <div v-else class="bpage" data-testid="leave">
    <BasePageHeader eyebrow="Nhân sự" title="Nghỉ phép & Quỹ phép" subtitle="Số ngày và quỹ phép do máy chủ tính theo Bộ luật Lao động 2019.">
      <template #actions>
      </template>
    </BasePageHeader>

    <span class="blabel">Quỹ phép năm {{ balance.data.value?.year ?? '' }}</span>
    <dl v-if="balance.data.value" class="bstats" data-testid="balance-card">
      <div class="bstat"><dt>Từ năm trước</dt><dd>{{ balance.data.value.carryover }}</dd></div>
      <div class="bstat"><dt>Tích luỹ</dt><dd>{{ balance.data.value.accrued_ytd }}</dd></div>
      <div class="bstat"><dt>Đã dùng</dt><dd>{{ balance.data.value.approved_used }}</dd></div>
      <div class="bstat"><dt>Chờ duyệt</dt><dd>{{ balance.data.value.pending_reserved }}</dd></div>
      <div class="bstat"><dt>Còn lại</dt><dd>{{ balance.data.value.remaining }}</dd></div>
    </dl>
    <p v-else-if="balance.error.value" class="bnote error" role="alert">{{ balance.error.value }}</p>
    <span v-else class="bskel" style="height: 56px" />

    <span class="blabel">Đơn nghỉ</span>
    <p v-if="list.error.value" class="bnote error" role="alert">{{ list.error.value }} <button type="button" class="bbtn" @click="list.reload">Thử lại</button></p>
    <BaseFilterBar v-model:search="q" placeholder="Tìm mã đơn, loại nghỉ…">
      <div class="bchips" role="group" aria-label="Phạm vi">
        <button type="button" class="bchip" :aria-pressed="scope === 'mine'" @click="scope = 'mine'">Của tôi</button>
        <button type="button" class="bchip" :aria-pressed="scope === 'all'" @click="scope = 'all'">Theo phạm vi quyền</button>
      </div>
      <select v-model="status" aria-label="Lọc trạng thái">
        <option value="">Mọi trạng thái</option>
        <option v-for="s in STATUS_FILTERS" :key="s" :value="s">{{ s === 'Pending Approval' ? 'Chờ duyệt' : s === 'Approved' ? 'Đã duyệt' : 'Bị từ chối' }}</option>
      </select>
    </BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="list.loading.value" clickable empty-title="Chưa có đơn nghỉ" :empty-text="scope === 'mine' ? 'Bạn chưa gửi đơn nghỉ nào.' : 'Không có đơn nào trong phạm vi quyền của bạn.'" @row-click="(r: Row) => (picked = r)">
      <template #cell-from_date="{ row }">{{ formatDate(row['from_date']) }}</template>
      <template #cell-to_date="{ row }">{{ formatDate(row['to_date']) }}</template>
      <template #cell-status="{ row }"><BaseStatusPill :status="String(row['status'])" /></template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="picked !== null" :title="picked ? `Đơn nghỉ ${String(picked['name'])}` : ''" @close="picked = null">
      <template v-if="picked">
        <dl class="bstats">
          <div class="bstat"><dt>Loại nghỉ</dt><dd style="font-size: var(--font-size-16)">{{ picked['leave_type'] }}</dd></div>
          <div class="bstat"><dt>Số ngày</dt><dd>{{ picked['days'] }}</dd></div>
          <div class="bstat"><dt>Từ ngày</dt><dd style="font-size: var(--font-size-16)">{{ formatDate(picked['from_date']) }}</dd></div>
          <div class="bstat"><dt>Đến ngày</dt><dd style="font-size: var(--font-size-16)">{{ formatDate(picked['to_date']) }}</dd></div>
        </dl>
        <p>Nhân viên: {{ picked['employee'] ?? '—' }} · <BaseStatusPill :status="String(picked['status'])" /></p>
      </template>
      <template #footer>
        <template v-if="picked && pending(picked)">
          <button v-if="canApprove" type="button" class="bbtn primary" :disabled="busy" @click="act('approve', picked)">Duyệt đơn</button>
          <button v-if="canApprove" type="button" class="bbtn danger" :disabled="busy" @click="confirm = { kind: 'reject', row: picked }">Từ chối</button>
        </template>
        <button v-if="picked && canCancel && (pending(picked) || picked['status'] === 'Approved')" type="button" class="bbtn" :disabled="busy" @click="confirm = { kind: 'cancel', row: picked }">Huỷ đơn</button>
        <button type="button" class="bbtn" @click="picked = null">Đóng</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="formOpen" title="Tạo đơn nghỉ" @close="formOpen = false">
      <form id="leave-form" class="bform" novalidate @submit.prevent="submit">
        <div class="bfield full">
          <label for="lv-type">Loại nghỉ</label>
          <select id="lv-type" v-model="form.leave_type"><option v-for="t in LEAVE_TYPES" :key="t" :value="t">{{ t }}</option></select>
          <p v-if="errors['leave_type']" class="err" role="alert">{{ errors['leave_type'] }}</p>
        </div>
        <div class="bfield">
          <label for="lv-from">Từ ngày</label>
          <input id="lv-from" v-model="form.from_date" type="date" :aria-invalid="errors['from_date'] !== undefined" />
          <p v-if="errors['from_date']" class="err" role="alert">{{ errors['from_date'] }}</p>
        </div>
        <div class="bfield">
          <label for="lv-to">Đến ngày</label>
          <input id="lv-to" v-model="form.to_date" type="date" :aria-invalid="errors['to_date'] !== undefined" />
          <p v-if="errors['to_date']" class="err" role="alert">{{ errors['to_date'] }}</p>
        </div>
        <label class="bcheck"><input v-model="form.from_half" type="checkbox" /> Chỉ nghỉ nửa ngày đầu</label>
        <label class="bcheck"><input v-model="form.to_half" type="checkbox" /> Chỉ nghỉ nửa ngày cuối</label>
      </form>
      <p v-if="sim" class="bnote" role="status">
        Số ngày nghỉ: {{ sim.days ?? '—' }}. Phép còn lại sau khi nghỉ: {{ sim.remaining_after ?? '—' }}.
        <span v-if="sim.chain && sim.chain.length > 0">Chuỗi duyệt: {{ sim.chain.map(String).join(' > ') }}.</span>
      </p>
      <template #footer>
        <button type="button" class="bbtn" :disabled="busy" @click="preview">Tính thử</button>
        <button type="submit" form="leave-form" class="bbtn primary" :disabled="busy">Gửi đơn nghỉ</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseConfirmModal :open="confirm !== null" :title="confirmTitle" :message="confirmText" :confirm-label="confirm?.kind === 'reject' ? 'Từ chối' : 'Huỷ đơn'" danger :busy="busy" @cancel="confirm = null" @confirm="confirm && act(confirm.kind, confirm.row)" />
  </div>
</template>
