<script setup lang="ts">
import { ref, useId, watch } from 'vue'
import { describeError } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import {
  OUTSIDE_LABEL,
  deleteGeofence,
  emptyFence,
  fenceError,
  fenceToForm,
  fetchAttendanceConfig,
  saveAttendanceSettings,
  saveGeofence,
  settingsError,
  type AttendanceSettings,
  type FenceForm,
  type FenceRow,
} from './attendanceConfig'
import { useLoad } from './useLoad'

interface FenceTableRow extends FenceRow, Record<string, unknown> {}

const uid = useId()
const COLUMNS: TableColumn[] = [
  { key: 'geofence_name', label: 'Văn phòng' },
  { key: 'coords', label: 'Tọa độ' },
  { key: 'radius_m', label: 'Bán kính (m)' },
  { key: 'branch', label: 'Chi nhánh' },
  { key: 'actions', label: '' },
]

const load = useLoad(fetchAttendanceConfig, 'Không tải được cấu hình chấm công.')
const settings = ref<AttendanceSettings | null>(null)
const fence = ref<FenceForm>(emptyFence())
const fenceMsg = ref<string | null>(null)
const settingsMsg = ref<string | null>(null)
const busy = ref(false)
const toDelete = ref<FenceRow | null>(null)

watch(
  () => load.data.value,
  (d) => {
    if (d !== null) settings.value = { ...d.settings }
  },
  { immediate: true },
)

async function saveSettings(): Promise<void> {
  if (settings.value === null) return
  settingsMsg.value = settingsError(settings.value)
  if (settingsMsg.value !== null) return
  busy.value = true
  try {
    const r = await saveAttendanceSettings(settings.value)
    settings.value = { ...r.settings }
    toastOk(r.changed.length > 0 ? 'Đã lưu cấu hình chấm công' : 'Không có thay đổi')
  } catch (e) {
    settingsMsg.value = describeError(e, 'Không lưu được cấu hình chấm công.')
  } finally {
    busy.value = false
  }
}

async function submitFence(): Promise<void> {
  fenceMsg.value = fenceError(fence.value)
  if (fenceMsg.value !== null) return
  busy.value = true
  try {
    await saveGeofence(fence.value)
    toastOk(fence.value.name === '' ? 'Đã thêm văn phòng' : 'Đã cập nhật văn phòng')
    fence.value = emptyFence()
    await load.reload()
  } catch (e) {
    fenceMsg.value = describeError(e, 'Không lưu được văn phòng.')
  } finally {
    busy.value = false
  }
}

async function confirmDelete(): Promise<void> {
  const row = toDelete.value
  toDelete.value = null
  if (row === null) return
  try {
    await deleteGeofence(row.name)
    toastOk('Đã xóa văn phòng')
    await load.reload()
  } catch (e) {
    toastError(describeError(e, 'Không xóa được văn phòng.'))
  }
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="attendance-config">
    <BasePageHeader eyebrow="Nhân sự" title="Cấu hình chấm công" subtitle="Văn phòng, bán kính, ca làm việc và cách xử lý khi chấm công ngoài văn phòng." />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>

    <template v-if="settings">
      <h3 class="blabel">Ca và chế độ ngoài văn phòng</h3>
      <form class="bform" novalidate data-testid="attendance-settings" @submit.prevent="saveSettings">
        <div class="bfield"><label :for="`${uid}-eff`">Ngày áp dụng</label><input :id="`${uid}-eff`" v-model="settings.effective_date" type="date" /></div>
        <div class="bfield">
          <label :for="`${uid}-mode`">Chế độ ngoài văn phòng</label>
          <select :id="`${uid}-mode`" v-model="settings.outside_mode">
            <option v-for="m in load.data.value?.outside_modes ?? []" :key="m" :value="m">{{ OUTSIDE_LABEL[m] }}</option>
          </select>
        </div>
        <div class="bfield"><label :for="`${uid}-ss`">Giờ bắt đầu ca</label><input :id="`${uid}-ss`" v-model="settings.shift_start" type="time" /></div>
        <div class="bfield"><label :for="`${uid}-se`">Giờ kết thúc ca</label><input :id="`${uid}-se`" v-model="settings.shift_end" type="time" /></div>
        <p class="hint" style="grid-column: 1 / -1">Vị trí chỉ được so với bán kính văn phòng ngay trên máy chủ (Haversine); hệ thống không gọi dịch vụ định vị bên ngoài.</p>
        <p v-if="settingsMsg" class="bnote error" role="alert" style="grid-column: 1 / -1">{{ settingsMsg }}</p>
        <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy">Lưu cấu hình</button></div></div>
      </form>
    </template>

    <h3 class="blabel">Văn phòng và bán kính</h3>
    <BaseDataTable :columns="COLUMNS" :rows="(load.data.value?.geofences ?? []) as FenceTableRow[]" :row-key="(r: FenceTableRow) => r.name" :loading="load.loading.value" empty-title="Chưa có văn phòng nào">
      <template #cell-coords="{ row }">{{ row['lat'] }}, {{ row['lng'] }}</template>
      <template #cell-branch="{ row }">{{ row['branch'] || 'Mọi chi nhánh' }}</template>
      <template #cell-actions="{ row }">
        <button type="button" class="bbtn ghost" @click="fence = fenceToForm(row as FenceRow)">Sửa</button>
        <button type="button" class="bbtn ghost" @click="toDelete = row as FenceRow">Xóa</button>
      </template>
    </BaseDataTable>

    <h3 class="blabel">{{ fence.name === '' ? 'Thêm văn phòng' : 'Sửa văn phòng' }}</h3>
    <form class="bform" novalidate data-testid="geofence-form" @submit.prevent="submitFence">
      <div class="bfield"><label :for="`${uid}-gn`">Tên văn phòng</label><input :id="`${uid}-gn`" v-model="fence.geofence_name" maxlength="140" /></div>
      <div class="bfield">
        <label :for="`${uid}-br`">Chi nhánh</label>
        <select :id="`${uid}-br`" v-model="fence.branch">
          <option value="">Mọi chi nhánh</option>
          <option v-for="b in load.data.value?.branches ?? []" :key="b" :value="b">{{ b }}</option>
        </select>
      </div>
      <div class="bfield"><label :for="`${uid}-lat`">Vĩ độ</label><input :id="`${uid}-lat`" v-model="fence.lat" inputmode="decimal" /></div>
      <div class="bfield"><label :for="`${uid}-lng`">Kinh độ</label><input :id="`${uid}-lng`" v-model="fence.lng" inputmode="decimal" /></div>
      <div class="bfield"><label :for="`${uid}-rad`">Bán kính (m)</label><input :id="`${uid}-rad`" v-model="fence.radius_m" inputmode="numeric" /></div>
      <p v-if="fenceMsg" class="bnote error" role="alert" style="grid-column: 1 / -1">{{ fenceMsg }}</p>
      <div class="bfield full">
        <div>
          <button type="submit" class="bbtn primary" :disabled="busy">{{ fence.name === '' ? 'Thêm văn phòng' : 'Lưu văn phòng' }}</button>
          <button v-if="fence.name !== ''" type="button" class="bbtn ghost" @click="fence = emptyFence()">Hủy sửa</button>
        </div>
      </div>
    </form>
    <BaseConfirmModal :open="toDelete !== null" title="Xóa văn phòng" :message="`Xóa văn phòng ${toDelete?.geofence_name ?? ''}? Nhân viên chấm công sẽ không còn được so với bán kính này.`" confirm-label="Xóa" danger @confirm="confirmDelete" @cancel="toDelete = null" />
  </div>
</template>
