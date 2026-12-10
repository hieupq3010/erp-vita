<script setup lang="ts">
import { computed, onMounted, ref, useId } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError } from '../../design-system/toast'
import { saveBase64 } from '../einvoice/download'
import { exportReport, runReport } from './api'
import { filterRows, formatCell, GROUP_LABEL, GROUPS, isNumericCell, REPORT_LABEL, REPORT_NAMES, validateRange } from './logic'
import type { ReportName, ReportResult, SummaryGroup } from './types'

const COMPANY_KEY = 'vita.reports.company'
const uid = useId()
const name = ref<ReportName>('cash_book')
const group = ref<SummaryGroup>('item')
const company = ref('')
const start = ref('')
const end = ref('')
const query = ref('')
const report = ref<ReportResult | null>(null)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const canExport = computed(() => session.data !== null && can(session.data, 'mod_accounting_reports', 'export'))
const numericCols = computed(() => new Set((report.value?.totals ?? []).flatMap((t, i) => (isNumericCell(t) ? [i] : []))))
const shownRows = computed(() => (report.value === null ? [] : filterRows(report.value.rows, query.value)))

function iso(d: Date): string {
  const p = (n: number): string => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}
onMounted(() => {
  const now = new Date()
  start.value = iso(new Date(now.getFullYear(), now.getMonth(), 1))
  end.value = iso(now)
  company.value = localStorage.getItem(COMPANY_KEY) ?? ''
})

async function run(): Promise<void> {
  const problem = validateRange(start.value, end.value)
  if (problem !== null) {
    error.value = problem
    return
  }
  busy.value = true
  error.value = null
  localStorage.setItem(COMPANY_KEY, company.value.trim())
  try {
    report.value = await runReport(name.value, company.value.trim(), start.value, end.value, group.value)
    query.value = ''
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không chạy được báo cáo.')
  } finally {
    busy.value = false
  }
}

async function download(fmt: 'csv' | 'xlsx'): Promise<void> {
  if (report.value === null) return
  try {
    const f = await exportReport(name.value, company.value.trim(), start.value, end.value, fmt, group.value)
    const mime = fmt === 'csv' ? 'text/csv;charset=utf-8' : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    saveBase64(f.filename, mime, f.encoding === 'base64' ? f.content : btoa(String.fromCharCode(...new TextEncoder().encode(f.content))))
  } catch (e) {
    toastError(describeError(e, 'Không xuất được tệp.'))
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else class="bpage" aria-labelledby="rep-title" data-testid="reports">
    <BasePageHeader title="Báo cáo kế toán" subtitle="Chọn báo cáo, công ty và kỳ; lọc nhanh trên kết quả và xuất CSV/Excel." />
    <form class="bform rep-form" novalidate @submit.prevent="run">
      <div class="bfield">
        <label :for="`${uid}-n`">Báo cáo</label>
        <select :id="`${uid}-n`" v-model="name" name="report">
          <option v-for="n in REPORT_NAMES" :key="n" :value="n">{{ REPORT_LABEL[n] }}</option>
        </select>
      </div>
      <div class="bfield">
        <label :for="`${uid}-c`">Công ty</label>
        <input :id="`${uid}-c`" v-model="company" name="company" autocomplete="organization" />
      </div>
      <div class="bfield">
        <label :for="`${uid}-s`">Từ ngày</label>
        <input :id="`${uid}-s`" v-model="start" name="start" type="date" />
      </div>
      <div class="bfield">
        <label :for="`${uid}-e`">Đến ngày</label>
        <input :id="`${uid}-e`" v-model="end" name="end" type="date" />
      </div>
      <div v-if="name === 'sales_summary'" class="bfield">
        <label :for="`${uid}-g`">Gộp</label>
        <select :id="`${uid}-g`" v-model="group" name="group">
          <option v-for="g in GROUPS" :key="g" :value="g">{{ GROUP_LABEL[g] }}</option>
        </select>
      </div>
      <div class="bfield rep-actions">
        <button type="submit" class="bbtn primary" :disabled="busy || company.trim() === ''">Xem báo cáo</button>
      </div>
    </form>
    <p v-if="error" class="bnote error" role="alert" data-testid="report-error">{{ error }}</p>
    <section v-if="report" aria-labelledby="rep-result" data-testid="report-result">
      <BaseFilterBar v-model:search="query" placeholder="Lọc dòng trong báo cáo…">
        <h2 id="rep-result" class="rep-title">{{ report.title }}</h2>
        <template #end>
          <button v-if="canExport" type="button" class="bbtn" data-testid="report-export" @click="download('csv')">Xuất CSV</button>
          <button v-if="canExport" type="button" class="bbtn" data-testid="report-export-xlsx" @click="download('xlsx')">Xuất Excel</button>
        </template>
      </BaseFilterBar>
      <p v-if="report.note" class="hint" data-testid="report-note">{{ report.note }}</p>
      <div class="btable-wrap cardable">
        <table class="btable">
          <caption class="visually-hidden">{{ report.title }}</caption>
          <thead>
            <tr><th v-for="(c, i) in report.columns" :key="c" scope="col" :class="{ num: numericCols.has(i) }">{{ c }}</th></tr>
          </thead>
          <tbody>
            <tr v-if="report.totals.length > 0" class="rep-totals" data-testid="report-totals">
              <th v-for="(t, i) in report.totals" :key="i" scope="row" :class="{ num: numericCols.has(i) }">{{ formatCell(t) }}</th>
            </tr>
            <tr v-for="(row, ri) in shownRows" :key="ri">
              <td v-for="(cell, ci) in row" :key="ci" :class="{ num: numericCols.has(ci) }" :data-label="report.columns[ci]">{{ numericCols.has(ci) ? formatCell(cell) : cell }}</td>
            </tr>
            <tr v-if="shownRows.length === 0"><td :colspan="report.columns.length">Không có dòng nào khớp.</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </section>
</template>

<style scoped>
.rep-form { grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); margin-bottom: var(--space-16); }
.rep-actions { justify-content: flex-end; }
.rep-title { margin: 0; font-size: var(--font-size-16); font-weight: var(--font-weight-semibold); }
.rep-totals th { background: var(--color-surface-muted); font-weight: var(--font-weight-semibold); }
</style>
