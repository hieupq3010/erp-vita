<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { assignCustomerOwner, customersByTab, decideCustomerChange, extendCustomerOwner, listCustomerChanges, OWNERSHIP_LABEL, releaseCustomerOwner, requestCustomerChange, SENSITIVE, type ChangeRequest, type CustomerOps } from './opsApi'

const props = defineProps<{ customer: string }>()
const info = ref<CustomerOps | null>(null)
const changes = ref<ChangeRequest[]>([])
const assignTo = ref('')
const form = ref({ field: 'mobile_no', value: '', reason: '' })
const busy = ref(false)
const isManager = computed(() => session.data !== null && can(session.data, 'mod_crm', 'approve'))
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_crm', 'write'))
const mineOpen = computed(() => changes.value.filter((c) => c.customer === props.customer))

async function load(): Promise<void> {
  try {
    const rows = await customersByTab('all', props.customer)
    info.value = rows.find((r) => r.name === props.customer) ?? null
    changes.value = await listCustomerChanges()
  } catch (e) {
    toastError(describeError(e, 'Không tải được thông tin sở hữu khách.'))
  }
}
async function run(fn: () => Promise<unknown>, ok: string, fail: string): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    await load()
  } catch (e) {
    toastError(describeError(e, fail))
  } finally {
    busy.value = false
  }
}
const claim = (): Promise<void> => run(() => assignCustomerOwner(props.customer, assignTo.value.trim()), 'Đã cập nhật người phụ trách', 'Không nhận/giao được khách.')
const extend = (): Promise<void> => run(() => extendCustomerOwner(props.customer), 'Đã gia hạn sở hữu', 'Không gia hạn được.')
const release = (): Promise<void> => run(() => releaseCustomerOwner(props.customer), 'Đã nhả khách', 'Không nhả được khách.')
async function submitChange(): Promise<void> {
  await run(() => requestCustomerChange(props.customer, form.value.field, form.value.value, form.value.reason), 'Đã gửi đề nghị, chờ quản lý duyệt', 'Không gửi được đề nghị.')
  form.value = { ...form.value, value: '', reason: '' }
}
const decide = (c: ChangeRequest, approve: boolean): Promise<void> => run(() => decideCustomerChange(c.name, approve), approve ? 'Đã duyệt và áp dụng' : 'Đã từ chối', 'Không xử lý được đề nghị.')
onMounted(() => void load())
</script>

<template>
  <section class="cops" data-testid="customer-ops">
    <h3 class="blabel">Người phụ trách</h3>
    <p v-if="info" data-testid="ownership-state">
      <BaseStatusPill :label="OWNERSHIP_LABEL[info.ownership] ?? info.ownership" :tone="info.ownership === 'EXPIRED' ? 'danger' : info.ownership === 'EXPIRING' ? 'warning' : 'neutral'" />
      <template v-if="info.owner_user"> {{ info.owner_user }} · đến {{ formatDate(info.valid_until) }}</template>
    </p>
    <div v-if="canWrite" class="cops-row">
      <button v-if="!info?.owner_user" type="button" class="bbtn primary" data-testid="owner-claim" :disabled="busy" @click="claim">Nhận khách này</button>
      <button v-if="info?.mine" type="button" class="bbtn" :disabled="busy" @click="extend">Gia hạn</button>
      <button v-if="info?.mine || (isManager && info?.owner_user)" type="button" class="bbtn" :disabled="busy" @click="release">Nhả khách</button>
      <template v-if="isManager">
        <input v-model="assignTo" aria-label="Giao cho (tài khoản)" placeholder="Giao cho tài khoản…" />
        <button type="button" class="bbtn" data-testid="owner-assign" :disabled="busy || assignTo.trim() === ''" @click="claim">Giao khách</button>
      </template>
    </div>

    <h3 class="blabel">Sửa dữ liệu nhạy cảm</h3>
    <p class="hint">Mã số thuế, điện thoại, email, loại khách chỉ đổi sau khi quản lý duyệt (người đề nghị không tự duyệt).</p>
    <form v-if="canWrite" class="bform" data-testid="change-form" @submit.prevent="submitChange">
      <div class="bfield"><label for="cc-f">Trường</label><select id="cc-f" v-model="form.field"><option v-for="(l, k) in SENSITIVE" :key="k" :value="k">{{ l }}</option></select></div>
      <div class="bfield"><label for="cc-v">Giá trị mới</label><input id="cc-v" v-model="form.value" required /></div>
      <div class="bfield full"><label for="cc-r">Lý do</label><input id="cc-r" v-model="form.reason" required maxlength="300" /></div>
      <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy">Gửi đề nghị</button></div></div>
    </form>
    <ul class="cops-list" data-testid="change-list">
      <li v-for="c in mineOpen" :key="c.name">
        <span><strong>{{ SENSITIVE[c.field_name] ?? c.field_name }}</strong>: {{ c.old_value || '—' }} → {{ c.new_value }} · {{ c.reason }}</span>
        <BaseStatusPill :label="c.status === 'PENDING' ? 'Chờ duyệt' : c.status === 'APPROVED' ? 'Đã duyệt' : 'Từ chối'" :tone="c.status === 'PENDING' ? 'warning' : c.status === 'APPROVED' ? 'success' : 'danger'" />
        <template v-if="c.status === 'PENDING' && isManager && !c.mine">
          <button type="button" class="bbtn primary" :data-testid="`change-approve-${c.name}`" :disabled="busy" @click="decide(c, true)">Duyệt</button>
          <button type="button" class="bbtn" :disabled="busy" @click="decide(c, false)">Từ chối</button>
        </template>
      </li>
      <li v-if="mineOpen.length === 0" class="hint">Chưa có đề nghị nào cho khách này.</li>
    </ul>
  </section>
</template>

<style scoped>
.cops { display: grid; gap: var(--space-12); margin-top: var(--space-16); }
.cops-row { display: flex; flex-wrap: wrap; gap: var(--space-8); align-items: center; }
.cops-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.cops-list li { display: flex; flex-wrap: wrap; gap: var(--space-8); align-items: center; }
.cops-row input { flex: 1 1 160px; min-width: 0; }
</style>
