<script setup lang="ts">
import { computed, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { fetchGeofences, fetchMyBalance, fetchMyDay, sendCheckin, type Balance, type CheckinResult, type DayInfo } from './api'
import { checkFences, validCoords, type Fence, type FenceCheck } from './geofence'
import { dayLabel } from './labels'
import { useLoad } from './useLoad'

const geoError = ref<string | null>(null)
const locating = ref(false)
const result = ref<CheckinResult | null>(null)
const preview = ref<{ check: FenceCheck; accuracy: number } | null>(null)
const day = ref<DayInfo | null>(null)
const fences = ref<Fence[]>([])

const load = useLoad<{ day: DayInfo; balance: Balance }>(async () => {
  const [d, b, f] = await Promise.all([fetchMyDay(), fetchMyBalance(), fetchGeofences().catch(() => [])])
  fences.value = f.map((r) => ({ name: String(r['geofence_name'] ?? r['name']), lat: Number(r['lat']), lng: Number(r['lng']), radius_m: Number(r['radius_m']) }))
  day.value = d
  return { day: d, balance: b }
}, 'Không tải được ngày làm việc.')

const canCheckin = computed(() => session.data !== null && can(session.data, 'mod_hrm', 'create'))

function locate(): Promise<GeolocationPosition> {
  return new Promise((resolve, reject) => {
    if (!('geolocation' in navigator)) reject(new Error('unsupported'))
    else navigator.geolocation.getCurrentPosition(resolve, reject, { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 })
  })
}
function geoMessage(e: unknown): string {
  const code = (e as { code?: number }).code
  if (code === 1) return 'Bạn đã từ chối quyền vị trí. Hãy cho phép vị trí cho trang này rồi thử lại.'
  if (code === 2) return 'Không xác định được vị trí. Kiểm tra GPS hoặc kết nối rồi thử lại.'
  if (code === 3) return 'Lấy vị trí quá thời gian. Thử lại.'
  return 'Trình duyệt này không hỗ trợ định vị.'
}

async function checkin(): Promise<void> {
  geoError.value = null
  result.value = null
  preview.value = null
  locating.value = true
  try {
    const p = await locate()
    const { latitude: lat, longitude: lng } = p.coords
    if (!validCoords(lat, lng)) {
      geoError.value = 'Toạ độ nhận được không hợp lệ.'
      return
    }
    const accuracy = Math.round(p.coords.accuracy)
    preview.value = { check: checkFences(lat, lng, fences.value), accuracy }
    // Chỉ gửi (lat, lng) và độ chính xác; không gửi địa chỉ, không gọi dịch vụ geocoding bên ngoài.
    result.value = await sendCheckin(lat, lng, accuracy)
    day.value = await fetchMyDay()
    toastOk('Đã ghi nhận chấm công.')
  } catch (e) {
    if (isForbidden(e)) load.forbidden.value = e.code
    else {
      geoError.value = e instanceof Error && !('status' in e) ? geoMessage(e) : describeError(e, geoMessage(e))
      toastError('Chấm công chưa thành công.')
    }
  } finally {
    locating.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage narrow" data-testid="my-day">
    <BasePageHeader eyebrow="Nhân sự" title="Ngày của tôi" :subtitle="formatDate(day?.date ?? new Date().toISOString().slice(0, 10))">
      <template #actions>
        <button v-if="canCheckin" type="button" class="btn-cta" :disabled="locating" data-testid="checkin-btn" @click="checkin">{{ locating ? 'Đang lấy vị trí…' : 'Chấm công bằng vị trí' }}</button>
      </template>
    </BasePageHeader>

    <div v-if="load.loading.value" aria-busy="true"><span class="bskel" style="height: 80px; margin-bottom: 12px" /><span class="bskel" style="height: 80px" /></div>
    <p v-else-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <template v-else-if="load.data.value && day">
      <span class="blabel">Hôm nay</span>
      <dl class="bstats" data-testid="day-card">
        <div class="bstat"><dt>Trạng thái</dt><dd style="font-size: var(--font-size-16)" data-testid="day-status"><BaseStatusPill :label="dayLabel(day.status)" tone="info" /></dd></div>
        <div class="bstat"><dt>Công</dt><dd>{{ day.cong }}</dd></div>
        <div class="bstat"><dt>Giờ làm</dt><dd>{{ day.hours }}</dd></div>
        <div class="bstat"><dt>Lần chấm</dt><dd data-testid="punch-count">{{ day.punches }}</dd></div>
        <div class="bstat"><dt>Muộn (phút)</dt><dd>{{ day.late_min }}</dd></div>
        <div class="bstat"><dt>Sớm (phút)</dt><dd>{{ day.early_min }}</dd></div>
      </dl>
      <p v-if="day.needs_explanation" class="bnote warn" role="note">Ngày này cần giải trình công.</p>
      <p v-if="!canCheckin" class="bnote" data-testid="checkin-denied">Vị trí của bạn không có quyền chấm công.</p>
      <p v-if="geoError" class="bnote error" role="alert" data-testid="geo-error">{{ geoError }}</p>
      <div v-if="result" class="bnote" role="status" data-testid="checkin-result">
        <span v-if="result.inside_geofence" data-testid="checkin-inside">Chấm công thành công: trong phạm vi {{ result.geofence }}, cách tâm {{ result.distance_m }} m.</span>
        <span v-else data-testid="checkin-outside">Đã ghi nhận nhưng ngoài phạm vi hàng rào{{ result.geofence ? ` ${result.geofence}` : '' }}{{ result.distance_m !== null ? `, cách ${result.distance_m} m` : '' }}.</span>
        <span v-if="preview"> Kiểm tra nhanh trên máy: {{ preview.check.inside ? 'trong phạm vi' : 'ngoài phạm vi' }} (±{{ preview.accuracy }} m). Kết quả chính thức là của máy chủ.</span>
      </div>
      <p class="bnote">Chỉ toạ độ (vĩ độ, kinh độ) được gửi lên máy chủ; hệ thống kiểm tra bán kính với hàng rào chấm công, không tra cứu địa chỉ ở dịch vụ bên ngoài.</p>

      <span class="blabel">Phép năm {{ load.data.value.balance.year }}</span>
      <dl class="bstats" data-testid="balance-card">
        <div class="bstat"><dt>Từ năm trước</dt><dd>{{ load.data.value.balance.carryover }}</dd></div>
        <div class="bstat"><dt>Tích luỹ</dt><dd>{{ load.data.value.balance.accrued_ytd }}</dd></div>
        <div class="bstat"><dt>Đã dùng</dt><dd>{{ load.data.value.balance.approved_used }}</dd></div>
        <div class="bstat"><dt>Chờ duyệt</dt><dd>{{ load.data.value.balance.pending_reserved }}</dd></div>
        <div class="bstat"><dt>Còn lại</dt><dd data-testid="balance-remaining">{{ load.data.value.balance.remaining }}</dd></div>
      </dl>
      <p><router-link to="/vita/hrm/leave" class="bbtn">Xem đơn nghỉ phép</router-link></p>
    </template>
  </div>
</template>
