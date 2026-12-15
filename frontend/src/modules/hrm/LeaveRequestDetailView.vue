<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError, isForbidden } from '../../core/apiError'
import SeenChip from '../../core/components/SeenChip.vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { cancelLeave, decideLeave } from './api'
import {
  deleteDraft, fetchRequest, halfText, requestErrors, saveDraft, STATUS_LABEL, STATUS_TONE, STEP_TONE, submitLeave,
  type LeaveDetail, type RequestForm,
} from './leaveRequests'
import { LEAVE_TYPES } from './labels'

const route = useRoute()
const router = useRouter()
const name = computed(() => String(route.params.name ?? ''))
const req = ref<LeaveDetail | null>(null)
const loading = ref(true)
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
const editing = ref(false)
const errors = ref<Record<string, string>>({})
const confirm = ref<'delete' | 'reject' | 'cancel' | null>(null)
const form = reactive<RequestForm>({ kind: 'leave', leave_type: '', from_date: '', to_date: '', from_half: false, to_half: false })

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    req.value = await fetchRequest(name.value)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được đơn.')
  } finally {
    loading.value = false
  }
}
onMounted(() => void load())
watch(name, () => void load())

function startEdit(): void {
  const r = req.value
  if (r === null) return
  Object.assign(form, { kind: 'leave', leave_type: r.leave_type, from_date: r.from_date, to_date: r.to_date, from_half: r.from_half, to_half: r.to_half })
  errors.value = {}
  editing.value = true
}
async function run(fn: () => Promise<string>, after?: () => void): Promise<void> {
  busy.value = true
  try {
    toastOk(await fn())
    confirm.value = null
    editing.value = false
    if (after) after()
    else await load()
  } catch (e) {
    toastError(describeError(e, 'Thao tác chưa thành công.'))
  } finally {
    busy.value = false
  }
}
function validated(): boolean {
  errors.value = requestErrors(form)
  return Object.keys(errors.value).length === 0
}
const save = (): Promise<void> | void => (validated() ? run(async () => `Đã lưu nháp ${(await saveDraft(form, name.value)).name}.`) : undefined)
function currentForm(): RequestForm {
  const r = req.value
  return editing.value || r === null ? form : { kind: 'leave', leave_type: r.leave_type, from_date: r.from_date, to_date: r.to_date, from_half: r.from_half, to_half: r.to_half }
}
const submit = (): Promise<void> => run(async () => `Đã gửi duyệt ${(await submitLeave(currentForm(), name.value)).name}.`)
const approve = (ok: boolean): Promise<void> => run(async () => { await decideLeave(name.value, ok); return ok ? 'Đã duyệt đơn.' : 'Đã từ chối đơn.' })
const cancel = (): Promise<void> => run(async () => { await cancelLeave(name.value); return 'Đã huỷ đơn và hoàn phép.' })
const remove = (): Promise<void> => run(async () => { await deleteDraft(name.value); return 'Đã xóa đơn nháp.' }, () => void router.replace('/vita/hrm/leave-requests'))
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="leave-request-detail">
    <BasePageHeader eyebrow="Nhân sự" :title="req ? `Đơn ${req.name}` : 'Chi tiết đơn'" :subtitle="req ? `${req.leave_type} · ${req.employee_name}` : ''">
      <template #actions><router-link class="bbtn" to="/vita/hrm/leave-requests">Danh sách đơn</router-link></template>
    </BasePageHeader>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading && req === null" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 40px; margin-bottom: 8px" /></div>

    <template v-else-if="req">
      <div class="ld-top"><BaseStatusPill :label="STATUS_LABEL[req.status] ?? req.status" :tone="STATUS_TONE[req.status] ?? 'neutral'" /></div>
      <SeenChip ref-doctype="Vita Leave Request" :ref-name="name" />

      <dl v-if="!editing" class="ld-dl">
        <div><dt>Người nghỉ</dt><dd>{{ req.employee_name }}</dd></div>
        <div><dt>Loại nghỉ</dt><dd>{{ req.leave_type }}</dd></div>
        <div><dt>Thời gian</dt><dd>{{ req.from_date }} → {{ req.to_date }} ({{ halfText(req) }})</dd></div>
        <div><dt>Số ngày</dt><dd>{{ req.days }}</dd></div>
      </dl>
      <form v-else class="bform ld-edit" novalidate @submit.prevent="save">
        <div class="bfield full"><label for="ld-type">Loại nghỉ</label><select id="ld-type" v-model="form.leave_type"><option v-for="t in LEAVE_TYPES" :key="t" :value="t">{{ t }}</option></select></div>
        <div class="bfield"><label for="ld-f">Từ ngày</label><input id="ld-f" v-model="form.from_date" type="date" /><p v-if="errors['from_date']" class="err" role="alert">{{ errors['from_date'] }}</p></div>
        <div class="bfield"><label for="ld-t">Đến ngày</label><input id="ld-t" v-model="form.to_date" type="date" :min="form.from_date" /><p v-if="errors['to_date']" class="err" role="alert">{{ errors['to_date'] }}</p></div>
        <div class="bfield"><label for="ld-fh">Buổi bắt đầu</label><select id="ld-fh" v-model="form.from_half"><option :value="false">Cả ngày</option><option :value="true">Chỉ nghỉ buổi chiều</option></select></div>
        <div class="bfield"><label for="ld-th">Buổi kết thúc</label><select id="ld-th" v-model="form.to_half"><option :value="false">Cả ngày</option><option :value="true">Chỉ nghỉ buổi sáng</option></select></div>
        <div class="full"><button type="submit" class="bbtn primary" :disabled="busy">Lưu nháp</button> <button type="button" class="bbtn" @click="editing = false">Đóng</button></div>
      </form>

      <section aria-labelledby="ld-chain">
        <h2 id="ld-chain">Chuỗi duyệt</h2>
        <ol class="ld-chain">
          <li v-for="(s, i) in req.chain" :key="s.code" :class="{ cur: s.state === 'current' }" v-bind="s.state === 'current' ? { 'aria-current': 'step' } : {}">
            <span class="n">{{ i + 1 }}</span>
            <span>{{ s.label }}</span>
            <BaseStatusPill :label="s.state === 'done' ? 'Đã duyệt' : s.state === 'current' ? 'Đang chờ' : s.state === 'rejected' ? 'Từ chối' : 'Chưa tới'" :tone="STEP_TONE[s.state]" />
          </li>
        </ol>
      </section>

      <div class="ld-actions">
        <template v-if="req.actions.submit && !editing">
          <button type="button" class="bbtn primary" :disabled="busy" @click="submit">Gửi duyệt</button>
        </template>
        <button v-if="req.actions.edit && !editing" type="button" class="bbtn" :disabled="busy" @click="startEdit">Sửa đơn nháp</button>
        <button v-if="req.actions.delete" type="button" class="bbtn danger" :disabled="busy" @click="confirm = 'delete'">Xóa đơn nháp</button>
        <template v-if="req.actions.approve">
          <button type="button" class="bbtn primary" :disabled="busy" @click="approve(true)">Duyệt</button>
          <button type="button" class="bbtn danger" :disabled="busy" @click="confirm = 'reject'">Từ chối</button>
        </template>
        <button v-if="req.actions.cancel" type="button" class="bbtn danger" :disabled="busy" @click="confirm = 'cancel'">Huỷ đơn</button>
      </div>
    </template>

    <BaseConfirmModal :open="confirm === 'delete'" title="Xóa đơn nháp?" message="Đơn nháp sẽ bị xóa hẳn, không giữ chỗ phép nào." confirm-label="Xóa" danger :busy="busy" @confirm="remove" @cancel="confirm = null" />
    <BaseConfirmModal :open="confirm === 'reject'" title="Từ chối đơn?" message="Đơn chuyển sang Từ chối và quỹ phép giữ chỗ được hoàn lại." confirm-label="Từ chối" danger :busy="busy" @confirm="approve(false)" @cancel="confirm = null" />
    <BaseConfirmModal :open="confirm === 'cancel'" title="Huỷ đơn?" message="Đơn sẽ bị huỷ và phép đã trừ hoặc giữ chỗ được hoàn lại." confirm-label="Huỷ đơn" danger :busy="busy" @confirm="cancel" @cancel="confirm = null" />
  </div>
</template>

<style scoped>
h2 { font-size: var(--font-size-15); margin: var(--space-16) 0 var(--space-8); }
.err { color: var(--color-semantic-danger-text); font-size: var(--font-size-12); margin: var(--space-2) 0 0; }
.ld-top { margin-bottom: var(--space-12); }
.ld-dl { margin: 0; display: grid; gap: var(--space-6); max-width: 560px; }
.ld-dl div { display: grid; grid-template-columns: 130px minmax(0, 1fr); gap: var(--space-8); }
.ld-dl dt { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.ld-dl dd { margin: 0; }
.ld-edit { max-width: 560px; }
.ld-chain { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); max-width: 560px; }
.ld-chain li { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto; align-items: center; gap: var(--space-8); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-8) var(--space-12); }
.ld-chain .n { display: inline-grid; place-items: center; width: 24px; height: 24px; border-radius: 50%; border: 1px solid var(--color-border-medium); font-variant-numeric: tabular-nums; font-size: var(--font-size-12); }
.ld-chain li.cur { border-color: var(--color-brand-primary-strong); }
.ld-actions { display: flex; flex-wrap: wrap; gap: var(--space-8); margin-top: var(--space-16); }
@media (max-width: 768px) { .ld-dl div { grid-template-columns: 1fr; gap: 0; } }
</style>
