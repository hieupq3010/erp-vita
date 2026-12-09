<script setup lang="ts">
import { computed, ref } from 'vue'
import { describeError } from '../../core/apiError'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { IMPORT_STATUS_LABEL, parseCsv } from './importLogic'
import { importLeads } from './wapi'
import type { ImportResult } from './wtypes'

const text = ref('')
const result = ref<ImportResult | null>(null)
const busy = ref(false)
const committing = ref(false)

const rows = computed(() => parseCsv(text.value))
const fileInput = ref<HTMLInputElement | null>(null)

async function onFile(e: Event): Promise<void> {
  const f = (e.target as HTMLInputElement).files?.[0]
  if (f === undefined) return
  if (f.size > 2_000_000) {
    toastError('Tệp quá lớn (tối đa 2 MB).')
    return
  }
  text.value = await f.text()
  result.value = null
}

async function preview(): Promise<void> {
  busy.value = true
  try {
    result.value = await importLeads(rows.value, true)
  } catch (e) {
    result.value = null
    toastError(describeError(e, 'Không kiểm tra được dữ liệu.'))
  } finally {
    busy.value = false
  }
}
async function commit(): Promise<void> {
  committing.value = false
  busy.value = true
  try {
    const r = await importLeads(rows.value, false)
    toastOk(`Đã tạo ${r.created} lead`)
    result.value = r
  } catch (e) {
    toastError(describeError(e, 'Không nhập được dữ liệu.'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="bpage">
    <BasePageHeader title="Nhập lead" subtitle="Dán hoặc chọn tệp CSV xuất từ Bitrix24, Odoo hoặc bảng tính. Luôn kiểm tra trước (không ghi gì), rồi mới nhập." />
    <div class="bform">
      <div class="bfield full">
        <label for="imp-text">Dữ liệu CSV (dòng đầu là tiêu đề cột: NAME, COMPANY_TITLE, PHONE, EMAIL, ...)</label>
        <textarea id="imp-text" v-model="text" rows="8" spellcheck="false" @input="result = null" />
      </div>
      <div class="bfield full">
        <div>
          <input ref="fileInput" type="file" accept=".csv,text/csv" class="visually-hidden" aria-label="Chọn tệp CSV" @change="onFile" />
          <button type="button" class="bbtn" @click="fileInput?.click()">Chọn tệp CSV</button>
          <button type="button" class="bbtn primary" :disabled="busy || rows.length === 0" @click="preview">Kiểm tra {{ rows.length }} dòng</button>
        </div>
      </div>
    </div>

    <template v-if="result">
      <div class="bstats" aria-label="Kết quả kiểm tra">
        <div class="bstat"><span class="blabel">Hợp lệ</span><strong>{{ result.ok }}</strong></div>
        <div class="bstat"><span class="blabel">Trùng SĐT</span><strong>{{ result.duplicate }}</strong></div>
        <div class="bstat"><span class="blabel">Lỗi</span><strong>{{ result.invalid }}</strong></div>
        <div v-if="!result.dry_run" class="bstat"><span class="blabel">Đã tạo</span><strong>{{ result.created }}</strong></div>
      </div>
      <div class="btable-wrap">
        <table class="btable">
          <thead><tr><th>Dòng</th><th>Tên</th><th>Kết quả</th><th>Lý do</th></tr></thead>
          <tbody>
            <tr v-for="r in result.rows" :key="r.line"><td>{{ r.line }}</td><td>{{ r.lead_name || '—' }}</td><td>{{ IMPORT_STATUS_LABEL[r.status] ?? r.status }}</td><td>{{ r.reason }}</td></tr>
          </tbody>
        </table>
      </div>
      <div v-if="result.dry_run && result.ok > 0"><button type="button" class="bbtn primary" :disabled="busy" @click="committing = true">Nhập {{ result.ok }} lead hợp lệ</button></div>
    </template>
    <BaseConfirmModal :open="committing" title="Nhập lead" :message="`Tạo ${result?.ok ?? 0} lead hợp lệ; dòng trùng và dòng lỗi bị bỏ qua.`" confirm-label="Nhập" @confirm="commit" @cancel="committing = false" />
  </div>
</template>
