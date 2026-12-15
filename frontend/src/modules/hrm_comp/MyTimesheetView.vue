<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { fetchDayPunches, fetchMyMonth } from './api'
import { DAY_STATUS_LABEL, groupByWeek, isPeriod, periodOf, shiftPeriod } from './logic'
import type { DayCell, DayPunches, MyMonthSheet } from './types'

const period = ref(periodOf(new Date()))
const sheet = ref<MyMonthSheet | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const picked = ref<DayCell | null>(null)
const punches = ref<DayPunches | null>(null)
const punchError = ref<string | null>(null)

const WEEKDAY = ['CN', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7']
const dow = (day: string): string => WEEKDAY[new Date(`${day}T00:00:00Z`).getUTCDay()] ?? ''
const dayNo = (day: string): string => day.slice(8)
const label = (s: string): string => DAY_STATUS_LABEL[s] ?? s
const tone = (s: DayCell): 'success' | 'warning' | 'danger' | 'info' | 'neutral' => {
  if (s.status === 'FULL' || s.status === 'WORKING') return 'success'
  if (['ABSENT', 'MISSING_OUT'].includes(s.status)) return 'danger'
  if (['LATE', 'EARLY', 'LATE_EARLY', 'SHORT', 'HALF'].includes(s.status) || s.can_giai_trinh) return 'warning'
  if (['LEAVE', 'HALF_LEAVE', 'HOLIDAY', 'BUSINESS_TRIP'].includes(s.status)) return 'info'
  return 'neutral'
}

async function load(): Promise<void> {
  if (!isPeriod(period.value)) return
  loading.value = true
  error.value = null
  try {
    sheet.value = await fetchMyMonth(period.value)
  } catch (e) {
    sheet.value = null
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được bảng công của bạn.')
  } finally {
    loading.value = false
  }
}
function move(delta: number): void {
  const next = shiftPeriod(period.value, delta)
  if (next === null) return
  period.value = next
  void load()
}
async function open(d: DayCell): Promise<void> {
  if (sheet.value === null) return
  picked.value = d
  punches.value = null
  punchError.value = null
  try {
    punches.value = await fetchDayPunches(sheet.value.employee, d.day)
  } catch (e) {
    punchError.value = describeError(e, 'Không tải được các lần chấm của ngày này.')
  }
}
onMounted(load)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="my-timesheet">
    <BasePageHeader eyebrow="Nhân sự" title="Chấm công của tôi" :subtitle="sheet ? `${sheet.employee_name} · tháng ${period.slice(5)}/${period.slice(0, 4)}` : ''">
      <template #actions>
        <div class="mt-nav" role="group" aria-label="Chọn tháng">
          <button type="button" class="bbtn" aria-label="Tháng trước" data-testid="mt-prev" @click="move(-1)"><BaseIcon name="back" :size="16" /></button>
          <input v-model="period" class="mt-period" name="period" autocomplete="off" inputmode="numeric" spellcheck="false" placeholder="2025-03…" aria-label="Kỳ (YYYY-MM)" data-testid="mt-period" @change="load" />
          <button type="button" class="bbtn" aria-label="Tháng sau" data-testid="mt-next" @click="move(1)"><BaseIcon name="chevron" :size="16" /></button>
        </div>
      </template>
    </BasePageHeader>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading && !sheet" aria-busy="true"><span class="bskel" style="height: 90px" /></div>
    <template v-else-if="sheet">
      <p v-if="sheet.state !== 'OPEN'" class="bnote" role="note" data-testid="mt-frozen">Kỳ công này đã {{ sheet.state === 'LOCKED' ? 'khoá' : 'chốt' }}; số liệu là bản chụp lúc chốt.</p>
      <dl class="bstats" data-testid="mt-summary">
        <div class="bstat"><dt>Công làm</dt><dd data-testid="mt-cong-lam">{{ sheet.summary.cong_lam }}</dd></div>
        <div class="bstat"><dt>Công tác</dt><dd>{{ sheet.summary.cong_tac }}</dd></div>
        <div class="bstat"><dt>Công lễ</dt><dd>{{ sheet.summary.cong_le }}</dd></div>
        <div class="bstat"><dt>Công phép</dt><dd>{{ sheet.summary.cong_phep }}</dd></div>
        <div class="bstat"><dt>Tổng công / chuẩn</dt><dd data-testid="mt-total">{{ sheet.summary.tong_cong }} / {{ sheet.summary.standard }}</dd></div>
        <div class="bstat"><dt>Đi muộn</dt><dd data-testid="mt-late">{{ sheet.summary.lan_muon }} lần ({{ sheet.summary.phut_muon }} phút)</dd></div>
        <div class="bstat"><dt>Về sớm</dt><dd>{{ sheet.summary.lan_som }} lần ({{ sheet.summary.phut_som }} phút)</dd></div>
        <div class="bstat"><dt>Vắng</dt><dd>{{ sheet.summary.vang }}</dd></div>
        <div class="bstat"><dt>Thiếu chấm</dt><dd>{{ sheet.summary.thieu_cham }}</dd></div>
        <div class="bstat"><dt>Cần giải trình</dt><dd>{{ sheet.summary.can_giai_trinh }}</dd></div>
        <div class="bstat"><dt>Giờ làm</dt><dd>{{ sheet.summary.gio_lam }}</dd></div>
      </dl>

      <section v-for="(week, wi) in groupByWeek(sheet.summary.days ?? [])" :key="wi" class="mt-week" :aria-label="`Tuần ${wi + 1}`">
        <h3 class="blabel">Tuần {{ wi + 1 }}</h3>
        <ul class="mt-days">
          <li v-for="d in week" :key="d.day">
            <button type="button" class="mt-day" :class="{ 'is-off': d.status === 'WEEKEND' || d.status === 'NOT_YET' }" :data-day="d.day" :data-status="d.status" @click="open(d)">
              <span class="mt-date"><b>{{ dayNo(d.day) }}</b><small>{{ dow(d.day) }}</small></span>
              <BaseStatusPill :label="label(d.status)" :tone="tone(d)" />
              <span class="mt-meta">{{ d.counted }} công · {{ d.gio_lam }} giờ<template v-if="d.phut_muon > 0"> · muộn {{ d.phut_muon }}′</template><template v-if="d.phut_som > 0"> · sớm {{ d.phut_som }}′</template></span>
            </button>
          </li>
        </ul>
      </section>
    </template>

    <BaseSlideOverDrawer :open="picked !== null" :title="picked ? `Các lần chấm ngày ${picked.day.split('-').reverse().join('/')}` : ''" @close="picked = null">
      <div data-testid="mt-drawer">
        <p v-if="picked" class="hint">{{ label(picked.status) }} · {{ picked.counted }} công · {{ picked.gio_lam }} giờ</p>
        <p v-if="punchError" class="bnote error" role="alert">{{ punchError }}</p>
        <p v-else-if="punches === null" class="hint" role="status">Đang tải…</p>
        <p v-else-if="punches.punches.length === 0" class="hint" data-testid="mt-no-punch">Không có lần chấm nào trong ngày này.</p>
        <ol v-else class="mt-punches" data-testid="mt-punches">
          <li v-for="(p, i) in punches.punches" :key="i"><b>{{ p.time }}</b><BaseStatusPill v-if="p.outside" label="Ngoài văn phòng" tone="warning" /></li>
        </ol>
      </div>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.mt-nav { display: flex; align-items: center; gap: var(--space-8); }
.mt-period { width: 96px; height: 36px; text-align: center; border: 1px solid var(--color-border-strong); border-radius: var(--radius-search); background: var(--v-bg-page); font: inherit; font-size: var(--font-size-14); }
.mt-week { margin-top: var(--space-16); }
.mt-days { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: var(--space-8); }
.mt-day { width: 100%; display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-6); padding: var(--space-10) var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--v-bg-page); font: inherit; text-align: left; cursor: pointer; transition: border-color var(--duration-fast) ease, box-shadow var(--duration-fast) ease; }
.mt-day:hover { border-color: var(--color-brand-primary); box-shadow: var(--shadow-level1-card); }
.mt-day:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 2px; }
.mt-day.is-off { background: var(--color-surface-muted); }
.mt-date { display: flex; align-items: baseline; gap: var(--space-6); color: var(--color-text-strong); }
.mt-date b { font-size: var(--font-size-16); font-weight: var(--font-weight-medium); }
.mt-date small { color: var(--color-text-muted); font-size: var(--font-size-12); }
.mt-meta { color: var(--color-text-muted); font-size: var(--font-size-13); }
.mt-punches { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.mt-punches li { display: flex; align-items: center; gap: var(--space-8); font-size: var(--font-size-16); }
@media (max-width: 480px) { .mt-days { grid-template-columns: 1fr; } }
</style>
