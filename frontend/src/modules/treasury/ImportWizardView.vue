<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatVnd } from '../../core/money'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { commitStatement, fetchBooks, fetchStatementBatches, parseStatement, previewStatement } from './api'
import { canCommit, checkFile, fieldsFor, FIELD_LABEL, filterLines, lineProblem, STATUS_LABEL, STATUS_TONE, toBase64, validateMapping } from './statementLogic'
import type { BookRow, LineStatus, StatementBatch, StatementCommitResult, StatementMapping, StatementMode, StatementPreview, StatementTable } from './types'

type Step = 'file' | 'map' | 'preview' | 'done'
const STEPS: readonly { id: Step; label: string }[] = [
  { id: 'file', label: '1. Chọn tệp' },
  { id: 'map', label: '2. Ghép cột' },
  { id: 'preview', label: '3. Kiểm tra và nhập' },
]
const LINE_COLUMNS: TableColumn[] = [
  { key: 'line', label: 'Dòng' },
  { key: 'status', label: 'Kết quả' },
  { key: 'date', label: 'Ngày' },
  { key: 'dirLabel', label: 'Loại' },
  { key: 'amount', label: 'Số tiền', align: 'right' },
  { key: 'description', label: 'Nội dung' },
  { key: 'problem', label: 'Ghi chú' },
]
const BATCH_COLUMNS: TableColumn[] = [
  { key: 'imported_at', label: 'Thời điểm' },
  { key: 'book', label: 'Sổ quỹ' },
  { key: 'file_name', label: 'Tệp' },
  { key: 'rows_written', label: 'Đã ghi', align: 'right' },
  { key: 'rows_duplicate', label: 'Trùng', align: 'right' },
  { key: 'rows_error', label: 'Lỗi', align: 'right' },
  { key: 'closing_balance', label: 'Tồn cuối', align: 'right' },
]

const step = ref<Step>('file')
const books = ref<BookRow[]>([])
const book = ref('')
const fileName = ref('')
const table = ref<StatementTable | null>(null)
const mode = ref<StatementMode>('SPLIT')
const positiveIs = ref<'IN' | 'OUT'>('IN')
const mapping = ref<StatementMapping>({ date: null, description: null, reference: null, debit: null, credit: null, amount: null, balance: null })
const preview = ref<StatementPreview | null>(null)
const result = ref<StatementCommitResult | null>(null)
const batches = ref<StatementBatch[]>([])
const lineFilter = ref<LineStatus | 'ALL'>('ALL')
const forbidden = ref<string | null>(null)
const error = ref('')
const busy = ref(false)
const confirm = ref(false)
const dragging = ref(false)

const fields = computed(() => fieldsFor(mode.value))
const sample = computed(() => table.value?.rows.slice(0, 4) ?? [])
const lineRows = computed(() => filterLines(preview.value?.lines ?? [], lineFilter.value).map((l) => ({ ...l, dirLabel: l.direction === 'IN' ? 'Thu' : l.direction === 'OUT' ? 'Chi' : '', amount: l.amount === '' ? '' : formatVnd(l.amount), problem: lineProblem(l) })))
const batchRows = computed(() => batches.value.map((b) => ({ ...b, imported_at: b.imported_at.slice(0, 16).replace('T', ' '), closing_balance: formatVnd(b.closing_balance) })))
const counts = computed(() => ({ ALL: preview.value?.lines.length ?? 0, OK: preview.value?.ok ?? 0, ERROR: preview.value?.errors ?? 0, DUPLICATE: preview.value?.duplicates ?? 0 }))
const money = (v: string): string => formatVnd(v)

async function guard<T>(fn: () => Promise<T>, fallback: string): Promise<T | null> {
  busy.value = true
  error.value = ''
  try {
    return await fn()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else {
      error.value = describeError(e, fallback)
      toastError(error.value)
    }
    return null
  } finally {
    busy.value = false
  }
}

async function loadBatches(): Promise<void> {
  batches.value = await fetchStatementBatches().catch(() => [])
}

onMounted(async () => {
  const list = await guard(fetchBooks, 'Không tải được danh sách sổ quỹ.')
  if (list !== null) {
    books.value = list
    book.value = list[0]?.code ?? ''
  }
  await loadBatches()
})

async function readFile(file: File): Promise<void> {
  const problem = checkFile(file.name, file.size)
  if (problem !== null) return void (error.value = problem)
  if (book.value === '') return void (error.value = 'Chọn sổ quỹ trước khi đọc tệp.')
  const bytes = new Uint8Array(await file.arrayBuffer())
  const t = await guard(() => parseStatement(file.name, toBase64(bytes)), 'Không đọc được tệp.')
  if (t === null) return
  fileName.value = file.name
  table.value = t
  mode.value = t.suggested_mode
  mapping.value = { ...t.suggested_mapping }
  preview.value = null
  result.value = null
  step.value = 'map'
}

const onPick = (e: Event): void => {
  const f = (e.target as HTMLInputElement).files?.[0]
  if (f) void readFile(f)
}
const onDrop = (e: DragEvent): void => {
  dragging.value = false
  const f = e.dataTransfer?.files[0]
  if (f) void readFile(f)
}

const args = (): { book: string; rows: readonly (readonly string[])[]; mapping: StatementMapping; mode: StatementMode; positiveIs: 'IN' | 'OUT' } => ({
  book: book.value,
  rows: table.value?.rows ?? [],
  mapping: mapping.value,
  mode: mode.value,
  positiveIs: positiveIs.value,
})

async function runPreview(): Promise<void> {
  const problem = validateMapping(mapping.value, mode.value)
  if (problem !== null) return void (error.value = problem)
  const p = await guard(() => previewStatement(args()), 'Không kiểm tra được dữ liệu.')
  if (p === null) return
  preview.value = p
  lineFilter.value = p.errors > 0 ? 'ERROR' : 'ALL'
  step.value = 'preview'
}

async function runCommit(): Promise<void> {
  confirm.value = false
  const t = table.value
  if (t === null) return
  const r = await guard(() => commitStatement({ ...args(), fileName: fileName.value, fileHash: t.file_hash }), 'Không nhập được sao kê.')
  if (r === null) return
  result.value = r
  step.value = 'done'
  toastOk(`Đã ghi ${r.written} dòng vào sổ ${book.value}.`)
  books.value = await fetchBooks().catch(() => books.value)
  await loadBatches()
}

function restart(): void {
  table.value = null
  preview.value = null
  result.value = null
  fileName.value = ''
  error.value = ''
  step.value = 'file'
}
const stepIndex = computed(() => (step.value === 'done' ? 3 : STEPS.findIndex((s) => s.id === step.value)))
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="statement-import">
    <BasePageHeader eyebrow="Quỹ" title="Nhập sao kê vào sổ quỹ" subtitle="Tải sao kê ngân hàng (CSV hoặc Excel), ghép cột, kiểm tra trước rồi mới ghi sổ. Nhập lại cùng tệp không ghi trùng." />

    <ol class="steps" aria-label="Các bước nhập sao kê">
      <li v-for="(s, i) in STEPS" :key="s.id" :aria-current="step === s.id ? 'step' : 'false'" :class="{ done: i < stepIndex }">
        <BaseIcon v-if="i < stepIndex" name="check" :size="16" />{{ s.label }}
      </li>
    </ol>
    <p v-if="error" class="bnote error" role="alert" data-testid="import-error">{{ error }}</p>

    <section v-if="step === 'file'" aria-labelledby="imp-file">
      <h2 id="imp-file" class="blabel">Chọn sổ quỹ và tệp sao kê</h2>
      <div class="bform">
        <div class="bfield">
          <label for="imp-book">Sổ quỹ</label>
          <select id="imp-book" v-model="book" data-testid="import-book">
            <option v-for="b in books" :key="b.code" :value="b.code">{{ b.code }} ({{ b.kind === 'BANK' ? 'ngân hàng' : 'tiền mặt' }}) · tồn {{ money(b.ending_balance) }}</option>
          </select>
        </div>
      </div>
      <label class="drop" :class="{ on: dragging }" @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="onDrop">
        <BaseIcon name="fileUp" :size="20" />
        <strong>Kéo thả tệp vào đây hoặc bấm để chọn</strong>
        <span>.csv hoặc .xlsx, tối đa 2 MB, không quá 1000 dòng giao dịch</span>
        <input type="file" accept=".csv,.xlsx" data-testid="import-file" @change="onPick" />
      </label>
    </section>

    <section v-else-if="step === 'map' && table" aria-labelledby="imp-map">
      <h2 id="imp-map" class="blabel">Ghép cột của tệp {{ fileName }} ({{ table.row_count }} dòng)</h2>
      <div class="bform">
        <div class="bfield">
          <label for="imp-mode">Cách thể hiện tiền</label>
          <select id="imp-mode" v-model="mode" data-testid="import-mode">
            <option value="SPLIT">Hai cột riêng: Ghi nợ và Ghi có</option>
            <option value="SIGNED">Một cột số tiền, âm là tiền ra</option>
          </select>
        </div>
        <div v-if="mode === 'SIGNED'" class="bfield">
          <label for="imp-pos">Số dương nghĩa là</label>
          <select id="imp-pos" v-model="positiveIs"><option value="IN">Tiền vào quỹ</option><option value="OUT">Tiền ra khỏi quỹ</option></select>
        </div>
        <div v-for="f in fields" :key="f" class="bfield">
          <label :for="`imp-f-${f}`">{{ FIELD_LABEL[f] }}</label>
          <select :id="`imp-f-${f}`" v-model="mapping[f]" :data-testid="`import-map-${f}`">
            <option :value="null">(Không dùng)</option>
            <option v-for="(h, i) in table.headers" :key="i" :value="i">{{ h || `Cột ${i + 1}` }}</option>
          </select>
        </div>
      </div>
      <h3 class="blabel">Xem nhanh {{ sample.length }} dòng đầu</h3>
      <div class="btable-wrap">
        <table class="btable">
          <thead><tr><th v-for="(h, i) in table.headers" :key="i" scope="col">{{ h || `Cột ${i + 1}` }}</th></tr></thead>
          <tbody><tr v-for="(r, i) in sample" :key="i"><td v-for="(c, j) in r" :key="j">{{ c }}</td></tr></tbody>
        </table>
      </div>
      <div class="actions">
        <button type="button" class="bbtn" @click="restart"><BaseIcon name="back" :size="16" />Chọn tệp khác</button>
        <button type="button" class="bbtn primary" :disabled="busy" data-testid="import-preview" @click="runPreview"><BaseIcon name="view" :size="16" />Kiểm tra (chưa ghi sổ)</button>
      </div>
    </section>

    <section v-else-if="step === 'preview' && preview" aria-labelledby="imp-prev">
      <h2 id="imp-prev" class="blabel">Kết quả kiểm tra, chưa ghi vào sổ</h2>
      <dl class="bstats" data-testid="import-stats">
        <div class="bstat"><dt>Hợp lệ</dt><dd data-testid="import-ok">{{ preview.ok }}</dd></div>
        <div class="bstat"><dt>Trùng</dt><dd data-testid="import-dup">{{ preview.duplicates }}</dd></div>
        <div class="bstat"><dt>Lỗi</dt><dd data-testid="import-err">{{ preview.errors }}</dd></div>
        <div class="bstat"><dt>Tổng thu</dt><dd>{{ money(preview.total_in) }}</dd></div>
        <div class="bstat"><dt>Tổng chi</dt><dd>{{ money(preview.total_out) }}</dd></div>
        <div class="bstat"><dt>Tồn đầu</dt><dd>{{ money(preview.opening_balance) }}</dd></div>
        <div class="bstat"><dt>Tồn cuối dự kiến</dt><dd data-testid="import-closing">{{ money(preview.closing_balance) }}</dd></div>
      </dl>
      <p v-if="preview.insufficient_funds" class="bnote error" role="alert">Quỹ không đủ để ghi các khoản chi này: số dư sẽ âm. Chỉnh sao kê hoặc bổ sung quỹ trước khi nhập.</p>
      <p v-else-if="preview.ok === 0" class="bnote warn">Không có dòng hợp lệ mới để ghi. Dòng trùng được bỏ qua tự động.</p>
      <div class="bchips" role="group" aria-label="Lọc dòng">
        <button v-for="f in (['ALL', 'OK', 'DUPLICATE', 'ERROR'] as const)" :key="f" type="button" class="bchip" :aria-pressed="lineFilter === f" @click="lineFilter = f">{{ f === 'ALL' ? 'Tất cả' : STATUS_LABEL[f] }} ({{ counts[f] }})</button>
      </div>
      <BaseDataTable :columns="LINE_COLUMNS" :rows="lineRows" :row-key="(r) => String(r.line)" empty-title="Không có dòng nào trong bộ lọc này">
        <template #cell-status="{ row }"><BaseStatusPill :label="STATUS_LABEL[row.status as LineStatus]" :tone="STATUS_TONE[row.status as LineStatus]" /></template>
      </BaseDataTable>
      <div class="actions">
        <button type="button" class="bbtn" @click="step = 'map'"><BaseIcon name="back" :size="16" />Ghép lại cột</button>
        <button type="button" class="bbtn primary" :disabled="busy || !canCommit(preview)" data-testid="import-commit" @click="confirm = true"><BaseIcon name="save" :size="16" />Nhập {{ preview.ok }} dòng vào sổ</button>
      </div>
    </section>

    <section v-else-if="step === 'done' && result" aria-labelledby="imp-done" data-testid="import-done">
      <h2 id="imp-done" class="blabel">Đã nhập xong</h2>
      <dl class="bstats">
        <div class="bstat"><dt>Đã ghi</dt><dd data-testid="import-written">{{ result.written }}</dd></div>
        <div class="bstat"><dt>Bỏ qua (trùng)</dt><dd>{{ result.skipped_duplicates }}</dd></div>
        <div class="bstat"><dt>Dòng lỗi</dt><dd>{{ result.errors }}</dd></div>
        <div class="bstat"><dt>Tồn đầu</dt><dd>{{ money(result.opening_balance) }}</dd></div>
        <div class="bstat"><dt>Tồn cuối</dt><dd data-testid="import-ending">{{ money(result.ending_balance) }}</dd></div>
      </dl>
      <p class="bnote">Số dư sổ {{ book }} khớp: tồn đầu + thu - chi = tồn cuối. Nhập lại cùng tệp sẽ không ghi thêm dòng nào.</p>
      <div class="actions">
        <RouterLink class="bbtn" :to="{ path: '/vita/treasury', query: { book } }"><BaseIcon name="landmark" :size="16" />Xem sổ quỹ</RouterLink>
        <button type="button" class="bbtn primary" @click="restart"><BaseIcon name="fileUp" :size="16" />Nhập tệp khác</button>
      </div>
    </section>

    <h2 class="blabel">Các lần nhập gần đây</h2>
    <BaseDataTable :columns="BATCH_COLUMNS" :rows="batchRows" :row-key="(r) => r.name" empty-title="Chưa có lần nhập nào" empty-text="Các lần nhập sao kê sẽ được liệt kê ở đây." />

    <BaseConfirmModal :open="confirm" title="Ghi các dòng này vào sổ quỹ?" :message="`Sẽ ghi ${preview?.ok ?? 0} dòng vào sổ ${book}; tồn cuối dự kiến ${money(preview?.closing_balance ?? '0')}. Thao tác không tự hoàn tác, nhưng nhập lại cùng tệp không tạo dòng trùng.`" confirm-label="Ghi sổ" :busy="busy" @confirm="runCommit" @cancel="confirm = false" />
  </div>
</template>

<style scoped>
.steps { display: flex; flex-wrap: wrap; gap: var(--space-8); list-style: none; margin: 0 0 var(--space-16); padding: 0; }
.steps li { display: inline-flex; align-items: center; gap: var(--space-4); height: 28px; padding: 0 var(--space-12); border-radius: var(--radius-tag); background: var(--color-surface-chip); color: var(--color-text-tertiary); font-size: var(--font-size-13); }
.steps li[aria-current='step'] { background: var(--color-brand-primary); color: var(--color-text-inverse); }
.steps li.done { background: var(--color-semantic-success-bg); color: var(--color-semantic-success-heading); }
.drop { position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-4); margin-top: var(--space-16); padding: var(--space-32) var(--space-16); border: 1px dashed var(--color-border-medium); border-radius: var(--radius-card); background: var(--color-surface-muted); color: var(--color-text-muted); text-align: center; cursor: pointer; font-size: var(--font-size-13); }
.drop strong { color: var(--color-text-secondary); font-weight: var(--font-weight-medium); font-size: var(--font-size-14); }
.drop:hover, .drop.on, .drop:focus-within { border-color: var(--color-brand-primary); background: var(--color-brand-primary-tint10); }
.drop input { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; height: 100%; }
.actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: var(--space-8); margin: var(--space-16) 0; }
.bchips { margin: var(--space-8) 0; }
.bstats dd { font-size: var(--font-size-18); }
</style>
