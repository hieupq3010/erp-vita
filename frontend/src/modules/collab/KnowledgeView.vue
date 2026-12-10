<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { archiveArticle, deleteArticle, getArticle, listArticles, reviewArticle, saveArticle, submitArticle } from './knowledgeApi'
import type { KbArticle, KbList, KbStatus } from './knowledgeApi'
import { KB_ORDER, KB_STATUS, actionsFor, audienceLabel } from './knowledgeLogic'

const q = ref('')
const status = ref<KbStatus | ''>('')
const data = ref<KbList>({ items: [], counts: { draft: 0, pending_review: 0, published: 0, rejected: 0, archived: 0 }, can_review: false })
const current = ref<KbArticle | null>(null)
const editing = ref(false)
const form = ref({ name: '', title: '', answer: '', category: '', tags: '' })
const loading = ref(true)
const busy = ref(false)
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const rejectNote = ref('')
const makePublic = ref(false)
const confirmDel = ref(false)

const me = computed(() => session.data?.user ?? '')
const mayCreate = computed(() => session.data !== null && can(session.data, 'mod_collab', 'create'))
const mayWrite = computed(() => session.data !== null && can(session.data, 'mod_collab', 'write'))
const maySubmit = computed(() => session.data !== null && can(session.data, 'mod_collab', 'submit'))
const acts = computed(() => (current.value ? actionsFor(current.value, me.value, data.value.can_review, mayWrite.value, maySubmit.value) : null))

function fail(e: unknown, fallback: string): void {
  if (isForbidden(e)) forbidden.value = e.code
  else error.value = describeError(e, fallback)
}

async function load(): Promise<void> {
  try {
    data.value = await listArticles(q.value, status.value)
    error.value = null
  } catch (e) {
    fail(e, 'Không tải được kho tri thức.')
  } finally {
    loading.value = false
  }
}

async function select(name: string): Promise<void> {
  try {
    current.value = await getArticle(name)
    editing.value = false
    rejectNote.value = ''
    makePublic.value = false
  } catch (e) {
    fail(e, 'Không mở được bài viết.')
  }
}

function newArticle(): void {
  current.value = null
  form.value = { name: '', title: '', answer: '', category: '', tags: '' }
  editing.value = true
}

function editCurrent(): void {
  const a = current.value
  if (a === null) return
  form.value = { name: a.name, title: a.title, answer: a.answer ?? '', category: a.category, tags: a.tags }
  editing.value = true
}

async function run(fn: () => Promise<unknown>, ok: string, name: string | null = null): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    await load()
    const target = name ?? current.value?.name ?? null
    if (target !== null) await select(target)
  } catch (e) {
    toastError(describeError(e, 'Thao tác không thành công.'))
  } finally {
    busy.value = false
  }
}

async function save(): Promise<void> {
  const f = form.value
  if (f.title.trim() === '' || f.answer.trim() === '') return void toastError('Nhập tiêu đề và nội dung.')
  busy.value = true
  try {
    const r = await saveArticle({ ...(f.name ? { name: f.name } : {}), title: f.title, answer: f.answer, category: f.category, tags: f.tags })
    toastOk('Đã lưu bài viết.')
    await load()
    await select(r.name)
  } catch (e) {
    toastError(describeError(e, 'Không lưu được bài viết.'))
  } finally {
    busy.value = false
  }
}

const submit = (): Promise<void> => run(() => submitArticle(current.value?.name ?? ''), 'Đã gửi duyệt.')
const approve = (): Promise<void> => run(() => reviewArticle(current.value?.name ?? '', 'approve', '', makePublic.value), 'Đã duyệt và xuất bản.')
const reject = (): Promise<void> => {
  if (rejectNote.value.trim() === '') {
    toastError('Cần nêu lý do từ chối.')
    return Promise.resolve()
  }
  return run(() => reviewArticle(current.value?.name ?? '', 'reject', rejectNote.value), 'Đã từ chối bài viết.')
}
const archive = (restore: boolean): Promise<void> => run(() => archiveArticle(current.value?.name ?? '', restore), restore ? 'Đã khôi phục về nháp.' : 'Đã lưu trữ bài viết.')
async function remove(): Promise<void> {
  const name = current.value?.name
  confirmDel.value = false
  if (!name) return
  busy.value = true
  try {
    await deleteArticle(name)
    toastOk('Đã xoá bài viết.')
    current.value = null
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không xoá được bài viết.'))
  } finally {
    busy.value = false
  }
}

let t: ReturnType<typeof setTimeout> | null = null
watch([q, status], () => {
  if (t !== null) clearTimeout(t)
  t = setTimeout(() => void load(), 250)
})
onMounted(load)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="kb">
    <BasePageHeader eyebrow="Công việc" title="Tri thức nội bộ" subtitle="Bài viết hướng dẫn, quy trình và câu trả lời mẫu; bài được duyệt mới xuất bản">
      <template #actions><button v-if="mayCreate" type="button" class="bbtn primary" data-testid="kb-new" @click="newArticle">Viết bài mới</button></template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>

    <div class="kb">
      <section class="list" aria-label="Danh sách bài viết">
        <label class="bfield"><span class="visually-hidden">Tìm bài viết</span><input v-model="q" type="search" placeholder="Tìm theo tiêu đề, thẻ, nội dung" autocomplete="off" data-testid="kb-q" /></label>
        <div class="btabs" role="tablist" aria-label="Trạng thái bài">
          <button type="button" role="tab" class="btab" :aria-selected="status === ''" @click="status = ''">Tất cả</button>
          <button v-for="s in KB_ORDER" :key="s" type="button" role="tab" class="btab" :aria-selected="status === s" :data-testid="`kb-tab-${s}`" @click="status = s">
            {{ KB_STATUS[s].label }} {{ data.counts[s] }}
          </button>
        </div>
        <div v-if="loading" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 44px; margin-bottom: 8px" /></div>
        <p v-else-if="data.items.length === 0" class="empty" data-testid="kb-empty">Chưa có bài viết phù hợp.</p>
        <ul v-else class="items">
          <li v-for="a in data.items" :key="a.name">
            <button type="button" class="item" :aria-current="current?.name === a.name" :data-testid="`kb-item-${a.slug || a.name}`" @click="select(a.name)">
              <strong>{{ a.title }}</strong>
              <span class="sub"><BaseStatusPill :label="KB_STATUS[a.status].label" :tone="KB_STATUS[a.status].tone" /> {{ a.category }}</span>
            </button>
          </li>
        </ul>
      </section>

      <section class="reader" aria-label="Nội dung bài viết" data-testid="kb-reader">
        <form v-if="editing" class="bform" @submit.prevent="save">
          <h2 class="full">{{ form.name ? 'Sửa bài viết' : 'Bài viết mới' }}</h2>
          <div class="bfield full"><label for="kb-title">Tiêu đề</label><input id="kb-title" v-model="form.title" maxlength="140" required autocomplete="off" data-testid="kb-title" /></div>
          <div class="bfield"><label for="kb-cat">Nhóm</label><input id="kb-cat" v-model="form.category" maxlength="60" autocomplete="off" data-testid="kb-category" /></div>
          <div class="bfield"><label for="kb-tags">Thẻ (cách nhau bằng dấu phẩy)</label><input id="kb-tags" v-model="form.tags" maxlength="200" autocomplete="off" /></div>
          <div class="bfield full"><label for="kb-body">Nội dung</label><textarea id="kb-body" v-model="form.answer" rows="12" maxlength="20000" required data-testid="kb-body" /></div>
          <p v-if="form.name && current?.status === 'published'" class="bnote warn full">Sửa bài đã xuất bản sẽ đưa bài về nháp và gỡ khỏi cổng khách cho tới khi được duyệt lại.</p>
          <div class="full row">
            <button type="submit" class="bbtn primary" :disabled="busy" data-testid="kb-save">Lưu bài viết</button>
            <button type="button" class="bbtn" @click="editing = false">Hủy</button>
          </div>
        </form>

        <article v-else-if="current" class="doc">
          <header>
            <h2 data-testid="kb-doc-title">{{ current.title }}</h2>
            <p class="sub">
              <BaseStatusPill :label="KB_STATUS[current.status].label" :tone="KB_STATUS[current.status].tone" />
              <span v-if="audienceLabel(current)">{{ audienceLabel(current) }}</span>
              <span>Tác giả {{ current.owner }}</span>
              <span v-if="current.reviewed_by">Duyệt bởi {{ current.reviewed_by }}</span>
            </p>
            <p v-if="current.status === 'rejected' && current.review_note" class="bnote warn" data-testid="kb-reject-note">Lý do từ chối: {{ current.review_note }}</p>
          </header>
          <div class="body">{{ current.answer }}</div>
          <footer v-if="acts" class="actions">
            <button v-if="acts.edit" type="button" class="bbtn" data-testid="kb-edit" @click="editCurrent">Sửa</button>
            <button v-if="acts.submit" type="button" class="bbtn primary" :disabled="busy" data-testid="kb-submit" @click="submit">Gửi duyệt</button>
            <button v-if="acts.archive" type="button" class="bbtn" :disabled="busy" @click="archive(false)">Lưu trữ</button>
            <button v-if="acts.restore" type="button" class="bbtn" :disabled="busy" @click="archive(true)">Khôi phục về nháp</button>
            <button v-if="acts.remove" type="button" class="bbtn ghost" @click="confirmDel = true">Xoá</button>
          </footer>
          <section v-if="acts?.approve" class="review" aria-label="Duyệt bài" data-testid="kb-review">
            <h3>Duyệt bài này</h3>
            <label class="bcheck"><input v-model="makePublic" type="checkbox" data-testid="kb-public" /> Công khai ra cổng khách khi xuất bản</label>
            <div class="bfield"><label for="kb-rej">Lý do (bắt buộc khi từ chối)</label><textarea id="kb-rej" v-model="rejectNote" rows="2" maxlength="500" data-testid="kb-reject-text" /></div>
            <div class="row">
              <button type="button" class="bbtn primary" :disabled="busy" data-testid="kb-approve" @click="approve">Duyệt và xuất bản</button>
              <button type="button" class="bbtn" :disabled="busy" data-testid="kb-reject" @click="reject">Từ chối</button>
            </div>
          </section>
          <p v-else-if="current.status === 'pending_review'" class="sub">Bài đang chờ người duyệt khác. Người soạn không tự duyệt bài của mình.</p>
        </article>
        <p v-else class="empty">Chọn một bài ở danh sách hoặc viết bài mới.</p>
      </section>
    </div>

    <BaseConfirmModal :open="confirmDel" title="Xoá bài viết?" message="Bài viết sẽ bị xoá và không hoàn tác được." confirm-label="Xoá" danger @confirm="remove" @cancel="confirmDel = false" />
  </div>
</template>

<style scoped>
.kb { display: grid; grid-template-columns: minmax(260px, 340px) minmax(0, 1fr); gap: var(--space-12); align-items: start; }
.list, .reader { border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--color-surface-page); padding: var(--space-12); min-width: 0; }
.list { display: flex; flex-direction: column; gap: var(--space-8); }
.items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.item { width: 100%; display: flex; flex-direction: column; gap: var(--space-2); text-align: left; padding: var(--space-8); border: 0; border-radius: var(--radius-card); background: transparent; cursor: pointer; font: inherit; color: inherit; }
.item:hover { background: var(--color-surface-hover); }
.item[aria-current='true'] { background: var(--color-surface-muted); }
.sub { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); margin: 0; color: var(--color-text-subtle); font-size: var(--font-size-12); }
.empty { margin: 0; padding: var(--space-16); text-align: center; color: var(--color-text-subtle); }
.doc h2 { margin: 0 0 var(--space-4); font-size: var(--font-size-20); }
.body { margin: var(--space-12) 0; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.6; }
.actions, .row { display: flex; flex-wrap: wrap; gap: var(--space-8); }
.review { margin-top: var(--space-16); border-top: 1px solid var(--color-border-subtle); padding-top: var(--space-12); display: flex; flex-direction: column; gap: var(--space-8); }
.review h3 { margin: 0; font-size: var(--font-size-13); }
.full { grid-column: 1 / -1; }
@media (max-width: 768px) {
  .kb { grid-template-columns: minmax(0, 1fr); }
}
</style>
