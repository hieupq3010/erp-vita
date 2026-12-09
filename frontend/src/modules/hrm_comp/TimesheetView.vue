<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import StatusBadge from '../../core/components/StatusBadge.vue'
import { session } from '../../core/session'
import { addSupplement, closePeriod, exportTimesheet, fetchTimesheet, lockPeriod, unlockPeriod } from './api'
import { canEditPeriod, DAY_STATUS_LABEL, entitledCong, isPeriod, nextActions, PERIOD_STATE_LABEL, periodOf, shiftPeriod, validateSupplement } from './logic'
import type { ExportSheet, MonthSheet, PeriodState } from './types'

const uid = useId()
const period = ref(periodOf(new Date()))
const employee = ref('')
const sheet = ref<MonthSheet | null>(null)
const exported = ref<ExportSheet | null>(null)
const state = ref<PeriodState>('OPEN')
const suppAt = ref('')
const suppReason = ref('')
const unlockReason = ref('')
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const canLockUnlock = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'lock_unlock'))
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'write'))
const canExport = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'export'))
const actions = computed(() => nextActions(state.value, canLockUnlock.value))
const entitled = computed(() => {
  const s = sheet.value?.summary
  return s === undefined ? null : entitledCong(s.tong_cong, s.cong_phep, s.standard)
})

async function run(fn: () => Promise<void>, fallback: string): Promise<void> {
  busy.value = true
  error.value = null
  try {
    await fn()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, fallback)
  } finally {
    busy.value = false
  }
}

const load = (): Promise<void> =>
  run(async () => {
    if (!isPeriod(period.value)) {
      error.value = 'Kỳ phải có dạng YYYY-MM.'
      return
    }
    sheet.value = await fetchTimesheet(employee.value.trim(), period.value)
    state.value = sheet.value.state
  }, 'Không tải được bảng công.')

function move(delta: number): void {
  const next = shiftPeriod(period.value, delta)
  if (next !== null) period.value = next
}

const transition = (kind: 'close' | 'lock' | 'unlock'): Promise<void> =>
  run(async () => {
    if (kind === 'unlock' && unlockReason.value.trim() === '') {
      error.value = 'Bắt buộc nhập lý do mở lại kỳ.'
      return
    }
    const r = kind === 'close' ? await closePeriod(period.value) : kind === 'lock' ? await lockPeriod(period.value) : await unlockPeriod(period.value, unlockReason.value.trim())
    state.value = r.state
    if (employee.value.trim() !== '') sheet.value = await fetchTimesheet(employee.value.trim(), period.value)
  }, 'Không đổi được trạng thái kỳ.')

const supplement = (): Promise<void> =>
  run(async () => {
    const msg = validateSupplement(suppReason.value, suppAt.value, new Date().toISOString(), false)
    if (msg !== null) {
      error.value = msg
      return
    }
    await addSupplement(employee.value.trim(), suppAt.value, suppReason.value.trim())
    suppReason.value = ''
    sheet.value = await fetchTimesheet(employee.value.trim(), period.value)
  }, 'Không bổ sung được lần chấm.')

const doExport = (): Promise<void> =>
  run(async () => {
    exported.value = await exportTimesheet(period.value)
  }, 'Không xuất được bảng công.')
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="ts-title" data-testid="timesheet">
    <div class="page-head">
      <h1 id="ts-title">Bảng công tháng</h1>
      <StatusBadge :status="state" :label="PERIOD_STATE_LABEL[state]" />
    </div>
    <p v-if="error" class="state error" role="alert" data-testid="ts-error">{{ error }}</p>
    <form class="panel" novalidate @submit.prevent="load">
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-p`">Kỳ (YYYY-MM)</label>
          <input :id="`${uid}-p`" v-model="period" name="period" autocomplete="off" />
        </div>
        <div class="field">
          <label :for="`${uid}-e`">Mã nhân viên</label>
          <input :id="`${uid}-e`" v-model="employee" name="employee" autocomplete="off" />
        </div>
      </div>
      <div class="form-actions">
        <button type="button" class="btn" @click="move(-1)">Kỳ trước</button>
        <button type="button" class="btn" @click="move(1)">Kỳ sau</button>
        <button type="submit" class="btn primary" :disabled="busy || employee.trim() === ''">Xem</button>
        <button v-if="canExport" type="button" class="btn" :disabled="busy" @click="doExport">Xuất bảng</button>
      </div>
    </form>

    <section v-if="sheet" class="panel" aria-labelledby="ts-sum" data-testid="ts-summary">
      <h2 id="ts-sum">Tổng hợp {{ sheet.summary.employee }}</h2>
      <p v-if="sheet.frozen" class="hint">Số liệu đã chốt, không tính lại.</p>
      <dl>
        <dt>Tổng công</dt><dd data-testid="ts-total">{{ sheet.summary.tong_cong }} / {{ sheet.summary.standard }}</dd>
        <dt>Công làm / công tác / lễ</dt><dd>{{ sheet.summary.cong_lam }} / {{ sheet.summary.cong_tac }} / {{ sheet.summary.cong_le }}</dd>
        <dt>Nghỉ phép (hiển thị riêng)</dt><dd>{{ sheet.summary.cong_phep }}</dd>
        <dt>Công hưởng phép</dt><dd data-testid="ts-entitled">{{ entitled ?? '—' }}</dd>
        <dt>Muộn / sớm</dt><dd>{{ sheet.summary.lan_muon }} lần ({{ sheet.summary.phut_muon }} phút) / {{ sheet.summary.lan_som }} lần ({{ sheet.summary.phut_som }} phút)</dd>
        <dt>Vắng / thiếu chấm / cần giải trình</dt><dd>{{ sheet.summary.vang }} / {{ sheet.summary.thieu_cham }} / {{ sheet.summary.can_giai_trinh }}</dd>
      </dl>
      <table v-if="sheet.summary.days" class="data-table">
        <caption>Chi tiết theo ngày</caption>
        <thead><tr><th scope="col">Ngày</th><th scope="col">Trạng thái</th><th scope="col">Công</th><th scope="col">Giờ</th></tr></thead>
        <tbody>
          <tr v-for="d in sheet.summary.days" :key="d.day">
            <th scope="row">{{ d.day.slice(8) }}</th>
            <td>{{ DAY_STATUS_LABEL[d.status] ?? d.status }}<span v-if="d.can_giai_trinh"> (cần giải trình)</span></td>
            <td>{{ d.counted }}</td>
            <td>{{ d.gio_lam }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="panel" aria-labelledby="ts-period" data-testid="ts-period">
      <h2 id="ts-period">Chốt công và khóa kỳ</h2>
      <div v-if="actions.includes('unlock')" class="field">
        <label :for="`${uid}-u`">Lý do mở lại kỳ</label>
        <input :id="`${uid}-u`" v-model="unlockReason" name="unlock_reason" autocomplete="off" />
      </div>
      <div class="form-actions">
        <button v-if="actions.includes('close')" type="button" class="btn primary" :disabled="busy" @click="transition('close')">Chốt công</button>
        <button v-if="actions.includes('lock')" type="button" class="btn primary" :disabled="busy" @click="transition('lock')">Khóa kỳ</button>
        <button v-if="actions.includes('unlock')" type="button" class="btn" :disabled="busy" @click="transition('unlock')">Mở lại kỳ</button>
      </div>
      <p class="hint">Sau khi chốt hoặc khóa không sửa được công; mở lại cần quyền khóa/mở khóa (server kiểm tra).</p>
    </section>

    <form v-if="canWrite && canEditPeriod(state)" class="panel" novalidate aria-labelledby="ts-supp" @submit.prevent="supplement">
      <h2 id="ts-supp">Bổ sung lần chấm</h2>
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-a`">Thời điểm</label>
          <input :id="`${uid}-a`" v-model="suppAt" type="datetime-local" name="at" />
        </div>
        <div class="field">
          <label :for="`${uid}-r`">Lý do (bắt buộc)</label>
          <input :id="`${uid}-r`" v-model="suppReason" name="reason" autocomplete="off" />
        </div>
      </div>
      <div class="form-actions"><button type="submit" class="btn primary" :disabled="busy">Bổ sung</button></div>
    </form>

    <section v-if="exported" class="panel" aria-labelledby="ts-exp" data-testid="ts-export">
      <h2 id="ts-exp">Bảng xuất ({{ exported.rows.length }} nhân viên)</h2>
      <p class="hint">Dòng Cộng: {{ exported.total_row[exported.total_row.length - 1] }}. Khung ký: {{ exported.signatures.join(' / ') }}.</p>
    </section>
  </section>
</template>
