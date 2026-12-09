<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { moveItem } from './api'
import { decideExtension, requestExtension, ITEM_STATUS_LABEL } from './portfolio'
import { cancelTask, fetchTask, RECURRENCE_LABEL, ROLE_LABEL, setDue, toggleCheck, type TaskAction, type TaskDetail } from './tasks'

const route = useRoute()
const name = computed(() => String(route.params.name ?? ''))
const task = ref<TaskDetail | null>(null)
const loading = ref(true)
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)

type Panel = '' | 'return' | 'due' | 'extend' | 'cancel'
const panel = ref<Panel>('')
const reason = ref('')
const newDue = ref('')
const confirmCancel = ref(false)

const TONE: Record<string, 'neutral' | 'info' | 'warning' | 'success' | 'danger'> = { Open: 'neutral', Working: 'info', 'Pending Review': 'warning', Completed: 'success', Cancelled: 'danger' }
const has = (id: string): TaskAction | undefined => task.value?.actions.find((a) => a.id === id)
const moves = computed(() => (task.value?.actions ?? []).filter((a) => a.target !== '' && !a.needs_reason))
const checklistDone = computed(() => task.value?.checklist.filter((c) => c.done).length ?? 0)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    task.value = await fetchTask(name.value)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được việc.')
  } finally {
    loading.value = false
  }
}
onMounted(() => void load())
watch(name, () => void load())

async function run(fn: () => Promise<unknown>, ok: string): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    panel.value = ''
    reason.value = ''
    newDue.value = ''
    await load()
  } catch (e) {
    toastError(describeError(e, 'Thao tác không thành công.'))
  } finally {
    busy.value = false
  }
}
const doMove = (a: TaskAction): Promise<void> => run(() => moveItem(name.value, a.target as Exclude<TaskAction['target'], ''>), `${a.label}: xong.`)
const doReturn = (): Promise<void> => {
  const a = has('return')
  if (a === undefined || reason.value.trim() === '') return Promise.resolve(void toastError('Nhập lý do trả lại.'))
  return run(() => moveItem(name.value, a.target as Exclude<TaskAction['target'], ''>, reason.value.trim()), 'Đã trả lại việc.')
}
const doDue = (): Promise<void> => (newDue.value === '' ? Promise.resolve(void toastError('Chọn hạn mới.')) : run(() => setDue(name.value, newDue.value), 'Đã đổi hạn.'))
const doExtend = (): Promise<void> =>
  newDue.value === '' || reason.value.trim() === '' ? Promise.resolve(void toastError('Chọn hạn mới và nhập lý do.')) : run(() => requestExtension(name.value, newDue.value, reason.value.trim()), 'Đã gửi đề nghị lùi hạn.')
const doCancel = (): Promise<void> => run(async () => { confirmCancel.value = false; await cancelTask(name.value, reason.value) }, 'Đã hủy việc.')
const doCheck = (i: number, done: boolean): Promise<void> => run(() => toggleCheck(name.value, i, done), 'Đã cập nhật checklist.')
function openCancel(): void {
  if (reason.value.trim() === '') return void toastError('Nhập lý do hủy.')
  confirmCancel.value = true
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="task-detail">
    <BasePageHeader eyebrow="Công việc" :title="task?.title ?? 'Chi tiết việc'" :subtitle="task?.project_title ?? 'Việc cá nhân, không thuộc dự án'">
      <template #actions>
        <router-link class="bbtn" to="/vita/projects/list">Danh sách việc</router-link>
        <router-link class="bbtn" to="/vita/projects/board">Bảng Kanban</router-link>
      </template>
    </BasePageHeader>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading && task === null" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 40px; margin-bottom: 8px" /></div>

    <template v-else-if="task">
      <div class="td-top">
        <BaseStatusPill :label="ITEM_STATUS_LABEL[task.status] ?? task.status" :tone="TONE[task.status] ?? 'neutral'" />
        <BaseStatusPill v-if="task.overdue" label="Quá hạn" tone="danger" />
        <span class="sub">Vai trò của bạn: {{ ROLE_LABEL[task.role] }}</span>
        <span v-if="task.recurrence !== 'NONE'" class="sub">· {{ RECURRENCE_LABEL[task.recurrence] }}<template v-if="task.recur_until"> đến {{ task.recur_until }}</template></span>
      </div>

      <p v-if="task.return_reason && task.status !== 'Completed'" class="bnote warn" role="note">Lý do trả lại/hủy: {{ task.return_reason }}</p>
      <p v-if="task.deadline_request" class="bnote" role="note">
        {{ task.deadline_request.by }} xin lùi hạn đến {{ task.deadline_request.new_due }}: {{ task.deadline_request.reason }}
      </p>

      <div class="td-grid">
        <section aria-labelledby="td-info">
          <h2 id="td-info">Thông tin</h2>
          <dl class="td-dl">
            <div><dt>Người giao</dt><dd>{{ task.assigned_by }}</dd></div>
            <div><dt>Người thực hiện</dt><dd>{{ task.assignee || 'Chưa giao' }}</dd></div>
            <div><dt>Phối hợp</dt><dd>{{ task.co_workers.length > 0 ? task.co_workers.join(', ') : '—' }}</dd></div>
            <div><dt>Theo dõi</dt><dd>{{ task.watchers.length > 0 ? task.watchers.join(', ') : '—' }}</dd></div>
            <div><dt>Bắt đầu</dt><dd>{{ task.start_date ?? '—' }}</dd></div>
            <div><dt>Hạn</dt><dd :class="{ late: task.overdue }">{{ task.due_date ?? '—' }}</dd></div>
            <div><dt>Duyệt kết quả</dt><dd>{{ task.require_review ? 'Cần người giao duyệt' : 'Không cần' }}</dd></div>
            <div v-if="task.link"><dt>Nguồn</dt><dd>{{ task.link.doctype }} {{ task.link.name }}</dd></div>
            <div v-if="task.parent_item"><dt>Việc cha</dt><dd><router-link :to="`/vita/projects/task/${task.parent_item}`">{{ task.parent_item }}</router-link></dd></div>
          </dl>
          <p v-if="task.description" class="td-desc">{{ task.description }}</p>
        </section>

        <section aria-labelledby="td-act">
          <h2 id="td-act">Thao tác</h2>
          <p v-if="task.actions.length === 0" class="sub">Bạn chỉ xem được việc này ở trạng thái hiện tại.</p>
          <div class="td-actions">
            <button v-for="a in moves" :key="a.id" type="button" class="bbtn" :class="{ primary: a.id === 'approve' || a.id === 'finish' }" :disabled="busy" @click="doMove(a)">{{ a.label }}</button>
            <button v-if="has('return')" type="button" class="bbtn" :disabled="busy" @click="panel = 'return'">{{ has('return')?.label }}</button>
            <button v-if="has('set_due')" type="button" class="bbtn" :disabled="busy" @click="panel = 'due'">{{ has('set_due')?.label }}</button>
            <button v-if="has('request_extension')" type="button" class="bbtn" :disabled="busy" @click="panel = 'extend'">{{ has('request_extension')?.label }}</button>
            <template v-if="has('decide_extension')">
              <button type="button" class="bbtn primary" :disabled="busy" @click="run(() => decideExtension(name, true), 'Đã duyệt lùi hạn.')">Duyệt lùi hạn</button>
              <button type="button" class="bbtn" :disabled="busy" @click="run(() => decideExtension(name, false), 'Đã từ chối lùi hạn.')">Từ chối lùi hạn</button>
            </template>
            <button v-if="has('cancel')" type="button" class="bbtn danger" :disabled="busy" @click="panel = 'cancel'">{{ has('cancel')?.label }}</button>
          </div>

          <form v-if="panel === 'return'" class="td-panel bform" @submit.prevent="doReturn">
            <div class="bfield full"><label for="td-r1">Lý do trả lại</label><textarea id="td-r1" v-model="reason" rows="2" required /></div>
            <div class="full"><button type="submit" class="bbtn primary" :disabled="busy">Trả lại</button> <button type="button" class="bbtn" @click="panel = ''">Đóng</button></div>
          </form>
          <form v-if="panel === 'due'" class="td-panel bform" @submit.prevent="doDue">
            <div class="bfield"><label for="td-d1">Hạn mới</label><input id="td-d1" v-model="newDue" type="date" required /></div>
            <div class="full"><button type="submit" class="bbtn primary" :disabled="busy">Lưu hạn</button> <button type="button" class="bbtn" @click="panel = ''">Đóng</button></div>
          </form>
          <form v-if="panel === 'extend'" class="td-panel bform" @submit.prevent="doExtend">
            <div class="bfield"><label for="td-d2">Hạn đề nghị</label><input id="td-d2" v-model="newDue" type="date" required /></div>
            <div class="bfield full"><label for="td-r2">Lý do</label><textarea id="td-r2" v-model="reason" rows="2" required /></div>
            <div class="full"><button type="submit" class="bbtn primary" :disabled="busy">Gửi đề nghị</button> <button type="button" class="bbtn" @click="panel = ''">Đóng</button></div>
          </form>
          <form v-if="panel === 'cancel'" class="td-panel bform" @submit.prevent="openCancel">
            <div class="bfield full"><label for="td-r3">Lý do hủy việc</label><textarea id="td-r3" v-model="reason" rows="2" required /></div>
            <div class="full"><button type="submit" class="bbtn danger" :disabled="busy">Hủy việc</button> <button type="button" class="bbtn" @click="panel = ''">Đóng</button></div>
          </form>
        </section>
      </div>

      <section v-if="task.checklist.length > 0" aria-labelledby="td-cl">
        <h2 id="td-cl">Checklist ({{ checklistDone }}/{{ task.checklist.length }})</h2>
        <ul class="td-cl">
          <li v-for="(c, i) in task.checklist" :key="i">
            <label class="bcheck"><input type="checkbox" :checked="c.done" :disabled="busy || !has('checklist')" @change="doCheck(i, ($event.target as HTMLInputElement).checked)" /> <span :class="{ done: c.done }">{{ c.text }}</span></label>
          </li>
        </ul>
      </section>

      <section v-if="task.children.length > 0" aria-labelledby="td-kids">
        <h2 id="td-kids">Việc con</h2>
        <ul class="td-kids">
          <li v-for="k in task.children" :key="k.name">
            <router-link :to="`/vita/projects/task/${k.name}`">{{ k.title }}</router-link>
            <BaseStatusPill :label="ITEM_STATUS_LABEL[k.status] ?? k.status" :tone="TONE[k.status] ?? 'neutral'" />
            <span class="sub">{{ k.assignee ?? 'Chưa giao' }} · {{ k.due_date ?? 'Không hạn' }}</span>
          </li>
        </ul>
      </section>
    </template>

    <BaseConfirmModal :open="confirmCancel" title="Hủy việc này?" message="Việc đã hủy không làm tiếp được và không sinh kỳ lặp mới. Người thực hiện sẽ thấy lý do." confirm-label="Hủy việc" danger :busy="busy" @confirm="doCancel" @cancel="confirmCancel = false" />
  </div>
</template>

<style scoped>
.sub { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.td-top { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8) var(--space-12); margin-bottom: var(--space-12); }
.td-grid { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: var(--space-24); margin-bottom: var(--space-16); }
h2 { font-size: var(--font-size-15); margin: 0 0 var(--space-8); }
.td-dl { margin: 0; display: grid; gap: var(--space-6); }
.td-dl div { display: grid; grid-template-columns: 130px minmax(0, 1fr); gap: var(--space-8); }
.td-dl dt { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.td-dl dd { margin: 0; overflow-wrap: anywhere; }
.td-dl dd.late { color: var(--color-semantic-danger-text); font-weight: var(--font-weight-medium); }
.td-desc { white-space: pre-wrap; margin: var(--space-12) 0 0; padding: var(--space-8) var(--space-12); background: var(--color-surface-muted); border-radius: var(--radius-card); }
.td-actions { display: flex; flex-wrap: wrap; gap: var(--space-8); }
.td-panel { margin-top: var(--space-12); }
.td-cl, .td-kids { list-style: none; margin: 0 0 var(--space-16); padding: 0; display: grid; gap: var(--space-6); }
.td-cl .done { text-decoration: line-through; color: var(--color-text-subtle); }
.td-kids li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); }
@media (max-width: 768px) {
  .td-grid { grid-template-columns: minmax(0, 1fr); }
  .td-dl div { grid-template-columns: 1fr; gap: 0; }
}
</style>
