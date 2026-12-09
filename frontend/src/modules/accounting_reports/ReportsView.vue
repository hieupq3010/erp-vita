<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import { runReport } from './api'
import { REPORT_LABEL, REPORT_NAMES, toCsv, validateRange } from './logic'
import type { ReportName, ReportResult } from './types'

const uid = useId()
const name = ref<ReportName>('cash_book')
const company = ref('')
const start = ref('')
const end = ref('')
const report = ref<ReportResult | null>(null)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)

const canExport = computed(() => session.data !== null && can(session.data, 'mod_accounting_reports', 'export'))

async function run(): Promise<void> {
  const problem = validateRange(start.value, end.value)
  if (problem !== null) {
    error.value = problem
    return
  }
  busy.value = true
  error.value = null
  try {
    report.value = await runReport(name.value, company.value.trim(), start.value, end.value)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không chạy được báo cáo.')
  } finally {
    busy.value = false
  }
}

function download(): void {
  if (report.value === null) return
  const blob = new Blob([toCsv(report.value)], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${name.value}.csv`
  a.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <section v-else aria-labelledby="rep-title" data-testid="reports">
    <div class="page-head"><h1 id="rep-title">Báo cáo kế toán</h1></div>
    <form class="panel" novalidate @submit.prevent="run">
      <div class="form-grid">
        <div class="field">
          <label :for="`${uid}-n`">Báo cáo</label>
          <select :id="`${uid}-n`" v-model="name" name="report">
            <option v-for="n in REPORT_NAMES" :key="n" :value="n">{{ REPORT_LABEL[n] }}</option>
          </select>
        </div>
        <div class="field">
          <label :for="`${uid}-c`">Công ty</label>
          <input :id="`${uid}-c`" v-model="company" name="company" autocomplete="organization" />
        </div>
        <div class="field">
          <label :for="`${uid}-s`">Từ ngày</label>
          <input :id="`${uid}-s`" v-model="start" name="start" type="date" />
        </div>
        <div class="field">
          <label :for="`${uid}-e`">Đến ngày</label>
          <input :id="`${uid}-e`" v-model="end" name="end" type="date" />
        </div>
      </div>
      <div class="form-actions">
        <button type="submit" class="btn primary" :disabled="busy || company.trim() === ''">Xem báo cáo</button>
        <button v-if="canExport && report" type="button" class="btn" data-testid="report-export" @click="download">Xuất CSV</button>
      </div>
    </form>
    <p v-if="error" class="state error" role="alert" data-testid="report-error">{{ error }}</p>
    <section v-if="report" class="panel" aria-labelledby="rep-result" data-testid="report-result">
      <h2 id="rep-result">{{ report.title }}</h2>
      <table class="stack-table">
        <caption class="visually-hidden">{{ report.title }}</caption>
        <thead>
          <tr><th v-for="c in report.columns" :key="c" scope="col">{{ c }}</th></tr>
        </thead>
        <tbody>
          <tr v-if="report.totals.length > 0" data-testid="report-totals">
            <th v-for="(t, i) in report.totals" :key="i" scope="row">{{ t }}</th>
          </tr>
          <tr v-for="(row, ri) in report.rows" :key="ri">
            <td v-for="(cell, ci) in row" :key="ci" :data-label="report.columns[ci]">{{ cell }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </section>
</template>
