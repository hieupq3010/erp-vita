<script setup lang="ts">
import { computed, onMounted, ref, useId } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { fetchBook, fetchBooks, fetchEntries, recordEntry } from './api'
import { balanceHolds, validateEntry } from './logic'
import type { BookRow, BookSummary, Direction, EntryRow } from './types'

const COLUMNS: TableColumn[] = [
  { key: 'posting_date', label: 'Ngày' },
  { key: 'direction', label: 'Loại' },
  { key: 'amount', label: 'Số tiền', align: 'right' },
  { key: 'description', label: 'Diễn giải' },
  { key: 'source', label: 'Nguồn' },
]

const uid = useId()
const route = useRoute()
const books = ref<BookRow[]>([])
const code = ref('')
const book = ref<BookSummary | null>(null)
const entries = ref<EntryRow[]>([])
const direction = ref<Direction>('IN')
const amount = ref('')
const note = ref('')
const formError = ref('')
const drawer = ref(false)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const loading = ref(true)

const canCreate = computed(() => session.data !== null && can(session.data, 'mod_treasury', 'create'))
const consistent = computed(() => book.value === null || balanceHolds(book.value.opening_balance, book.value.total_in, book.value.total_out, book.value.ending_balance))
const rows = computed(() =>
  entries.value.map((e) => ({
    ...e,
    posting_date: e.posting_date,
    amount: formatVnd(e.amount),
    description: e.description || e.ref,
    source: e.import_batch ? 'Nhập sao kê' : 'Lập phiếu',
  })),
)
const arr = <T,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : [])

async function guard(fn: () => Promise<void>, fallback: string): Promise<void> {
  busy.value = true
  try {
    await fn()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else toastError(describeError(e, fallback))
  } finally {
    busy.value = false
    loading.value = false
  }
}

async function loadBook(): Promise<void> {
  if (code.value === '') return
  await guard(async () => {
    const [b, e] = await Promise.all([fetchBook(code.value), fetchEntries(code.value, 100)])
    book.value = b
    entries.value = arr<EntryRow>(e)
  }, 'Không tải được sổ quỹ.')
}

if (canCreate.value) usePageAction({ label: 'Lập phiếu', run: () => (drawer.value = true) })

onMounted(async () => {
  await guard(async () => {
    books.value = arr<BookRow>(await fetchBooks())
    const wanted = typeof route.query['book'] === 'string' ? route.query['book'] : ''
    code.value = books.value.find((b) => b.code === wanted)?.code ?? books.value[0]?.code ?? ''
  }, 'Không tải được danh sách sổ quỹ.')
  await loadBook()
})

async function submit(): Promise<void> {
  const problem = validateEntry(direction.value, amount.value, book.value?.ending_balance ?? null)
  if (problem !== null) return void (formError.value = problem)
  formError.value = ''
  await guard(async () => {
    // khóa idempotency: gửi lại cùng một lần bấm không ghi trùng
    await recordEntry({ book: code.value, direction: direction.value, amount: amount.value, kind: direction.value === 'IN' ? 'CASH_RECEIPT' : 'PAYMENT', ref: note.value, idempotency_key: `${uid}-${Date.now()}` })
    toastOk(direction.value === 'IN' ? 'Đã ghi phiếu thu.' : 'Đã ghi phiếu chi.')
    amount.value = ''
    note.value = ''
    drawer.value = false
    books.value = arr<BookRow>(await fetchBooks())
    await loadBook()
  }, 'Không ghi được phiếu.')
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="cashbook">
    <BasePageHeader eyebrow="Quỹ" title="Sổ quỹ" subtitle="Số dư và các dòng thu chi theo từng sổ. Chi không được vượt số dư.">
      <template #actions>
        <RouterLink v-if="canCreate" class="bbtn" to="/vita/treasury/import" data-testid="to-import"><BaseIcon name="fileUp" :size="16" />Nhập sao kê</RouterLink>
      </template>
    </BasePageHeader>

    <div v-if="books.length > 0" class="bfilter">
      <label class="visually-hidden" :for="`${uid}-book`">Sổ quỹ</label>
      <select :id="`${uid}-book`" v-model="code" data-testid="cashbook-select" @change="loadBook">
        <option v-for="b in books" :key="b.code" :value="b.code">{{ b.code }} · {{ b.kind === 'BANK' ? 'ngân hàng' : 'tiền mặt' }}{{ b.branch ? ` · ${b.branch}` : '' }}</option>
      </select>
    </div>

    <template v-if="book">
      <dl class="bstats" data-testid="cashbook-summary">
        <div class="bstat"><dt>Tồn đầu</dt><dd>{{ formatVnd(book.opening_balance) }}</dd></div>
        <div class="bstat"><dt>Tổng thu</dt><dd>{{ formatVnd(book.total_in) }}</dd></div>
        <div class="bstat"><dt>Tổng chi</dt><dd>{{ formatVnd(book.total_out) }}</dd></div>
        <div class="bstat"><dt>Tồn cuối</dt><dd data-testid="cashbook-ending">{{ formatVnd(book.ending_balance) }}</dd></div>
      </dl>
      <p v-if="!consistent" class="bnote error" role="alert">Số dư không khớp công thức tồn đầu + thu - chi: báo kế toán trưởng.</p>
      <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r) => r.id" :loading="loading" empty-title="Sổ chưa có dòng nào" empty-text="Lập phiếu hoặc nhập sao kê để bắt đầu ghi sổ.">
        <template #cell-direction="{ row }"><BaseStatusPill :label="row.direction === 'IN' ? 'Thu' : 'Chi'" :tone="row.direction === 'IN' ? 'success' : 'warning'" /></template>
      </BaseDataTable>
    </template>
    <div v-else-if="!loading" class="bempty"><strong>Chưa có sổ quỹ</strong><span>Quản trị tạo sổ quỹ trước khi ghi thu chi.</span></div>

    <BaseSlideOverDrawer :open="drawer" title="Lập phiếu thu chi" @close="drawer = false">
      <form id="entry-form" class="bform" novalidate @submit.prevent="submit">
        <div class="bfield">
          <label :for="`${uid}-dir`">Loại</label>
          <select :id="`${uid}-dir`" v-model="direction" name="direction"><option value="IN">Phiếu thu</option><option value="OUT">Phiếu chi</option></select>
        </div>
        <div class="bfield">
          <label :for="`${uid}-amt`">Số tiền (VND)</label>
          <input :id="`${uid}-amt`" v-model="amount" name="amount" inputmode="decimal" autocomplete="off" />
        </div>
        <div class="bfield full">
          <label :for="`${uid}-ref`">Diễn giải</label>
          <input :id="`${uid}-ref`" v-model="note" name="note" autocomplete="off" />
          <span v-if="formError" class="err" role="alert" data-testid="cashbook-error">{{ formError }}</span>
        </div>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="drawer = false">Hủy</button>
        <button type="submit" form="entry-form" class="bbtn primary" :disabled="busy"><BaseIcon name="save" :size="16" />Ghi sổ</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>
