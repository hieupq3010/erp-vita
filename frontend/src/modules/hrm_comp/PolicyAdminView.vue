<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { createPolicyDraft, discardPolicyDraft, editPolicyDraft, fetchPolicyOverview, fetchPolicyVersion, fetchPolicyVersions, fetchPositionOptions, fetchUnread, publishPolicy } from './api'
import { POLICY_STATUS_LABEL } from './logic'
import PolicyBody from './PolicyBody.vue'
import { filterPolicies, nextVersionOf, readLabel, statusTone, validateDraft, type PolicyDraftForm, type PolicyFilter } from './policyAdmin'
import RichTextEditor from './RichTextEditor.vue'
import type { PolicyOverview, PolicyVersion, PolicyVersionRow, UnreadReport } from './types'

const FILTERS: readonly { id: PolicyFilter; label: string }[] = [
  { id: 'all', label: 'Tất cả' },
  { id: 'effective', label: 'Đang hiệu lực' },
  { id: 'draft', label: 'Có bản nháp' },
  { id: 'unread', label: 'Còn người chưa đọc' },
]
const COLUMNS: TableColumn[] = [
  { key: 'policy_code', label: 'Mã' },
  { key: 'title', label: 'Chính sách' },
  { key: 'current_version', label: 'Hiệu lực' },
  { key: 'draft_version', label: 'Bản nháp' },
  { key: 'positions', label: 'Vị trí phải đọc' },
  { key: 'read', label: 'Đã đọc' },
]
const VERSION_COLUMNS: TableColumn[] = [
  { key: 'version', label: 'Phiên bản' },
  { key: 'status', label: 'Trạng thái' },
  { key: 'published_at', label: 'Phát hành' },
  { key: 'read', label: 'Đã đọc' },
]

const rows = ref<PolicyOverview[]>([])
const loading = ref(true)
const forbidden = ref<string | null>(null)
const filter = ref<PolicyFilter>('all')
const q = ref('')
const positions = ref<string[]>([])

const drawer = ref(false)
const selected = ref<PolicyOverview | null>(null)
const isNew = ref(false)
const form = ref<PolicyDraftForm>({ code: '', title: '', body: '', positions: [] })
const draftVersion = ref<number | null>(null)
const current = ref<PolicyVersion | null>(null)
const versions = ref<PolicyVersionRow[]>([])
const report = ref<UnreadReport | null>(null)
const errors = ref<Record<string, string>>({})
const busy = ref(false)
const confirm = ref<'publish' | 'discard' | null>(null)

const mayCreate = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'create'))
const mayWrite = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'write'))
const maySubmit = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'submit'))
const mayReport = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'export'))
const visible = computed(() => filterPolicies(rows.value, filter.value, q.value))
const tableRows = computed(() =>
  visible.value.map((r) => ({
    ...r,
    current_version: r.current_version === null ? 'Chưa phát hành' : `v${r.current_version}`,
    draft_version: r.draft_version === null ? '' : `v${r.draft_version}`,
    positions: r.required_positions.join(', ') || 'Chưa chọn',
    read: readLabel(r),
  })),
)
const versionRows = computed(() => versions.value.map((v) => ({ ...v, version: `v${v.version}`, status: POLICY_STATUS_LABEL[v.status], published_at: v.published_at?.slice(0, 10) ?? '', read: v.status === 'DRAFT' ? '' : readLabel(v) })))
const editing = computed(() => isNew.value || draftVersion.value !== null)
const title = computed(() => (isNew.value ? 'Soạn chính sách mới' : `${selected.value?.title ?? ''}${draftVersion.value !== null ? ` · nháp v${draftVersion.value}` : ''}`))

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await fetchPolicyOverview()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else toastError(describeError(e, 'Không tải được danh sách chính sách.'))
  } finally {
    loading.value = false
  }
}

async function ensurePositions(): Promise<void> {
  if (positions.value.length === 0) positions.value = await fetchPositionOptions().catch(() => [])
}

function startNew(): void {
  isNew.value = true
  selected.value = null
  draftVersion.value = null
  current.value = null
  versions.value = []
  report.value = null
  errors.value = {}
  form.value = { code: '', title: '', body: '', positions: [] }
  drawer.value = true
  void ensurePositions()
}

async function open(row: PolicyOverview): Promise<void> {
  isNew.value = false
  selected.value = row
  errors.value = {}
  report.value = null
  current.value = null
  draftVersion.value = row.draft_version
  drawer.value = true
  busy.value = true
  try {
    await ensurePositions()
    versions.value = await fetchPolicyVersions(row.policy_code)
    if (row.draft_version !== null) {
      const d = await fetchPolicyVersion(row.policy_code, row.draft_version)
      form.value = { code: d.policy_code, title: d.title, body: d.body_html, positions: [...d.required_positions] }
    }
    if (row.current_version !== null) {
      current.value = await fetchPolicyVersion(row.policy_code, row.current_version)
      if (mayReport.value) report.value = await fetchUnread(row.policy_code, row.current_version)
    }
  } catch (e) {
    toastError(describeError(e, 'Không mở được chính sách.'))
  } finally {
    busy.value = false
  }
}

function openByCode(code: string): void {
  const row = rows.value.find((x) => x.policy_code === code)
  if (row) void open(row)
}

async function newVersion(): Promise<void> {
  const row = selected.value
  const cur = current.value
  if (row === null || cur === null) return
  busy.value = true
  try {
    const r = await createPolicyDraft(row.policy_code, cur.title, cur.body_html, cur.required_positions)
    toastOk(`Đã tạo bản nháp v${r.version}, sao chép từ v${cur.version}.`)
    await load()
    const fresh = rows.value.find((x) => x.policy_code === row.policy_code)
    if (fresh) await open(fresh)
  } catch (e) {
    toastError(describeError(e, 'Không tạo được phiên bản mới.'))
  } finally {
    busy.value = false
  }
}

function check(forPublish: boolean): boolean {
  errors.value = validateDraft(form.value, { isNew: isNew.value, forPublish })
  return Object.keys(errors.value).length === 0
}

async function saveDraft(): Promise<boolean> {
  if (!check(false)) return false
  busy.value = true
  try {
    if (isNew.value) {
      const r = await createPolicyDraft(form.value.code.trim(), form.value.title.trim(), form.value.body, form.value.positions)
      toastOk(`Đã lưu nháp ${form.value.code.trim()} v${r.version}.`)
    } else if (selected.value !== null && draftVersion.value !== null) {
      await editPolicyDraft(selected.value.policy_code, draftVersion.value, form.value.title.trim(), form.value.body, form.value.positions)
      toastOk('Đã lưu bản nháp.')
    }
    return true
  } catch (e) {
    toastError(describeError(e, 'Không lưu được bản nháp.'))
    return false
  } finally {
    busy.value = false
  }
}

async function onSave(): Promise<void> {
  const wasNew = isNew.value
  const code = form.value.code.trim()
  if (!(await saveDraft())) return
  await load()
  const fresh = rows.value.find((x) => x.policy_code === (wasNew ? code : selected.value?.policy_code))
  if (fresh) await open(fresh)
  else drawer.value = false
}

function askPublish(): void {
  if (check(true)) confirm.value = 'publish'
}

async function doPublish(): Promise<void> {
  const code = isNew.value ? form.value.code.trim() : (selected.value?.policy_code ?? '')
  confirm.value = null
  if (!(await saveDraft())) return
  busy.value = true
  try {
    const latest = (await fetchPolicyVersions(code))[0]
    if (latest === undefined) throw new Error('no version')
    await publishPolicy(code, latest.version)
    toastOk(`Đã phát hành ${code} v${latest.version}. Nhân viên thuộc vị trí áp dụng sẽ thấy yêu cầu xác nhận đã đọc.`)
    await load()
    const fresh = rows.value.find((x) => x.policy_code === code)
    if (fresh) await open(fresh)
  } catch (e) {
    toastError(describeError(e, 'Không phát hành được.'))
  } finally {
    busy.value = false
  }
}

async function doDiscard(): Promise<void> {
  const row = selected.value
  confirm.value = null
  if (row === null || draftVersion.value === null) return
  busy.value = true
  try {
    await discardPolicyDraft(row.policy_code, draftVersion.value)
    toastOk('Đã xóa bản nháp.')
    drawer.value = false
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không xóa được bản nháp.'))
  } finally {
    busy.value = false
  }
}

function togglePosition(p: string): void {
  const set = new Set(form.value.positions)
  if (set.has(p)) set.delete(p)
  else set.add(p)
  form.value.positions = [...set].sort()
}

if (mayCreate.value) usePageAction({ label: 'Soạn chính sách', run: startNew })
onMounted(() => void load())
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="policy-admin">
    <BasePageHeader eyebrow="Nhân sự" title="Soạn và theo dõi chính sách" subtitle="Soạn chính sách bằng trình soạn văn bản, phát hành theo phiên bản và theo dõi ai đã đọc." />
    <BaseFilterBar v-model:search="q" placeholder="Tìm theo mã hoặc tiêu đề…">
      <div class="bchips" role="group" aria-label="Lọc chính sách">
        <button v-for="f in FILTERS" :key="f.id" type="button" class="bchip" :aria-pressed="filter === f.id" @click="filter = f.id">{{ f.label }}</button>
      </div>
      <template #end><span class="hint">{{ visible.length }} chính sách</span></template>
    </BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="tableRows" :row-key="(r) => r.policy_code" :loading="loading" clickable empty-title="Chưa có chính sách nào" empty-text="Bấm Soạn chính sách để tạo chính sách đầu tiên." @row-click="(r) => openByCode(r.policy_code)">
      <template #cell-draft_version="{ row }"><BaseStatusPill v-if="row.draft_version" :label="`Nháp ${row.draft_version}`" tone="info" /><span v-else class="hint">—</span></template>
    </BaseDataTable>

    <BaseSlideOverDrawer :open="drawer" :title="title" @close="drawer = false">
      <div v-if="editing" data-testid="policy-editor">
        <p v-if="!isNew" class="bnote">Bản nháp chưa phát hành, còn sửa được. Phát hành xong nội dung bị khóa; muốn đổi phải tạo phiên bản mới.</p>
        <div class="bform">
          <div v-if="isNew" class="bfield full">
            <label for="pa-code">Mã chính sách</label>
            <input id="pa-code" v-model="form.code" autocomplete="off" placeholder="VD: NOI-QUY-2026" spellcheck="false" data-testid="policy-code" />
            <span v-if="errors['code']" class="err" role="alert">{{ errors['code'] }}</span>
          </div>
          <div class="bfield full">
            <label for="pa-title">Tiêu đề</label>
            <input id="pa-title" v-model="form.title" autocomplete="off" data-testid="policy-title" />
            <span v-if="errors['title']" class="err" role="alert">{{ errors['title'] }}</span>
          </div>
          <div class="bfield full">
            <span class="plabel">Vị trí phải đọc</span>
            <div class="bchips" role="group" aria-label="Vị trí phải đọc" data-testid="policy-positions">
              <button v-for="p in positions" :key="p" type="button" class="bchip" :aria-pressed="form.positions.includes(p)" @click="togglePosition(p)">{{ p }}</button>
              <span v-if="positions.length === 0" class="hint">Chưa có vị trí nào trong hệ thống.</span>
            </div>
            <span v-if="errors['positions']" class="err" role="alert">{{ errors['positions'] }}</span>
          </div>
          <div class="bfield full">
            <span class="plabel">Nội dung</span>
            <RichTextEditor v-model="form.body" label="Nội dung chính sách" :disabled="busy" />
            <span v-if="errors['body']" class="err" role="alert">{{ errors['body'] }}</span>
          </div>
        </div>
      </div>

      <template v-else-if="current">
        <span class="blabel">Bản đang hiệu lực · v{{ current.version }}</span>
        <p class="meta">
          <BaseStatusPill :label="POLICY_STATUS_LABEL[current.status]" :tone="statusTone(current.status)" />
          Phát hành {{ current.published_at?.slice(0, 10) ?? '—' }} · áp dụng cho {{ current.required_positions.join(', ') || 'mọi vị trí' }}
        </p>
        <PolicyBody :html="current.body_html" />
        <p v-if="mayCreate" class="newv"><button type="button" class="bbtn" :disabled="busy" data-testid="policy-new-version" @click="newVersion"><BaseIcon name="edit" :size="16" />Soạn phiên bản v{{ selected ? nextVersionOf(selected) : '' }}</button></p>
      </template>

      <template v-if="!isNew && versions.length > 0">
        <span class="blabel">Lịch sử phiên bản</span>
        <BaseDataTable :columns="VERSION_COLUMNS" :rows="versionRows" :row-key="(r) => String(r.version)" empty-title="Chưa có phiên bản" />
      </template>

      <template v-if="report">
        <span class="blabel">Theo dõi đã đọc · v{{ report.version }}</span>
        <div class="bar" role="img" :aria-label="`Đã đọc ${report.percent_read}%`"><span :style="{ width: `${report.percent_read}%` }" /></div>
        <p class="meta" data-testid="policy-read-stat">Đã đọc {{ report.read }}/{{ report.required }} người ({{ report.percent_read }}%).</p>
        <ul v-if="report.people.length > 0" class="people" data-testid="policy-unread-list">
          <li v-for="u in report.people" :key="u.employee"><strong>{{ u.name }}</strong><span>{{ u.position }}</span></li>
        </ul>
        <p v-else class="hint">Mọi người trong vị trí áp dụng đã đọc.</p>
      </template>

      <template #footer>
        <button v-if="editing && draftVersion !== null && mayWrite" type="button" class="bbtn danger" :disabled="busy" @click="confirm = 'discard'"><BaseIcon name="remove" :size="16" />Xóa nháp</button>
        <button type="button" class="bbtn" @click="drawer = false">Đóng</button>
        <button v-if="editing" type="button" class="bbtn" :disabled="busy" data-testid="policy-save" @click="onSave"><BaseIcon name="save" :size="16" />Lưu nháp</button>
        <button v-if="editing && maySubmit" type="button" class="bbtn primary" :disabled="busy" data-testid="policy-publish" @click="askPublish"><BaseIcon name="send" :size="16" />Phát hành</button>
      </template>
    </BaseSlideOverDrawer>

    <BaseConfirmModal :open="confirm === 'publish'" title="Phát hành chính sách?" message="Nội dung sẽ bị khóa và bản hiện hành (nếu có) chuyển sang hết hiệu lực. Nhân viên thuộc các vị trí đã chọn phải xác nhận đã đọc." confirm-label="Phát hành" :busy="busy" @confirm="doPublish" @cancel="confirm = null" />
    <BaseConfirmModal :open="confirm === 'discard'" title="Xóa bản nháp?" message="Bản nháp chưa phát hành sẽ bị xóa vĩnh viễn. Các phiên bản đã phát hành không bị ảnh hưởng." confirm-label="Xóa nháp" danger :busy="busy" @confirm="doDiscard" @cancel="confirm = null" />
  </div>
</template>

<style scoped>
.plabel { font-size: var(--font-size-12); color: var(--color-text-tertiary); font-weight: var(--font-weight-medium); }
.meta { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); margin: 0 0 var(--space-12); color: var(--color-text-muted); font-size: var(--font-size-13); }
.newv { margin: var(--space-12) 0 0; }
.bar { height: 8px; border-radius: var(--radius-tag); background: var(--color-surface-chip); overflow: hidden; }
.bar span { display: block; height: 100%; background: var(--color-semantic-success); border-radius: var(--radius-tag); }
.people { list-style: none; margin: var(--space-8) 0 0; padding: 0; }
.people li { display: flex; justify-content: space-between; gap: var(--space-8); padding: var(--space-6) 0; border-bottom: 1px solid var(--color-border-subtle); font-size: var(--font-size-13); }
.people span { color: var(--color-text-muted); }
.hint { color: var(--color-text-muted); font-size: var(--font-size-12); }
</style>
