<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fold } from '../../core/format'
import { session } from '../../core/session'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { submitTrip } from './api'
import {
  fetchOptions, fetchRequests, halfText, KIND_LABEL, requestErrors, saveDraft, SCOPE_LABEL, STATUS_LABEL, STATUS_TONE, submitLeave,
  type LeaveOptions, type LeaveRow, type RequestForm, type Scope,
} from './leaveRequests'

const scope = ref<Scope>('mine')
const q = ref('')
const rows = ref<LeaveRow[]>([])
const options = ref<LeaveOptions | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const open = ref(false)
const busy = ref(false)
const errors = ref<Record<string, string>>({})
const form = reactive<RequestForm>({ kind: 'leave', leave_type: '', from_date: '', to_date: '', from_half: false, to_half: false })

const canApprove = computed(() => session.data !== null && can(session.data, 'mod_hrm', 'approve'))
const canTrip = computed(() => session.data !== null && can(session.data, 'mod_approvals', 'create'))
const canCreate = computed(() => options.value?.can_create === true)
const tabs = computed<Scope[]>(() => (canApprove.value ? ['mine', 'waiting', 'all'] : ['mine']))
const shown = computed(() => {
  const n = fold(q.value.trim())
  return n === '' ? rows.value : rows.value.filter((r) => fold(`${r.name} ${r.employee_name} ${r.leave_type}`).includes(n))
})
const draws = computed(() => options.value?.leave_types.find((t) => t.value === form.leave_type)?.draws_balance === true)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    rows.value = (await fetchRequests(scope.value)).rows
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được danh sách đơn.')
  } finally {
    loading.value = false
  }
}
onMounted(async () => {
  try {
    options.value = await fetchOptions()
    form.leave_type = options.value.leave_types[0]?.value ?? ''
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
  }
  await load()
})
watch(scope, () => void load())

function openForm(): void {
  errors.value = {}
  Object.assign(form, { kind: 'leave', from_date: '', to_date: '', from_half: false, to_half: false })
  open.value = true
}
async function run(fn: () => Promise<string>): Promise<void> {
  errors.value = requestErrors(form)
  if (Object.keys(errors.value).length > 0) return
  busy.value = true
  try {
    const msg = await fn()
    toastOk(msg)
    open.value = false
    scope.value = 'mine'
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được đơn.'))
  } finally {
    busy.value = false
  }
}
const submit = (): Promise<void> =>
  run(async () => {
    if (form.kind === 'trip') return `Đã gửi yêu cầu công tác ${(await submitTrip(form.from_date, form.to_date)).name}.`
    return `Đã gửi đơn ${(await submitLeave(form)).name}.`
  })
const draft = (): Promise<void> => run(async () => `Đã lưu nháp ${(await saveDraft(form)).name}.`)
const dateText = (r: LeaveRow): string => (r.from_date === r.to_date ? r.from_date : `${r.from_date} → ${r.to_date}`)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="leave-requests">
    <BasePageHeader eyebrow="Nhân sự" title="Đơn từ" subtitle="Nghỉ phép và đi công tác qua chuỗi duyệt Trưởng phòng, HC-NS, Tổng giám đốc">
      <template #actions>
        <button v-if="canCreate" type="button" class="bbtn primary" @click="openForm">Tạo đơn</button>
        <router-link class="bbtn" to="/vita/hrm/leave">Quỹ phép</router-link>
      </template>
    </BasePageHeader>

    <div class="btabs" role="tablist" aria-label="Nhóm đơn">
      <button v-for="s in tabs" :key="s" type="button" role="tab" class="btab" :aria-selected="scope === s" @click="scope = s">{{ SCOPE_LABEL[s] }}</button>
    </div>
    <BaseFilterBar v-model:search="q" placeholder="Tìm mã đơn, người nghỉ, loại nghỉ…" />

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading" aria-busy="true"><span v-for="n in 5" :key="n" class="bskel" style="height: 44px; margin-bottom: 8px" /></div>
    <div v-else-if="shown.length === 0" class="bempty"><strong>{{ scope === 'waiting' ? 'Không có đơn chờ bạn duyệt' : 'Chưa có đơn nào' }}</strong>Đơn phù hợp bộ lọc sẽ hiện ở đây.</div>
    <ul v-else class="lr-list" data-testid="lr-list">
      <li v-for="r in shown" :key="r.name">
        <router-link :to="`/vita/hrm/leave-requests/${r.name}`" class="lr-row">
          <div class="lr-main">
            <strong>{{ r.leave_type }}<template v-if="scope !== 'mine'"> · {{ r.employee_name }}</template></strong>
            <span class="sub">{{ dateText(r) }} · {{ r.days }} ngày · {{ halfText(r) }}</span>
          </div>
          <span class="sub lr-code">{{ r.name }}</span>
          <BaseStatusPill :label="STATUS_LABEL[r.status] ?? r.status" :tone="STATUS_TONE[r.status] ?? 'neutral'" />
        </router-link>
      </li>
    </ul>

    <BaseSlideOverDrawer :open="open" title="Tạo đơn" @close="open = false">
      <form id="lr-form" class="bform" novalidate @submit.prevent="submit">
        <div class="bfield full">
          <label for="lr-kind">Loại đơn</label>
          <select id="lr-kind" v-model="form.kind">
            <option value="leave">{{ KIND_LABEL.leave }}</option>
            <option v-if="canTrip" value="trip">{{ KIND_LABEL.trip }}</option>
          </select>
        </div>
        <div v-if="form.kind === 'leave'" class="bfield full">
          <label for="lr-type">Loại nghỉ</label>
          <select id="lr-type" v-model="form.leave_type" :aria-invalid="errors['leave_type'] !== undefined"><option v-for="t in options?.leave_types ?? []" :key="t.value" :value="t.value">{{ t.value }}</option></select>
          <p v-if="errors['leave_type']" class="err" role="alert">{{ errors['leave_type'] }}</p>
          <p v-if="draws" class="hint">Trừ vào quỹ phép năm, còn {{ options?.remaining }} ngày.</p>
        </div>
        <div class="bfield">
          <label for="lr-from">Từ ngày</label>
          <input id="lr-from" v-model="form.from_date" type="date" :aria-invalid="errors['from_date'] !== undefined || errors['from'] !== undefined" />
          <p v-if="errors['from_date'] ?? errors['from']" class="err" role="alert">{{ errors['from_date'] ?? errors['from'] }}</p>
        </div>
        <div class="bfield">
          <label for="lr-to">Đến ngày</label>
          <input id="lr-to" v-model="form.to_date" type="date" :min="form.from_date" :aria-invalid="errors['to_date'] !== undefined || errors['to'] !== undefined" />
          <p v-if="errors['to_date'] ?? errors['to']" class="err" role="alert">{{ errors['to_date'] ?? errors['to'] }}</p>
        </div>
        <template v-if="form.kind === 'leave'">
          <div class="bfield">
            <label for="lr-fh">Buổi bắt đầu</label>
            <select id="lr-fh" v-model="form.from_half"><option :value="false">Cả ngày</option><option :value="true">Chỉ nghỉ buổi chiều</option></select>
          </div>
          <div class="bfield">
            <label for="lr-th">Buổi kết thúc</label>
            <select id="lr-th" v-model="form.to_half"><option :value="false">Cả ngày</option><option :value="true">Chỉ nghỉ buổi sáng</option></select>
          </div>
        </template>
        <div v-if="options" class="full">
          <p class="hint">Chuỗi duyệt: <template v-for="(c, i) in options.chain" :key="c.code"><template v-if="i > 0"> → </template>{{ c.label }}</template></p>
        </div>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="open = false">Hủy</button>
        <button v-if="form.kind === 'leave'" type="button" class="bbtn" :disabled="busy" @click="draft">Lưu nháp</button>
        <button type="submit" form="lr-form" class="bbtn primary" :disabled="busy">Gửi duyệt</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.sub, .hint { color: var(--color-text-subtle); font-size: var(--font-size-13); margin: 0; }
.err { color: var(--color-semantic-danger-text); font-size: var(--font-size-12); margin: var(--space-2) 0 0; }
.lr-list { list-style: none; margin: 0; padding: 0; }
.lr-row { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: var(--space-12); padding: var(--space-10) var(--space-8); border-bottom: 1px solid var(--color-border-subtle); color: inherit; text-decoration: none; }
.lr-row:hover { background: var(--color-surface-muted); }
.lr-main { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; }
@media (max-width: 768px) {
  .lr-row { grid-template-columns: minmax(0, 1fr) auto; }
  .lr-code { display: none; }
}
</style>
