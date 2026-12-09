<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { callMethod, callRead } from '../../core/api'
import { describeError } from '../../core/apiError'
import { methodPath } from '../../core/docConfig'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { fetchMyApprovals, submitTrip, type Row } from './api'
import { tripErrors } from './trip'
import { useLoad } from './useLoad'

const COLUMNS: TableColumn[] = [
  { key: 'name', label: 'Mã phiếu' },
  { key: 'ref_doctype', label: 'Loại' },
  { key: 'ref_name', label: 'Chứng từ' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'sla_deadline', label: 'Hạn SLA' },
]

const route = useRoute()
const router = useRouter()
const tab = ref<'mine' | 'queue'>('mine')
const picked = ref<Row | null>(null)
const formOpen = ref(false)
const busy = ref(false)
const confirm = ref<Row | null>(null)
const errors = ref<Record<string, string>>({})
const form = reactive({ from: '', to: '' })

const user = computed(() => session.data?.user ?? '')
const canTrip = computed(() => session.data !== null && can(session.data, 'mod_approvals', 'create'))
const canDecide = computed(() => session.data !== null && can(session.data, 'mod_approvals', 'approve'))

const mine = useLoad(() => fetchMyApprovals(user.value), 'Không tải được đơn từ của bạn.')
const queue = useLoad(async () => (await callRead<{ items: Row[] }>(methodPath('mod_approvals', 'endpoints.my_queue'))).items, 'Không tải được hàng đợi duyệt.')
watch(tab, () => void (tab.value === 'mine' ? mine.reload() : queue.reload()))

const active = computed(() => (tab.value === 'mine' ? mine : queue))
const rows = computed(() => active.value.data.value ?? [])

function openForm(): void {
  errors.value = {}
  form.from = ''
  form.to = ''
  formOpen.value = true
}
if (canTrip.value) usePageAction({ label: 'Xin đi công tác', run: openForm })
if (route.query['new'] === '1' && canTrip.value) {
  openForm()
  void router.replace({ path: route.path })
}

async function submit(): Promise<void> {
  errors.value = tripErrors(form.from, form.to)
  if (Object.keys(errors.value).length > 0) return
  busy.value = true
  try {
    const r = await submitTrip(form.from, form.to)
    toastOk(`Đã gửi yêu cầu công tác ${r.name}.`)
    formOpen.value = false
    await mine.reload()
  } catch (e) {
    toastError(describeError(e, 'Không gửi được yêu cầu công tác.'))
  } finally {
    busy.value = false
  }
}
async function decide(row: Row, approve: boolean): Promise<void> {
  busy.value = true
  try {
    await callMethod(methodPath('mod_approvals', approve ? 'endpoints.approve' : 'endpoints.reject'), { name: String(row['name']) })
    toastOk(approve ? 'Đã duyệt phiếu.' : 'Đã từ chối phiếu.')
    confirm.value = null
    picked.value = null
    await Promise.all([mine.reload(), queue.reload()])
  } catch (e) {
    toastError(describeError(e, 'Thao tác chưa thành công.'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="mine.forbidden.value" :code="mine.forbidden.value" />
  <div v-else class="bpage" data-testid="requests">
    <BasePageHeader eyebrow="Nhân sự" title="Đơn từ & Công tác" subtitle="Yêu cầu công tác đi qua chuỗi phê duyệt mặc định; một chuyến tối đa 62 ngày.">
      <template #actions>
        <router-link to="/vita/hrm/leave" class="bbtn">Đơn nghỉ phép</router-link>
      </template>
    </BasePageHeader>
    <div class="btabs" role="tablist">
      <button type="button" class="btab" role="tab" :aria-selected="tab === 'mine'" @click="tab = 'mine'">Của tôi</button>
      <button type="button" class="btab" role="tab" :aria-selected="tab === 'queue'" @click="tab = 'queue'">Chờ tôi duyệt</button>
    </div>
    <p v-if="active.error.value" class="bnote error" role="alert">{{ active.error.value }} <button type="button" class="bbtn" @click="active.reload">Thử lại</button></p>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: Row) => String(r['name'])" :loading="active.loading.value" clickable :empty-title="tab === 'mine' ? 'Bạn chưa gửi đơn nào' : 'Không có phiếu chờ bạn duyệt'" @row-click="(r: Row) => (picked = r)">
      <template #cell-status="{ row }"><BaseStatusPill :status="String(row['status'])" /></template>
      <template #cell-sla_deadline="{ row }">{{ formatDate(row['sla_deadline'], true) }}</template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="picked !== null" :title="picked ? `Phiếu ${String(picked['name'])}` : ''" @close="picked = null">
      <template v-if="picked">
        <p>{{ picked['ref_doctype'] }} {{ picked['ref_name'] }} · <BaseStatusPill :status="String(picked['status'])" /></p>
        <p>Người tạo: {{ picked['requester'] ?? '—' }}</p>
        <p>Hạn SLA: {{ formatDate(picked['sla_deadline'], true) }}</p>
      </template>
      <template #footer>
        <router-link v-if="picked" :to="`/vita/approvals/${encodeURIComponent(String(picked['name']))}`" class="bbtn">Mở phiếu đầy đủ</router-link>
        <template v-if="picked && tab === 'queue' && canDecide">
          <button type="button" class="bbtn primary" :disabled="busy" @click="decide(picked, true)">Duyệt</button>
          <button type="button" class="bbtn danger" :disabled="busy" @click="confirm = picked">Từ chối</button>
        </template>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="formOpen" title="Xin đi công tác" @close="formOpen = false">
      <form id="trip-form" class="bform" novalidate @submit.prevent="submit">
        <div class="bfield">
          <label for="tr-from">Từ ngày</label>
          <input id="tr-from" v-model="form.from" type="date" :aria-invalid="errors['from'] !== undefined" />
          <p v-if="errors['from']" class="err" role="alert">{{ errors['from'] }}</p>
        </div>
        <div class="bfield">
          <label for="tr-to">Đến ngày</label>
          <input id="tr-to" v-model="form.to" type="date" :aria-invalid="errors['to'] !== undefined" />
          <p v-if="errors['to']" class="err" role="alert">{{ errors['to'] }}</p>
        </div>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="formOpen = false">Hủy</button>
        <button type="submit" form="trip-form" class="bbtn primary" :disabled="busy">Gửi yêu cầu công tác</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseConfirmModal :open="confirm !== null" title="Từ chối phiếu?" message="Phiếu sẽ chuyển sang trạng thái Bị từ chối." confirm-label="Từ chối" danger :busy="busy" @cancel="confirm = null" @confirm="confirm && decide(confirm, false)" />
  </div>
</template>
