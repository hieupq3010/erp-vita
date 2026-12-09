<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseBottomSheet from '../../design-system/BaseBottomSheet.vue'
import BaseComboSelect from '../../design-system/BaseComboSelect.vue'
import BaseDataTable from '../../design-system/BaseDataTable.vue'
import BaseMoneyInput from '../../design-system/BaseMoneyInput.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import {
  HANDOVER_STATUS,
  handoverCancel,
  handoverConfirm,
  handoverCreate,
  handoverList,
  handoverOptions,
  handoverProblem,
  sumAmounts,
  type HandoverItemInput,
  type HandoverOptions,
  type HandoverRow,
  type OwnerTotals,
} from './handoverApi'

const COLUMNS = [
  { key: 'name', label: 'Phiếu' },
  { key: 'owner_party', label: 'Chủ hàng' },
  { key: 'net_amount', label: 'Thực chuyển' },
  { key: 'ship_advance', label: 'Ship đã ứng' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'creation', label: 'Lập lúc' },
  { key: 'actions', label: '' },
]
const FILTERS = [
  { id: '', label: 'Tất cả' },
  { id: 'PENDING', label: 'Chờ xác nhận' },
  { id: 'CONFIRMED', label: 'Đã xác nhận' },
] as const

const rows = ref<HandoverRow[]>([])
const owners = ref<OwnerTotals[]>([])
const options = ref<HandoverOptions>({ owners: [], receivers: [] })
const filter = ref('')
const loading = ref(false)
const busy = ref(false)

const creating = ref(false)
const owner = ref('')
const receiver = ref('')
const warehouse = ref('')
const note = ref('')
const advance = ref('')
const items = ref<HandoverItemInput[]>([{ job: '', amount: '' }])
const touched = ref(false)

const confirming = ref<HandoverRow | null>(null)
const photo = ref('')

const me = computed(() => session.data?.user ?? '')
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'create'))
const total = computed(() => sumAmounts(items.value))
const net = computed(() => String(BigInt(total.value) - BigInt(/^\d+$/.test(advance.value) ? advance.value : '0')))
const problem = computed(() => handoverProblem({ owner: owner.value, receiver: receiver.value, items: items.value, advance: advance.value }))
const ownerOptions = computed(() => options.value.owners.map((o) => ({ value: o, label: o })))

async function load(): Promise<void> {
  loading.value = true
  try {
    const r = await handoverList(filter.value)
    rows.value = r.items
    owners.value = r.by_owner
  } catch (e) {
    toastError(describeError(e, 'Không tải được phiếu bàn giao.'))
  } finally {
    loading.value = false
  }
}
async function openCreate(): Promise<void> {
  touched.value = false
  try {
    options.value = await handoverOptions()
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách chọn.'))
    return
  }
  creating.value = true
}
async function submit(): Promise<void> {
  touched.value = true
  if (problem.value !== null) return
  busy.value = true
  try {
    const r = await handoverCreate({ warehouse: warehouse.value || 'Kho chính', owner_party: owner.value, items: items.value, ship_advance: advance.value || '0', receiver: receiver.value, note: note.value })
    toastOk(`Đã lập phiếu ${r.name}`)
    creating.value = false
    owner.value = receiver.value = note.value = advance.value = ''
    items.value = [{ job: '', amount: '' }]
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không lập được phiếu.'))
  } finally {
    busy.value = false
  }
}
async function confirmIt(): Promise<void> {
  const h = confirming.value
  if (h === null) return
  busy.value = true
  try {
    await handoverConfirm(h.name, photo.value.trim())
    toastOk('Đã xác nhận nhận tiền')
    confirming.value = null
    photo.value = ''
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không xác nhận được.'))
  } finally {
    busy.value = false
  }
}
async function cancelIt(h: HandoverRow): Promise<void> {
  try {
    await handoverCancel(h.name)
    toastOk('Đã huỷ phiếu')
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không huỷ được.'))
  }
}
watch(filter, () => void load())
onMounted(() => void load())
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Bàn giao tiền thủ kho" subtitle="Tiền thủ kho giao lại cho chủ hàng: bên nhận xác nhận kèm ảnh phiếu ký, trừ phí ship thủ kho đã ứng.">
      <template #actions>
        <button v-if="canCreate" type="button" class="bbtn primary" @click="openCreate">Lập phiếu bàn giao</button>
      </template>
    </BasePageHeader>

    <div v-if="owners.length > 0" class="bstats" aria-label="Tổng theo chủ hàng">
      <div v-for="o in owners" :key="o.owner_party" class="bstat">
        <span class="blabel">{{ o.owner_party }}</span>
        <strong>{{ formatVnd(o.pending) }}</strong>
        <span class="hint">chờ xác nhận · ship ứng {{ formatVnd(o.advance) }} · đã chuyển {{ formatVnd(o.confirmed) }}</span>
      </div>
    </div>

    <div class="bchips" role="group" aria-label="Lọc theo trạng thái">
      <button v-for="f in FILTERS" :key="f.id" type="button" class="bchip" :aria-pressed="filter === f.id" @click="filter = f.id">{{ f.label }}</button>
    </div>

    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r: HandoverRow) => r.name" :loading="loading" empty-title="Chưa có phiếu bàn giao">
      <template #cell-net_amount="{ row }">{{ formatVnd(row.net_amount) }}</template>
      <template #cell-ship_advance="{ row }">{{ formatVnd(row.ship_advance) }}</template>
      <template #cell-status="{ row }"><BaseStatusPill :label="HANDOVER_STATUS[row.status as HandoverRow['status']].label" :tone="HANDOVER_STATUS[row.status as HandoverRow['status']].tone" /></template>
      <template #cell-creation="{ row }">{{ formatDate(row.creation, true) }}</template>
      <template #cell-actions="{ row }">
        <button v-if="row.status === 'PENDING' && row.receiver === me" type="button" class="bbtn primary" @click="confirming = row">Xác nhận nhận tiền</button>
        <button v-if="row.status === 'PENDING' && row.keeper === me" type="button" class="bbtn danger" @click="cancelIt(row)">Huỷ</button>
      </template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="creating" title="Lập phiếu bàn giao tiền" @close="creating = false">
      <form class="bform" novalidate @submit.prevent="submit">
        <div class="bfield full"><BaseComboSelect v-model="owner" :options="ownerOptions" label="Chủ hàng" /></div>
        <div class="bfield full"><BaseComboSelect v-model="receiver" :options="options.receivers" label="Người nhận" /></div>
        <div class="bfield full"><label for="ho-wh">Kho</label><input id="ho-wh" v-model="warehouse" placeholder="Kho chính" /></div>
        <template v-for="(it, i) in items" :key="i">
          <div class="bfield"><label :for="`ho-job-${i}`">Mã công việc</label><input :id="`ho-job-${i}`" v-model="it.job" /></div>
          <div class="bfield"><BaseMoneyInput v-model="it.amount" label="Số tiền" /></div>
        </template>
        <div class="bfield full">
          <div>
            <button type="button" class="bbtn" @click="items.push({ job: '', amount: '' })">Thêm khoản</button>
            <button v-if="items.length > 1" type="button" class="bbtn" @click="items.pop()">Bớt khoản</button>
          </div>
        </div>
        <div class="bfield full"><BaseMoneyInput v-model="advance" label="Phí ship thủ kho đã ứng" /></div>
        <div class="bfield full"><label for="ho-note">Ghi chú</label><textarea id="ho-note" v-model="note" rows="2" /></div>
        <p class="bnote full" aria-live="polite">Tổng bàn giao {{ formatVnd(total) }} · thực chuyển {{ formatVnd(net) }}</p>
        <p v-if="touched && problem" class="bnote error full" role="alert">{{ problem }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="creating = false">Đóng</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="submit">Lập phiếu</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseBottomSheet :open="confirming !== null" title="Xác nhận nhận tiền" @close="confirming = null">
      <p v-if="confirming" class="hint">Phiếu {{ confirming.name }}: nhận {{ formatVnd(confirming.net_amount) }} từ {{ confirming.keeper }}.</p>
      <div class="bfield">
        <label for="ho-photo">Ảnh phiếu ký (đường dẫn tệp đã tải lên, ví dụ /private/files/phieu-01.jpg)</label>
        <input id="ho-photo" v-model="photo" autocomplete="off" />
      </div>
      <template #footer>
        <button type="button" class="bbtn" @click="confirming = null">Đóng</button>
        <button type="button" class="bbtn primary" :disabled="busy || photo.trim() === ''" @click="confirmIt">Xác nhận</button>
      </template>
    </BaseBottomSheet>
  </div>
</template>
