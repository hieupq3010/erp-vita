<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { can } from '../../core/access'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { formatVnd } from '../../core/money'
import { session } from '../../core/session'
import { runAction, useAsync } from '../../core/useAsync'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseField from '../../design-system/BaseField.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { moveTender } from './api'
import { COLUMN_LABEL, COLUMN_ORDER, canDropOn, defaultStatus, deadlineTone, needsResult, statusChoices } from './logic'
import { createTasks, loadPackage, loadTemplates, setPeople } from './packageApi'
import { MAX_TASKS, MAX_WATCHERS, parseWatchers, validateTaskRows, validateWatchers } from './packageLogic'
import type { PackageTask, TaskRowIn } from './packageTypes'
import RelatedTenderPackages from './RelatedTenderPackages.vue'
import type { ColumnKey, KetQua } from './types'

const route = useRoute()
const name = computed(() => String(route.params['name'] ?? ''))
const load = useAsync(() => loadPackage(name.value), 'Không tải được hồ sơ gói thầu.')
const d = computed(() => load.data.value)
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_tender_kanban', 'write'))
const full = computed(() => d.value?.level === 'full')

const targets = computed<ColumnKey[]>(() => (d.value ? COLUMN_ORDER.filter((c) => canDropOn(d.value!, c, canWrite.value && d.value!.can_write) && c !== d.value!.column) : []))
const resultOpen = ref(false)
const ketQua = ref<KetQua>('thang')
const trangThai = ref('')
const choices = computed(() => statusChoices(ketQua.value))

const peopleOpen = ref(false)
const people = reactive({ phu_trach: '', handler: '', watchers: '' })
const peopleError = ref<string | null>(null)

const tasksOpen = ref(false)
const rows = ref<TaskRowIn[]>([])
const tasksError = ref<string | null>(null)
const busy = ref(false)

const COLS_T: TableColumn[] = [
  { key: 'title', label: 'Việc' },
  { key: 'assignee', label: 'Người làm' },
  { key: 'due_date', label: 'Hạn' },
  { key: 'work_item', label: 'Việc liên kết' },
]
const rowName = (r: PackageTask): string => r.name

async function doMove(column: ColumnKey, kq: KetQua | '', status: string): Promise<void> {
  busy.value = true
  const ok = await runAction(() => moveTender(name.value, column, kq, status), (m) => toastError(m), 'Không đổi được giai đoạn.')
  busy.value = false
  if (ok) {
    toastOk('Đã đổi giai đoạn')
    resultOpen.value = false
    await load.reload()
  }
}

function onStage(e: Event): void {
  const sel = e.target as HTMLSelectElement
  const col = sel.value as ColumnKey | ''
  sel.value = ''
  if (col === '') return
  if (needsResult(col)) {
    ketQua.value = 'thang'
    trangThai.value = defaultStatus('thang')
    resultOpen.value = true
  } else void doMove(col, '', '')
}

function openPeople(): void {
  if (!d.value) return
  Object.assign(people, { phu_trach: d.value.phu_trach, handler: d.value.handler, watchers: d.value.watchers.join('\n') })
  peopleError.value = null
  peopleOpen.value = true
}

const watcherList = computed(() => parseWatchers(people.watchers, [people.phu_trach.trim(), people.handler.trim()]))

async function savePeople(): Promise<void> {
  peopleError.value = validateWatchers(watcherList.value)
  if (peopleError.value !== null) return
  busy.value = true
  const ok = await runAction(() => setPeople(name.value, people.phu_trach.trim(), people.handler.trim(), watcherList.value), (m) => (peopleError.value = m), 'Không lưu được người phụ trách.')
  busy.value = false
  if (ok) {
    toastOk('Đã cập nhật người phụ trách và quan sát')
    peopleOpen.value = false
    await load.reload()
  }
}

async function openTasks(): Promise<void> {
  tasksError.value = null
  rows.value = []
  tasksOpen.value = true
  await runAction(async () => (rows.value = (await loadTemplates(name.value)).map((t) => ({ title: t.title, assignee: '', due_date: t.due_date }))), (m) => (tasksError.value = m), 'Không tải được việc mẫu.')
}

async function saveTasks(): Promise<void> {
  tasksError.value = validateTaskRows(rows.value)
  if (tasksError.value !== null) return
  busy.value = true
  const ok = await runAction(() => createTasks(name.value, rows.value), (m) => (tasksError.value = m), 'Không giao được việc.')
  busy.value = false
  if (ok) {
    toastOk(`Đã giao ${rows.value.length} việc`)
    tasksOpen.value = false
    await load.reload()
  }
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="tender-detail">
    <BasePageHeader eyebrow="Gói thầu" :title="d?.tender_name ?? 'Gói thầu'" :subtitle="d ? `${d.customer}${d.notice_no ? ' - ' + d.notice_no : ''}` : ''">
      <template #actions>
        <router-link class="bbtn" to="/vita/tender/kanban">Kanban</router-link>
        <label v-if="targets.length > 0" class="stage">
          <span class="visually-hidden">Đổi giai đoạn</span>
          <select aria-label="Đổi giai đoạn" :disabled="busy" @change="onStage"><option value="">Đổi giai đoạn…</option><option v-for="t in targets" :key="t" :value="t">{{ COLUMN_LABEL[t] }}</option></select>
        </label>
        <button v-if="canWrite && d?.can_write" type="button" class="bbtn" @click="openPeople">Người phụ trách</button>
        <button v-if="canWrite && d?.can_write" type="button" class="bbtn primary" @click="openTasks">Giao việc</button>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-else-if="d">
      <p v-if="d.level === 'brief'" class="bnote" role="note" data-testid="brief-note">Bạn chỉ được xem rút gọn: giá trị gói thầu, bảo lãnh và giá đối thủ được ẩn.</p>
      <dl class="bstats">
        <div class="bstat"><dt>Giai đoạn</dt><dd class="sm">{{ d.giai_doan || '—' }}</dd></div>
        <div class="bstat"><dt>Trạng thái</dt><dd class="sm"><BaseStatusPill :label="d.status" tone="info" /></dd></div>
        <div class="bstat"><dt>Hạn đóng thầu</dt><dd class="sm" :data-tone="deadlineTone(d.deadline.kind)">{{ d.deadline.text || formatDate(d.bid_close) }}</dd></div>
        <div v-if="full" class="bstat"><dt>Giá trị gói thầu</dt><dd class="sm">{{ formatVnd(d.bid_value) }}</dd></div>
        <div v-if="full" class="bstat"><dt>Bảo lãnh dự thầu</dt><dd class="sm">{{ formatVnd(d.guarantee_amount) }}</dd></div>
      </dl>

      <span class="blabel">Người phụ trách</span>
      <ul class="people">
        <li><span class="meta">Phụ trách</span> {{ d.phu_trach || '—' }}</li>
        <li><span class="meta">Người xử lý</span> {{ d.handler || '—' }}</li>
        <li v-if="d.sales_person"><span class="meta">Sale</span> {{ d.sales_person }}</li>
        <li><span class="meta">Quan sát ({{ d.watchers.length }}/{{ MAX_WATCHERS }})</span> {{ d.watchers.join(', ') || '—' }}</li>
      </ul>

      <template v-if="full">
        <span class="blabel">Bảo lãnh và kết quả</span>
        <ul class="people">
          <li><span class="meta">Ngân hàng bảo lãnh</span> {{ d.guarantee_bank || '—' }}</li>
          <li><span class="meta">Bảo lãnh hết hạn</span> {{ formatDate(d.guarantee_expiry) }}</li>
          <li><span class="meta">Giá đối thủ</span> {{ d.competitor_prices || '—' }}</li>
          <li><span class="meta">Ghi chú kết quả</span> {{ d.result_note || '—' }}</li>
        </ul>
      </template>

      <span class="blabel">Việc con ({{ d.tasks.length }})</span>
      <BaseDataTable :columns="COLS_T" :rows="d.tasks" :row-key="rowName" empty-title="Chưa giao việc cho gói thầu này">
        <template #cell-due_date="{ row }">{{ formatDate(row['due_date']) }}</template>
      </BaseDataTable>

      <template v-if="full">
        <span class="blabel">Nhật ký</span>
        <ul v-if="d.activity.length > 0" class="bactivity" data-testid="activity">
          <li v-for="(a, i) in d.activity" :key="i"><time>{{ formatDate(a.at, true) }}</time> {{ a.text }}</li>
        </ul>
        <p v-else class="meta">Chưa có hoạt động.</p>
      </template>

      <span class="blabel">Gói thầu khác của {{ d.customer }}</span>
      <RelatedTenderPackages :customer="d.customer" :exclude="d.name" />
    </template>

    <BaseSlideOverDrawer :open="resultOpen" title="Kết quả gói thầu" @close="resultOpen = false">
      <form class="bform" @submit.prevent="doMove('thang_thua', ketQua, trangThai)">
        <fieldset class="full">
          <legend class="meta">Kết quả</legend>
          <label class="bcheck"><input v-model="ketQua" type="radio" value="thang" @change="trangThai = defaultStatus('thang')" /> Thắng thầu</label>
          <label class="bcheck"><input v-model="ketQua" type="radio" value="thua" @change="trangThai = defaultStatus('thua')" /> Không trúng thầu</label>
        </fieldset>
        <BaseField label="Trạng thái" full><select v-model="trangThai"><option v-for="s in choices" :key="s" :value="s">{{ s }}</option></select></BaseField>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="resultOpen = false">Hủy</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="doMove('thang_thua', ketQua, trangThai)">Xác nhận</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="peopleOpen" title="Người phụ trách và quan sát" @close="peopleOpen = false">
      <form class="bform" novalidate @submit.prevent="savePeople">
        <BaseField label="Người phụ trách (email)" full><input v-model="people.phu_trach" autocomplete="off" /></BaseField>
        <BaseField label="Người xử lý (email)" full><input v-model="people.handler" autocomplete="off" /></BaseField>
        <BaseField :label="`Người quan sát: mỗi email một dòng (${watcherList.length}/${MAX_WATCHERS})`" full><textarea v-model="people.watchers" rows="6" /></BaseField>
        <p v-if="peopleError" class="bnote error full" role="alert">{{ peopleError }}</p>
      </form>
      <template #footer>
        <button type="button" class="bbtn" @click="peopleOpen = false">Hủy</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="savePeople">Lưu</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="tasksOpen" title="Giao việc theo giai đoạn" @close="tasksOpen = false">
      <p class="meta">Việc mẫu theo giai đoạn hiện tại. Sửa, thêm hoặc xóa dòng rồi giao (tối đa {{ MAX_TASKS }} việc).</p>
      <div v-for="(r, i) in rows" :key="i" class="trow">
        <input v-model="r.title" :aria-label="`Việc ${i + 1}`" autocomplete="off" />
        <input v-model="r.assignee" :aria-label="`Người làm việc ${i + 1}`" placeholder="Email người làm" autocomplete="off" />
        <input v-model="r.due_date" type="date" :aria-label="`Hạn việc ${i + 1}`" />
        <button type="button" class="bbtn ghost" @click="rows.splice(i, 1)">Xóa</button>
      </div>
      <button type="button" class="bbtn" :disabled="rows.length >= MAX_TASKS" @click="rows.push({ title: '', assignee: '', due_date: '' })">Thêm việc</button>
      <p v-if="tasksError" class="bnote error" role="alert">{{ tasksError }}</p>
      <template #footer>
        <button type="button" class="bbtn" @click="tasksOpen = false">Hủy</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="saveTasks">Giao {{ rows.length }} việc</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.meta { color: var(--color-text-muted); font-size: var(--font-size-12); }
.sm { font-size: var(--font-size-15); }
.sm[data-tone='late'] { color: var(--color-semantic-danger-text); }
.full { grid-column: 1 / -1; }
.people { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-6); }
.people .meta { display: inline-block; min-width: 140px; }
.stage select { font: inherit; font-size: var(--font-size-13); min-height: 32px; border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--v-bg-page); color: var(--color-text-body); }
.trow { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 2fr) 140px auto; gap: var(--space-6); margin-bottom: var(--space-8); }
.trow input { font: inherit; font-size: var(--font-size-13); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); padding: var(--space-4) var(--space-6); min-width: 0; background: var(--v-bg-page); color: var(--color-text-body); }
fieldset { border: 0; padding: 0; margin: 0; }
textarea { font: inherit; font-size: var(--font-size-13); border: 1px solid var(--color-border-input); border-radius: var(--radius-input); padding: var(--space-6); }
@media (max-width: 768px) { .trow { grid-template-columns: minmax(0, 1fr); } .stage select { min-height: 44px; } }
</style>
