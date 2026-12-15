<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { useRoute } from 'vue-router'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { session } from '../../core/session'
import { runAction, useAsync } from '../../core/useAsync'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import * as api from './tasksApi'
import { COLUMNS, ROLE_LABEL, STATUS_LABEL, attachmentError, downloadB64, formatSize, groupTone, parseList, readFileB64 } from './tasksLogic'
import type { ColumnId } from './types'

const route = useRoute()
const uid = useId()
const name = computed(() => String(route.params['name'] ?? ''))
const load = useAsync(() => api.taskDetail(name.value), 'Không tải được việc.')
const users = ref<string[]>([])
void api.loadUsers().then((u) => (users.value = u))
const me = computed(() => session.data?.user ?? '')
const busy = ref(false)

const t = computed(() => load.data.value)
const colLabel = (c: ColumnId): string => COLUMNS.find((x) => x.key === c)?.label ?? c

// biểu mẫu
const dueNew = ref('')
const extDue = ref('')
const extReason = ref('')
const declineReason = ref('')
const result = ref('')
const supportNote = ref('')
const lateReason = ref('')
const checkText = ref('')
const commentText = ref('')
const editing = ref<{ name: string; text: string } | null>(null)
const returnFor = ref<ColumnId | null>(null)
const returnReason = ref('')
const peopleOpen = ref(false)
const pAssignee = ref('')
const pCo = ref('')
const pWatch = ref('')

async function act(fn: () => Promise<unknown>, okMsg: string): Promise<boolean> {
  busy.value = true
  const ok = await runAction(fn, toastError)
  busy.value = false
  if (ok) {
    toastOk(okMsg)
    await load.reload()
  }
  return ok
}

async function move(to: ColumnId): Promise<void> {
  if (t.value?.status === 'Pending Review' && to === 'dang_lam') {
    returnFor.value = to
    returnReason.value = ''
    return
  }
  await act(() => api.moveTask(name.value, to), 'Đã chuyển việc')
}
async function confirmReturn(): Promise<void> {
  if (returnReason.value.trim() === '') return toastError('Trả lại việc bắt buộc nhập lý do.')
  const to = returnFor.value
  if (to === null) return
  returnFor.value = null
  await act(() => api.moveTask(name.value, to, returnReason.value.trim()), 'Đã trả lại việc')
}
async function saveDue(): Promise<void> {
  if (await act(() => api.setDue(name.value, dueNew.value), 'Đã đổi hạn')) dueNew.value = ''
}
async function sendExtension(): Promise<void> {
  if (await act(() => api.requestExtension(name.value, extDue.value, extReason.value), 'Đã gửi yêu cầu lùi hạn')) {
    extDue.value = ''
    extReason.value = ''
  }
}
async function decide(approve: boolean): Promise<void> {
  if (!approve && declineReason.value.trim() === '') return toastError('Từ chối lùi hạn bắt buộc nhập lý do.')
  if (await act(() => api.decideExtension(name.value, approve, declineReason.value.trim()), approve ? 'Đã duyệt lùi hạn' : 'Đã từ chối lùi hạn')) declineReason.value = ''
}
async function saveResult(): Promise<void> {
  await act(() => api.recordResult(name.value, result.value), 'Đã ghi kết quả')
}
async function toggleSupport(needed: boolean): Promise<void> {
  await act(() => api.needSupport(name.value, needed, supportNote.value), needed ? 'Đã báo cần hỗ trợ' : 'Đã bỏ yêu cầu hỗ trợ')
}
async function saveLate(): Promise<void> {
  await act(() => api.setLateReason(name.value, lateReason.value), 'Đã ghi lý do trễ')
}
async function tick(i: number, done: boolean): Promise<void> {
  await act(() => api.toggleCheck(name.value, i, done), 'Đã cập nhật checklist')
}
async function addCheck(): Promise<void> {
  if (await act(() => api.addChecklistItem(name.value, checkText.value), 'Đã thêm mục')) checkText.value = ''
}
async function sendComment(): Promise<void> {
  if (await act(() => api.addComment(name.value, commentText.value), 'Đã gửi bình luận')) commentText.value = ''
}
async function saveEdit(): Promise<void> {
  const e = editing.value
  if (e === null) return
  if (await act(() => api.editComment(e.name, e.text), 'Đã sửa bình luận')) editing.value = null
}
async function removeComment(id: string): Promise<void> {
  await act(() => api.deleteComment(id), 'Đã xóa bình luận')
}
async function upload(e: Event): Promise<void> {
  const input = e.target as HTMLInputElement
  const files = [...(input.files ?? [])]
  input.value = ''
  let count = t.value?.attachments.length ?? 0
  for (const f of files) {
    const bad = attachmentError(f, count)
    if (bad !== null) {
      toastError(bad)
      continue
    }
    const b64 = await readFileB64(f)
    if (await act(() => api.addAttachment(name.value, { file_name: f.name, content_type: f.type, content_b64: b64 }), `Đã tải lên ${f.name}`)) count += 1
  }
}
async function download(id: string): Promise<void> {
  busy.value = true
  await runAction(async () => {
    const a = await api.getAttachment(id)
    downloadB64(a.file_name, a.content_type, a.content_b64)
  }, toastError)
  busy.value = false
}
async function removeAttachment(id: string): Promise<void> {
  await act(() => api.deleteAttachment(id), 'Đã xóa tệp')
}
function openPeople(): void {
  const d = t.value
  if (!d) return
  pAssignee.value = d.assignee ?? ''
  pCo.value = d.co_workers.join(', ')
  pWatch.value = d.watchers.join(', ')
  peopleOpen.value = true
}
async function savePeople(): Promise<void> {
  if (await act(() => api.setPeople(name.value, pAssignee.value, parseList(pCo.value), parseList(pWatch.value)), 'Đã cập nhật người thực hiện')) peopleOpen.value = false
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage narrow" data-testid="task-detail">
    <BasePageHeader eyebrow="Việc" :title="t?.title ?? 'Chi tiết việc'" :subtitle="t ? `${ROLE_LABEL[t.role]} · ${STATUS_LABEL[t.status]}` : ''">
      <template #actions><router-link class="bbtn" to="/vita/projects/my">Việc của tôi</router-link></template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <p v-if="load.loading.value && !t" class="bnote" aria-busy="true">Đang tải…</p>
    <template v-if="t">
      <h2 class="title">{{ t.title }}</h2>
      <div class="pills">
        <BaseStatusPill :label="STATUS_LABEL[t.status]" tone="info" />
        <BaseStatusPill v-if="t.due_date" :label="`Hạn ${formatDate(t.due_date)}`" :tone="groupTone(t.group)" />
        <BaseStatusPill v-if="t.days_late > 0" :label="`Trễ ${t.days_late} ngày`" tone="danger" />
        <BaseStatusPill v-if="t.need_support" label="Cần hỗ trợ" tone="warning" />
      </div>
      <p v-if="t.description" class="desc">{{ t.description }}</p>
      <p v-if="t.return_reason" class="bnote warn" role="status">Bị trả lại: {{ t.return_reason }}</p>

      <section class="dsec" aria-label="Chuyển trạng thái" data-testid="move-actions">
        <h3>Trạng thái</h3>
        <div class="row">
          <button v-for="c in t.reachable" :key="c" type="button" class="bbtn" :class="{ primary: c === 'xong' }" :disabled="busy" @click="move(c)">
            {{ t.status === 'Pending Review' && c === 'dang_lam' ? 'Trả lại' : t.status === 'Pending Review' && c === 'xong' ? 'Duyệt xong' : `Chuyển sang ${colLabel(c)}` }}
          </button>
          <span v-if="t.reachable.length === 0" class="muted">Bạn không có thao tác chuyển trạng thái cho việc này.</span>
        </div>
      </section>

      <section class="dsec" aria-label="Người thực hiện">
        <h3>Người thực hiện <button v-if="t.role === 'assigner'" type="button" class="bbtn ghost" @click="openPeople">Đổi</button></h3>
        <dl class="kv">
          <dt>Người giao</dt><dd>{{ t.assigned_by }}</dd>
          <dt>Người làm</dt><dd>{{ t.assignee ?? 'Chưa giao' }}</dd>
          <dt>Hỗ trợ</dt><dd>{{ t.co_workers.join(', ') || '—' }}</dd>
          <dt>Theo dõi</dt><dd>{{ t.watchers.join(', ') || '—' }}</dd>
          <dt>Bắt đầu</dt><dd>{{ formatDate(t.start_date) }}</dd>
          <dt v-if="t.link">Liên kết</dt><dd v-if="t.link" data-testid="task-link"><router-link v-if="t.link.doctype === 'Vita Meeting'" to="/vita/meetings">{{ t.link.doctype }} {{ t.link.name }}</router-link><template v-else>{{ t.link.doctype }} {{ t.link.name }}</template></dd>
        </dl>
        <form v-if="peopleOpen" class="bform" @submit.prevent="savePeople">
          <label class="bfield"><span class="blabel">Người làm chính</span><input v-model="pAssignee" list="task-users" /></label>
          <label class="bfield"><span class="blabel">Hỗ trợ (phân cách bằng dấu phẩy)</span><input v-model="pCo" list="task-users" /></label>
          <label class="bfield"><span class="blabel">Theo dõi</span><input v-model="pWatch" list="task-users" /></label>
          <div class="row"><button type="submit" class="bbtn primary" :disabled="busy">Lưu</button><button type="button" class="bbtn" @click="peopleOpen = false">Hủy</button></div>
        </form>
        <datalist id="task-users"><option v-for="u in users" :key="u" :value="u" /></datalist>
      </section>

      <section class="dsec" aria-label="Hạn xử lý">
        <h3>Hạn xử lý</h3>
        <form v-if="t.can_set_due" class="row" @submit.prevent="saveDue">
          <label class="bfield"><span class="blabel">Hạn mới</span><input v-model="dueNew" type="date" required /></label>
          <button type="submit" class="bbtn" :disabled="busy">Đổi hạn</button>
        </form>
        <form v-if="t.can_request_extension && !t.can_set_due" class="bform" @submit.prevent="sendExtension">
          <label class="bfield"><span class="blabel">Hạn mới đề xuất</span><input v-model="extDue" type="date" required /></label>
          <label class="bfield"><span class="blabel">Lý do</span><input v-model="extReason" required /></label>
          <div class="row"><button type="submit" class="bbtn" :disabled="busy">Xin lùi hạn</button></div>
        </form>
        <div v-if="t.deadline_request" class="bnote warn" role="status" data-testid="ext-request">
          {{ t.deadline_request.by }} xin lùi hạn sang {{ formatDate(t.deadline_request.new_due) }}: {{ t.deadline_request.reason }}
          <div v-if="t.can_decide_extension" class="row">
            <input v-model="declineReason" aria-label="Lý do từ chối" placeholder="Lý do (bắt buộc khi từ chối)" />
            <button type="button" class="bbtn primary" :disabled="busy" @click="decide(true)">Duyệt</button>
            <button type="button" class="bbtn danger" :disabled="busy" @click="decide(false)">Từ chối</button>
          </div>
        </div>
        <form v-if="t.overdue && t.can_edit" class="row" @submit.prevent="saveLate">
          <label class="bfield grow"><span class="blabel">Lý do trễ</span><input v-model="lateReason" :placeholder="t.late_reason || 'Vì sao việc trễ hạn'" required /></label>
          <button type="submit" class="bbtn" :disabled="busy">Ghi lý do trễ</button>
        </form>
        <p v-if="t.late_reason" class="muted">Lý do trễ đã ghi: {{ t.late_reason }}</p>
      </section>

      <section v-if="t.can_edit" class="dsec" aria-label="Kết quả và hỗ trợ">
        <h3>Kết quả</h3>
        <form class="row" @submit.prevent="saveResult">
          <label class="bfield grow"><span class="blabel">Kết quả công việc</span><textarea v-model="result" rows="2" :placeholder="t.result_note || 'Ghi kết quả đạt được'" required /></label>
          <button type="submit" class="bbtn" :disabled="busy">Ghi kết quả</button>
        </form>
        <p v-if="t.result_note" class="muted">Kết quả hiện tại: {{ t.result_note }}</p>
        <div v-if="t.role !== 'assigner'" class="row">
          <label class="bfield grow"><span class="blabel">Cần hỗ trợ gì</span><input v-model="supportNote" :placeholder="t.support_note || 'Nêu rõ nội dung cần hỗ trợ'" /></label>
          <button type="button" class="bbtn" :disabled="busy" @click="toggleSupport(true)">Báo cần hỗ trợ</button>
          <button v-if="t.need_support" type="button" class="bbtn" :disabled="busy" @click="toggleSupport(false)">Bỏ yêu cầu</button>
        </div>
      </section>

      <section class="dsec" aria-label="Checklist">
        <h3>Checklist <span class="muted">{{ t.checklist_done }}/{{ t.checklist_total }}</span></h3>
        <ul class="plain">
          <li v-for="(c, i) in t.checklist" :key="i">
            <label class="bcheck"><input type="checkbox" :checked="c.done" :disabled="!t.can_edit || busy" @change="tick(i, ($event.target as HTMLInputElement).checked)" /> {{ c.text }}</label>
          </li>
          <li v-if="t.checklist.length === 0" class="muted">Chưa có mục nào.</li>
        </ul>
        <form v-if="t.can_edit" class="row" @submit.prevent="addCheck">
          <label class="bfield grow"><span class="blabel">Thêm mục</span><input v-model="checkText" required /></label>
          <button type="submit" class="bbtn" :disabled="busy">Thêm</button>
        </form>
      </section>

      <section class="dsec" aria-label="Tệp đính kèm">
        <h3>Đính kèm ({{ t.attachments.length }})</h3>
        <ul class="plain">
          <li v-for="a in t.attachments" :key="a.name" class="row">
            <button type="button" class="bbtn ghost" :disabled="busy" @click="download(a.name)">{{ a.file_name }}</button>
            <span class="muted">{{ formatSize(a.size) }} · {{ a.by }}</span>
            <button v-if="a.by === me || t.role === 'assigner'" type="button" class="bbtn ghost" :disabled="busy" @click="removeAttachment(a.name)">Xóa</button>
          </li>
          <li v-if="t.attachments.length === 0" class="muted">Chưa có tệp.</li>
        </ul>
        <label v-if="t.can_edit" class="bfield"><span class="blabel">Tải lên (PDF, ảnh, Word, Excel, văn bản; tối đa 5 MB)</span><input type="file" multiple @change="upload" /></label>
      </section>

      <section class="dsec" aria-label="Bình luận" data-testid="comments">
        <h3>Bình luận ({{ t.comments.length }})</h3>
        <ul class="plain">
          <li v-for="c in t.comments" :key="c.name" class="cmt">
            <div class="muted">{{ c.by }} · {{ formatDate(c.at, true) }}<template v-if="c.edited"> · đã sửa</template></div>
            <form v-if="editing?.name === c.name" class="row" @submit.prevent="saveEdit">
              <input v-model="editing.text" class="grow" :aria-label="`Sửa bình luận ${uid}`" required />
              <button type="submit" class="bbtn primary" :disabled="busy">Lưu</button>
              <button type="button" class="bbtn" @click="editing = null">Hủy</button>
            </form>
            <p v-else>{{ c.text }}</p>
            <div v-if="c.by === me && editing?.name !== c.name" class="row">
              <button type="button" class="bbtn ghost" @click="editing = { name: c.name, text: c.text }">Sửa</button>
              <button type="button" class="bbtn ghost" :disabled="busy" @click="removeComment(c.name)">Xóa</button>
            </div>
          </li>
        </ul>
        <form class="row" @submit.prevent="sendComment">
          <label class="bfield grow"><span class="blabel">Viết bình luận</span><textarea v-model="commentText" rows="2" required /></label>
          <button type="submit" class="bbtn primary" :disabled="busy">Gửi</button>
        </form>
      </section>

      <section class="dsec" aria-label="Nhật ký">
        <h3>Nhật ký</h3>
        <ul class="bactivity">
          <li v-for="(a, i) in t.activity" :key="i"><span class="muted">{{ formatDate(a.at, true) }} · {{ a.by }}</span> {{ a.text }}</li>
          <li v-if="t.activity.length === 0" class="muted">Chưa có hoạt động.</li>
        </ul>
      </section>
    </template>

    <template v-if="returnFor">
      <div class="bmodal-scrim" @click="returnFor = null" />
      <div class="bmodal" role="dialog" aria-modal="true" :aria-labelledby="`${uid}-rt`" @keydown.esc="returnFor = null">
        <h2 :id="`${uid}-rt`">Trả lại việc</h2>
        <div class="bmodal-body">
          <p>Việc sẽ về cột Đang làm. Nhập lý do để người làm biết cần sửa gì.</p>
          <label class="bfield"><span class="blabel">Lý do</span><textarea v-model="returnReason" rows="3" required /></label>
        </div>
        <div class="bmodal-foot">
          <button type="button" class="bbtn" @click="returnFor = null">Hủy</button>
          <button type="button" class="bbtn primary" :disabled="busy" @click="confirmReturn">Trả lại</button>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.title { margin: 0 0 var(--space-8); font-size: var(--font-size-18); color: var(--color-text-strong); }
.pills { display: flex; flex-wrap: wrap; gap: var(--space-6); margin-bottom: var(--space-12); }
.desc { color: var(--color-text-body); white-space: pre-line; }
.dsec { border-top: 1px solid var(--color-border-subtle); padding: var(--space-12) 0; }
.dsec h3 { margin: 0 0 var(--space-8); font-size: var(--font-size-13); text-transform: uppercase; color: var(--color-text-subtle); display: flex; align-items: center; gap: var(--space-8); }
.row { display: flex; flex-wrap: wrap; gap: var(--space-8); align-items: flex-end; margin-top: var(--space-6); }
.grow { flex: 1 1 200px; }
.muted { color: var(--color-text-muted); font-size: var(--font-size-12); }
.kv { display: grid; grid-template-columns: minmax(90px, 30%) minmax(0, 1fr); gap: var(--space-4) var(--space-8); margin: 0; font-size: var(--font-size-13); }
.kv dt { color: var(--color-text-muted); }
.kv dd { margin: 0; overflow-wrap: anywhere; }
.plain { list-style: none; margin: 0 0 var(--space-8); padding: 0; display: flex; flex-direction: column; gap: var(--space-6); }
.cmt p { margin: var(--space-2) 0; white-space: pre-line; }
@media (max-width: 768px) {
  .row .bbtn { min-height: 44px; }
}
</style>
