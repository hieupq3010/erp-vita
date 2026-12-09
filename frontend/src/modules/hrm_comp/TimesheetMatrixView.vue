<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { toCsv } from '../../core/format'
import { addSupplement, closePeriod, exportTimesheet, exportTimesheetXlsx, fetchPeriodState, fetchTimesheet, fetchTimesheetList, lockPeriod, unlockPeriod } from './api'
import { canEditPeriod, DAY_STATUS_LABEL, daysInPeriod, isPeriod, isWeekend, nextActions, PERIOD_STATE_LABEL, periodOf, shiftPeriod, validateSupplement } from './logic'
import { codeOf, legend, mapLimit } from './matrix'
import type { MonthSummary, PeriodState } from './types'
import { fold } from '../../core/format'

const period = ref(periodOf(new Date()))
const state = ref<PeriodState>('OPEN')
const rows = ref<MonthSummary[]>([])
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const q = ref('')
const onlyIssues = ref(false)
const picked = ref<MonthSummary | null>(null)
const confirm = ref<'close' | 'lock' | null>(null)
const unlockOpen = ref(false)
const unlockReason = ref('')
const suppOpen = ref(false)
const supp = ref({ employee: '', at: '', reason: '' })

const days = computed(() => daysInPeriod(period.value))
const canLockUnlock = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'lock_unlock'))
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'write'))
const canSubmit = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'submit'))
const canExport = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'export'))
const actions = computed(() => nextActions(state.value, canLockUnlock.value))
const LEGEND = legend()

const shown = computed(() => {
  const n = fold(q.value.trim())
  return rows.value.filter((r) => (n === '' || fold(r.employee).includes(n)) && (!onlyIssues.value || r.vang + r.thieu_cham + r.can_giai_trinh > 0))
})
const totals = computed(() => {
  const t = { cong: 0, phep: 0, muon: 0, som: 0, vang: 0, thieu: 0 }
  for (const r of shown.value) {
    t.cong += Number(r.tong_cong) || 0
    t.phep += Number(r.cong_phep) || 0
    t.muon += r.lan_muon
    t.som += r.lan_som
    t.vang += r.vang
    t.thieu += r.thieu_cham
  }
  return t
})
const fmt = (n: number): string => (Math.round(n * 100) / 100).toLocaleString('vi-VN')

async function load(): Promise<void> {
  if (!isPeriod(period.value)) return
  loading.value = true
  error.value = null
  try {
    const [st, list] = await Promise.all([fetchPeriodState(period.value), fetchTimesheetList(period.value)])
    state.value = st.state
    // Danh sách tổng hợp không kèm chi tiết ngày: nạp từng người (tối đa 6 yêu cầu song song) để dựng ma trận.
    rows.value = await mapLimit(list, 6, async (r) => (r.days ? r : (await fetchTimesheet(r.employee, period.value)).summary))
  } catch (e) {
    if (e instanceof Error && 'status' in e && (e as { status: number }).status === 403) forbidden.value = (e as { code?: string }).code ?? 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được bảng công.')
  } finally {
    loading.value = false
  }
}
watch(period, () => void load(), { immediate: true })

async function run(fn: () => Promise<void>, ok: string, fallback: string): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    await load()
  } catch (e) {
    toastError(describeError(e, fallback))
  } finally {
    busy.value = false
    confirm.value = null
  }
}
const aggregate = (): Promise<void> => run(async () => void (await closePeriod(period.value)), 'Đã tổng hợp và chốt công.', 'Không chốt được công.')
const lock = (): Promise<void> => run(async () => void (await lockPeriod(period.value)), 'Đã khóa kỳ công.', 'Không khóa được kỳ.')
function unlock(): Promise<void> {
  if (unlockReason.value.trim() === '') {
    toastError('Bắt buộc nhập lý do mở lại kỳ.')
    return Promise.resolve()
  }
  return run(
    async () => {
      await unlockPeriod(period.value, unlockReason.value.trim())
      unlockOpen.value = false
      unlockReason.value = ''
    },
    'Đã mở lại kỳ công.',
    'Không mở lại được kỳ.',
  )
}
function sendSupp(): Promise<void> {
  const msg = validateSupplement(supp.value.reason, supp.value.at, new Date().toISOString(), false)
  if (supp.value.employee === '' || msg !== null) {
    toastError(supp.value.employee === '' ? 'Chọn nhân viên.' : (msg ?? ''))
    return Promise.resolve()
  }
  return run(
    async () => {
      await addSupplement(supp.value.employee, supp.value.at, supp.value.reason.trim())
      suppOpen.value = false
      supp.value = { employee: '', at: '', reason: '' }
    },
    'Đã bổ sung lần chấm.',
    'Không bổ sung được lần chấm.',
  )
}
async function exportCsv(): Promise<void> {
  busy.value = true
  try {
    const x = await exportTimesheet(period.value)
    const cols = x.header.map((h, i) => ({ key: String(i), label: h }))
    const body = [...x.rows, x.total_row].map((r) => Object.fromEntries(r.map((v, i) => [String(i), v])))
    const url = URL.createObjectURL(new Blob([`﻿${toCsv(body, cols)}`], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `bang-cong-${period.value}.csv`
    a.click()
    URL.revokeObjectURL(url)
    toastOk('Đã xuất bảng công.')
  } catch (e) {
    toastError(describeError(e, 'Không xuất được bảng công.'))
  } finally {
    busy.value = false
  }
}
async function exportXlsx(): Promise<void> {
  busy.value = true
  try {
    const x = await exportTimesheetXlsx(period.value)
    const bin = atob(x.content_base64)
    const bytes = Uint8Array.from(bin, (ch) => ch.charCodeAt(0))
    const url = URL.createObjectURL(new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
    const a = document.createElement('a')
    a.href = url
    a.download = x.filename
    a.click()
    URL.revokeObjectURL(url)
    toastOk('Đã xuất Excel.')
  } catch (e) {
    toastError(describeError(e, 'Không xuất được Excel.'))
  } finally {
    busy.value = false
  }
}
const shiftMonth = (p: string, d: number): string => shiftPeriod(p, d) ?? p
const cell = (r: MonthSummary, d: number): ReturnType<typeof codeOf> => codeOf(r.days?.[d - 1]?.status ?? 'NOT_YET')
const tone = (s: PeriodState): 'success' | 'warning' | 'neutral' => (s === 'OPEN' ? 'warning' : s === 'CLOSED' ? 'success' : 'neutral')
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="timesheet">
    <BasePageHeader eyebrow="Nhân sự" title="Bảng công tháng">
      <template #actions>
        <BaseStatusPill :label="PERIOD_STATE_LABEL[state]" :tone="tone(state)" />
        <button v-if="actions.includes('close') && canSubmit" type="button" class="bbtn primary" :disabled="busy" @click="confirm = 'close'">Tổng hợp & chốt công</button>
        <button v-if="actions.includes('lock') && canLockUnlock" type="button" class="bbtn primary" :disabled="busy" @click="confirm = 'lock'">Khóa kỳ</button>
        <button v-if="actions.includes('unlock')" type="button" class="bbtn" :disabled="busy" @click="unlockOpen = true">Mở lại kỳ</button>
        <button v-if="canWrite && canEditPeriod(state)" type="button" class="bbtn" @click="suppOpen = true">Bổ sung lần chấm</button>
        <button v-if="canExport" type="button" class="bbtn" :disabled="busy" @click="exportCsv">Tải CSV</button>
        <button v-if="canExport" type="button" class="bbtn" :disabled="busy" @click="exportXlsx">Tải Excel</button>
      </template>
    </BasePageHeader>

    <BaseFilterBar v-model:search="q" placeholder="Tìm mã nhân viên…">
      <button type="button" class="bbtn" aria-label="Kỳ trước" @click="period = shiftMonth(period, -1)">‹</button>
      <input v-model="period" type="month" aria-label="Kỳ công" />
      <button type="button" class="bbtn" aria-label="Kỳ sau" @click="period = shiftMonth(period, 1)">›</button>
      <label class="bcheck"><input v-model="onlyIssues" type="checkbox" /> Chỉ người có bất thường</label>
    </BaseFilterBar>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading" aria-busy="true"><span v-for="n in 6" :key="n" class="bskel" style="height: 28px; margin-bottom: 8px" /></div>
    <div v-else-if="shown.length === 0" class="bempty"><strong>Không có dữ liệu công</strong>Kỳ này chưa có nhân viên hoặc bộ lọc không khớp.</div>
    <template v-else>
      <div class="mx-wrap" tabindex="0" role="region" aria-label="Bảng công, cuộn ngang để xem đủ các ngày">
        <table class="mx">
          <thead>
            <tr>
              <th scope="col" class="mx-name">Nhân viên</th>
              <th v-for="d in days" :key="d" scope="col" class="mx-day" :class="{ wk: isWeekend(period, d) }">{{ d }}</th>
              <th scope="col" class="mx-sum">Công</th><th scope="col" class="mx-sum">Phép</th><th scope="col" class="mx-sum">Muộn</th><th scope="col" class="mx-sum">Sớm</th><th scope="col" class="mx-sum">Vắng</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in shown" :key="r.employee" class="mx-row" tabindex="0" @click="picked = r" @keydown.enter="picked = r">
              <th scope="row" class="mx-name">{{ r.employee }}</th>
              <td v-for="d in days" :key="d" class="mx-day" :class="{ wk: isWeekend(period, d) }">
                <i class="code" :class="`t-${cell(r, d).tone}`" :title="`Ngày ${d}: ${cell(r, d).label}`">{{ cell(r, d).sym }}</i>
              </td>
              <td class="mx-sum strong">{{ r.tong_cong }}</td><td class="mx-sum">{{ r.cong_phep }}</td>
              <td class="mx-sum" :class="{ warn: r.lan_muon > 0 }">{{ r.lan_muon }}</td><td class="mx-sum" :class="{ warn: r.lan_som > 0 }">{{ r.lan_som }}</td><td class="mx-sum" :class="{ bad: r.vang > 0 }">{{ r.vang }}</td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" class="mx-name">Tổng ({{ shown.length }} người)</th>
              <td :colspan="days" />
              <td class="mx-sum strong">{{ fmt(totals.cong) }}</td><td class="mx-sum">{{ fmt(totals.phep) }}</td><td class="mx-sum">{{ totals.muon }}</td><td class="mx-sum">{{ totals.som }}</td><td class="mx-sum">{{ totals.vang }}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <ul class="mx-cards">
        <li v-for="r in shown" :key="r.employee">
          <button type="button" @click="picked = r">
            <strong>{{ r.employee }}</strong>
            <span>Công {{ r.tong_cong }}/{{ r.standard }} · Phép {{ r.cong_phep }} · Muộn {{ r.lan_muon }} · Vắng {{ r.vang }}</span>
            <span class="strip"><i v-for="d in days" :key="d" class="code" :class="`t-${cell(r, d).tone}`">{{ cell(r, d).sym }}</i></span>
          </button>
        </li>
      </ul>
      <details class="mx-legend">
        <summary>Chú giải ký hiệu</summary>
        <ul><li v-for="c in LEGEND" :key="c.sym + c.label"><i class="code" :class="`t-${c.tone}`">{{ c.sym }}</i> {{ c.label }}</li></ul>
      </details>
    </template>

    <BaseSlideOverDrawer :open="picked !== null" :title="picked ? `Công ${picked.employee} · ${period}` : ''" @close="picked = null">
      <template v-if="picked">
        <dl class="bstats">
          <div class="bstat"><dt>Tổng công</dt><dd>{{ picked.tong_cong }}<small> / {{ picked.standard }}</small></dd></div>
          <div class="bstat"><dt>Công làm</dt><dd>{{ picked.cong_lam }}</dd></div>
          <div class="bstat"><dt>Công tác</dt><dd>{{ picked.cong_tac }}</dd></div>
          <div class="bstat"><dt>Nghỉ phép</dt><dd>{{ picked.cong_phep }}</dd></div>
          <div class="bstat"><dt>Muộn / sớm</dt><dd>{{ picked.lan_muon }} / {{ picked.lan_som }}</dd></div>
          <div class="bstat"><dt>Cần giải trình</dt><dd>{{ picked.can_giai_trinh }}</dd></div>
        </dl>
        <table v-if="picked.days" class="btable">
          <thead><tr><th scope="col">Ngày</th><th scope="col">Trạng thái</th><th scope="col">Công</th><th scope="col">Giờ</th></tr></thead>
          <tbody>
            <tr v-for="d in picked.days" :key="d.day"><td>{{ d.day.slice(8) }}</td><td>{{ DAY_STATUS_LABEL[d.status] ?? d.status }}<span v-if="d.can_giai_trinh"> (cần giải trình)</span></td><td>{{ d.counted }}</td><td>{{ d.gio_lam }}</td></tr>
          </tbody>
        </table>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="unlockOpen" title="Mở lại kỳ công" @close="unlockOpen = false">
      <div class="bfield"><label for="ul-r">Lý do mở lại kỳ (bắt buộc)</label><input id="ul-r" v-model="unlockReason" autocomplete="off" /></div>
      <template #footer><button type="button" class="bbtn" @click="unlockOpen = false">Hủy</button><button type="button" class="bbtn primary" :disabled="busy" @click="unlock">Mở lại kỳ</button></template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="suppOpen" title="Bổ sung lần chấm" @close="suppOpen = false">
      <div class="bform">
        <div class="bfield full">
          <label for="sp-e">Nhân viên</label>
          <select id="sp-e" v-model="supp.employee"><option value="">Chọn nhân viên…</option><option v-for="r in rows" :key="r.employee" :value="r.employee">{{ r.employee }}</option></select>
        </div>
        <div class="bfield"><label for="sp-a">Thời điểm</label><input id="sp-a" v-model="supp.at" type="datetime-local" /></div>
        <div class="bfield"><label for="sp-r">Lý do</label><input id="sp-r" v-model="supp.reason" autocomplete="off" /></div>
      </div>
      <template #footer><button type="button" class="bbtn" @click="suppOpen = false">Hủy</button><button type="button" class="bbtn primary" :disabled="busy" @click="sendSupp">Bổ sung</button></template>
    </BaseSlideOverDrawer>

    <BaseConfirmModal :open="confirm !== null" :title="confirm === 'close' ? 'Tổng hợp và chốt công?' : 'Khóa kỳ công?'" :message="confirm === 'close' ? 'Chụp tổng hợp mọi nhân viên đang làm việc. Sau khi chốt không sửa được công.' : 'Sau khi khóa chỉ người có quyền khóa/mở khóa mới mở lại được.'" :confirm-label="confirm === 'close' ? 'Chốt công' : 'Khóa kỳ'" :busy="busy" @cancel="confirm = null" @confirm="confirm === 'close' ? aggregate() : lock()" />
  </div>
</template>

<style scoped>
.mx-wrap { overflow: auto; border-bottom: 1px solid var(--color-border-subtle); max-height: calc(100dvh - 260px); }
.mx { border-collapse: separate; border-spacing: 0; font-size: var(--font-size-12); min-width: 100%; }
.mx th, .mx td { padding: 0; border-bottom: 1px solid var(--color-border-subtle); height: 32px; text-align: center; white-space: nowrap; }
.mx thead th { position: sticky; top: 0; z-index: 2; background: var(--v-bg-page); color: var(--color-semantic-success); font-weight: var(--font-weight-medium); border-bottom: 1px solid var(--color-border-default); }
.mx .mx-name { position: sticky; left: 0; z-index: 1; background: var(--v-bg-page); text-align: left; padding: 0 var(--space-10); min-width: 96px; font-weight: var(--font-weight-medium); color: var(--color-text-strong); border-right: 1px solid var(--color-border-subtle); }
.mx thead .mx-name { z-index: 3; }
.mx .mx-day { min-width: 22px; width: 22px; }
.mx .wk { background: var(--color-surface-muted); }
.mx .mx-sum { min-width: 40px; padding: 0 var(--space-6); font-variant-numeric: tabular-nums; color: var(--color-text-body); }
.mx .strong { font-weight: var(--font-weight-bold); color: var(--color-text-strong); }
.mx .warn { color: var(--color-text-body); background: var(--color-semantic-warning-bg); }
.mx .bad { color: var(--color-semantic-danger-text); font-weight: var(--font-weight-medium); }
.mx-row { cursor: pointer; }
.mx-row:hover th, .mx-row:hover td { background: var(--color-surface-hover); }
.mx-row:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: -2px; }
.mx tfoot th, .mx tfoot td { position: sticky; bottom: 0; background: var(--v-bg-page); border-top: 1px solid var(--color-border-default); font-weight: var(--font-weight-medium); }
.code { display: inline-flex; align-items: center; justify-content: center; min-width: 20px; height: 22px; padding: 0 1px; border-radius: 3px; font-style: normal; font-size: var(--font-size-11); font-weight: var(--font-weight-medium); }
.t-ok { background: var(--color-semantic-success-bg); color: var(--color-semantic-success-heading); }
.t-half { background: var(--color-semantic-warning-bg); color: var(--color-text-body); }
.t-warn { background: var(--color-semantic-warning-border); color: var(--color-text-strong); }
.t-leave { background: var(--color-brand-primary-tint10); color: var(--color-brand-primary-strong); }
.t-trip { background: var(--color-surface-chip); color: var(--color-text-strong); }
.t-bad { background: var(--v-danger-bg); color: var(--color-semantic-danger-text); }
.t-off, .t-none { color: var(--color-text-faint); }
.mx-cards { display: none; list-style: none; margin: 0; padding: 0; }
.mx-cards button { display: flex; flex-direction: column; gap: var(--space-4); width: 100%; text-align: left; border: 0; border-bottom: 1px solid var(--color-border-subtle); background: none; padding: var(--space-12) 0; font: inherit; font-size: var(--font-size-13); cursor: pointer; }
.strip { display: grid; grid-template-columns: repeat(auto-fill, 22px); gap: 2px; }
.strip .code { width: 22px; min-width: 0; }
.mx-legend { margin-top: var(--space-12); font-size: var(--font-size-13); }
.mx-legend ul { list-style: none; margin: var(--space-8) 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--space-8) var(--space-16); }
@media (max-width: 768px) {
  .mx-wrap { display: none; }
  .mx-cards { display: block; }
}
</style>
