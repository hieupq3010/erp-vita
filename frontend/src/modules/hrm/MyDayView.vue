<script setup lang="ts">
import { computed, ref } from 'vue'
import { can } from '../../core/access'
import { callMethod, listDocs } from '../../core/api'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { methodPath } from '../../core/docConfig'
import { formatCell } from '../../core/format'
import { session } from '../../core/session'
import { checkFences, validCoords, type Fence, type FenceCheck } from './geofence'

interface Day {
  date: string
  status: string
  cong: string
  cong_leave: string
  late_min: number
  early_min: number
  hours: string
  needs_explanation: boolean
  /** Số lần chấm công trong ngày. */
  punches: number
}
interface Balance {
  year: number
  carryover: string
  accrued_ytd: string
  approved_used: string
  pending_reserved: string
  remaining: string
}
interface CheckinResult {
  name: string
  inside_geofence: boolean
  geofence: string | null
  distance_m: number | null
  geocoding_queued: boolean
}

const day = ref<Day | null>(null)
const balance = ref<Balance | null>(null)
const fences = ref<Fence[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const geoError = ref<string | null>(null)
const locating = ref(false)
const preview = ref<FenceCheck | null>(null)
const result = ref<CheckinResult | null>(null)
const position = ref<{ lat: number; lng: number; accuracy: number } | null>(null)

const canCheckin = computed(() => session.data !== null && can(session.data, 'mod_hrm', 'create'))
const canTrip = computed(() => session.data !== null && session.data.modules['mod_approvals'] === true && can(session.data, 'mod_approvals', 'create'))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const [d, b, f] = await Promise.all([
      callMethod<Day>(methodPath('mod_hrm', 'hrm.my_day')),
      callMethod<Balance>(methodPath('mod_hrm', 'hrm.my_balance')),
      listDocs<Record<string, unknown>>('Vita Geofence').catch(() => []),
    ])
    day.value = d
    balance.value = b
    fences.value = f.map((r) => ({ name: String(r['geofence_name'] ?? r['name']), lat: Number(r['lat']), lng: Number(r['lng']), radius_m: Number(r['radius_m']) }))
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được ngày làm việc.')
  } finally {
    loading.value = false
  }
}
void load()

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
    const lat = p.coords.latitude
    const lng = p.coords.longitude
    if (!validCoords(lat, lng)) {
      geoError.value = 'Toạ độ nhận được không hợp lệ.'
      return
    }
    position.value = { lat, lng, accuracy: Math.round(p.coords.accuracy) }
    preview.value = checkFences(lat, lng, fences.value)
    // Chỉ gửi (lat, lng) và độ chính xác; không gửi địa chỉ, không gọi dịch vụ geocoding bên ngoài.
    result.value = await callMethod<CheckinResult>(methodPath('mod_hrm', 'hrm.checkin'), { lat, lng, accuracy: position.value.accuracy })
    day.value = await callMethod<Day>(methodPath('mod_hrm', 'hrm.my_day'))
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else if (e instanceof Error && !('status' in e)) geoError.value = geoMessage(e)
    else geoError.value = describeError(e, geoMessage(e))
  } finally {
    locating.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="myday-title" data-testid="my-day">
    <div class="page-head">
      <h1 id="myday-title">Ngày làm việc của tôi</h1>
      <div class="head-actions">
        <router-link to="/vita/hrm/leave" class="btn">Đơn nghỉ phép</router-link>
        <router-link v-if="canTrip" to="/vita/hrm/trip" class="btn" data-testid="trip-link">Xin đi công tác</router-link>
      </div>
    </div>

    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>
    <p v-else-if="error" class="state error" role="alert">{{ error }} <button type="button" class="btn" @click="load">Thử lại</button></p>
    <template v-else-if="day && balance">
      <section class="panel" aria-labelledby="day-h" data-testid="day-card">
        <h2 id="day-h">Hôm nay, {{ formatCell(day.date, 'date') }}</h2>
        <dl class="fields">
          <div><dt>Trạng thái</dt><dd data-testid="day-status">{{ day.status }}</dd></div>
          <div><dt>Công</dt><dd>{{ day.cong }}</dd></div>
          <div><dt>Giờ làm</dt><dd>{{ day.hours }}</dd></div>
          <div><dt>Đi muộn (phút)</dt><dd>{{ day.late_min }}</dd></div>
          <div><dt>Về sớm (phút)</dt><dd>{{ day.early_min }}</dd></div>
          <div><dt>Lần chấm công</dt><dd data-testid="punch-count">{{ day.punches }}</dd></div>
        </dl>
        <p v-if="day.needs_explanation" class="notice" role="note">Ngày này cần giải trình công.</p>

        <div class="form-actions">
          <button v-if="canCheckin" type="button" class="btn primary" :disabled="locating" data-testid="checkin-btn" @click="checkin">{{ locating ? 'Đang lấy vị trí…' : 'Chấm công bằng vị trí' }}</button>
          <p v-else class="hint" data-testid="checkin-denied">Vị trí của bạn không có quyền chấm công.</p>
        </div>
        <p class="hint">Chỉ toạ độ (vĩ độ, kinh độ) được gửi lên máy chủ. Hệ thống kiểm tra bán kính với hàng rào chấm công, không tra cứu địa chỉ ở dịch vụ bên ngoài.</p>
        <p v-if="geoError" class="state error" role="alert" data-testid="geo-error">{{ geoError }}</p>

        <div v-if="result" class="notice" role="status" data-testid="checkin-result">
          <p v-if="result.inside_geofence" data-testid="checkin-inside">Chấm công thành công: trong phạm vi {{ result.geofence }}, cách tâm {{ result.distance_m }} m.</p>
          <p v-else data-testid="checkin-outside">Đã ghi nhận nhưng ngoài phạm vi hàng rào{{ result.geofence ? ` ${result.geofence}` : '' }}{{ result.distance_m !== null ? `, cách ${result.distance_m} m` : '' }}.</p>
          <p v-if="preview && position" class="hint" data-testid="checkin-preview">Kiểm tra nhanh trên máy: {{ preview.inside ? 'trong phạm vi' : 'ngoài phạm vi' }} (độ chính xác ±{{ position.accuracy }} m). Kết quả chính thức là của máy chủ.</p>
        </div>
      </section>

      <section class="panel" aria-labelledby="bal-h" data-testid="balance-card">
        <h2 id="bal-h">Phép năm {{ balance.year }}</h2>
        <dl class="fields">
          <div><dt>Chuyển từ năm trước</dt><dd>{{ balance.carryover }}</dd></div>
          <div><dt>Tích luỹ đến nay</dt><dd>{{ balance.accrued_ytd }}</dd></div>
          <div><dt>Đã dùng (đã duyệt)</dt><dd>{{ balance.approved_used }}</dd></div>
          <div><dt>Đang chờ duyệt</dt><dd>{{ balance.pending_reserved }}</dd></div>
          <div><dt>Còn lại</dt><dd data-testid="balance-remaining"><strong>{{ balance.remaining }}</strong></dd></div>
        </dl>
      </section>
    </template>
  </section>
</template>
