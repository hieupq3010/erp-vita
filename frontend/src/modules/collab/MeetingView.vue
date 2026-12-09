<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { checkConflicts, createMeeting, finalizeMinutes, getMeeting, listMeetings, simulateFinalize } from './api'
import { agendaMinutes, conflictText, nextActionId, pendingActionIds, validActionItem } from './logic'
import type { ActionItem, Conflict, MeetingDetail, MeetingRole, MeetingSummary } from './types'

type Tab = 'agenda' | 'minutes' | 'follow'
const TABS: readonly { id: Tab; label: string }[] = [{ id: 'agenda', label: 'Chương trình' }, { id: 'minutes', label: 'Biên bản' }, { id: 'follow', label: 'Theo dõi kết luận' }]
const ROLE_LABEL: Readonly<Record<MeetingRole, string>> = { CHAIR: 'Chủ trì', SECRETARY: 'Thư ký', PRESENTER: 'Báo cáo', ATTENDEE: 'Tham dự' }
const ROLES = Object.keys(ROLE_LABEL) as MeetingRole[]
const STATUS_LABEL = { DRAFT: 'Nháp', FINAL: 'Đã chốt', CANCELLED: 'Đã hủy' } as const

const meetings = ref<MeetingSummary[]>([])
const detail = ref<MeetingDetail | null>(null)
const tab = ref<Tab>('agenda')
const minutes = ref('')
const actions = ref<ActionItem[]>([])
const loading = ref(true)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const today = new Date().toISOString().slice(0, 10)

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_collab', 'write'))
const canCreate = computed(() => session.data !== null && can(session.data, 'mod_collab', 'create'))
const total = computed(() => agendaMinutes(detail.value?.agenda ?? []))
const pending = computed(() => pendingActionIds(actions.value, detail.value?.created ?? {}))
const editable = computed(() => canWrite.value && detail.value !== null && detail.value.status !== 'CANCELLED')
const TASK_LABEL: Record<string, string> = { Open: 'Mới giao', Working: 'Đang làm', 'Pending Review': 'Chờ duyệt kết quả', Completed: 'Đã hoàn thành', Cancelled: 'Đã hủy' }
const follow = computed(() =>
  actions.value.map((a) => {
    const st = detail.value?.task_status?.[a.id] ?? ''
    return { ...a, late: detail.value?.overdue.includes(a.id) ?? false, task: detail.value?.created[a.id] ?? '', done: st === 'Completed', stLabel: TASK_LABEL[st] ?? '' }
  }),
)
const lateCount = computed(() => follow.value.filter((f) => f.late).length)

function fail(e: unknown, fallback: string): void {
  if (isForbidden(e) && meetings.value.length === 0) forbidden.value = 'ERR_PERMISSION_DENIED'
  else toastError(isForbidden(e) ? 'Bạn không có quyền với cuộc họp này.' : describeError(e, fallback))
}

async function load(): Promise<void> {
  loading.value = true
  try {
    meetings.value = await listMeetings()
    const first = meetings.value[0]
    if (first && detail.value === null) await open(first.name)
  } catch (e) {
    fail(e, 'Không tải được danh sách cuộc họp.')
  } finally {
    loading.value = false
  }
}

async function open(name: string): Promise<void> {
  try {
    const d = await getMeeting(name)
    detail.value = d
    minutes.value = d.minutes
    actions.value = d.action_items.map((a) => ({ ...a }))
  } catch (e) {
    fail(e, 'Không mở được cuộc họp.')
  }
}

const addAction = (): void => void (actions.value = [...actions.value, { id: nextActionId(actions.value), text: '', assignee: '', due: null }])

async function finalize(): Promise<void> {
  const d = detail.value
  if (!d) return
  busy.value = true
  try {
    const items = actions.value.filter(validActionItem)
    const sim = await simulateFinalize(d.name, minutes.value, items)
    const res = await finalizeMinutes(d.name, minutes.value, items)
    toastOk(`Đã chốt biên bản. Sinh mới ${sim.would_create.length - res.pending.length} việc.`)
    await open(d.name)
    await load()
  } catch (e) {
    fail(e, 'Không chốt được biên bản.')
  } finally {
    busy.value = false
  }
}

// ---- Tạo cuộc họp
const createOpen = ref(false)
const form = ref({ title: '', start: '', end: '', room: '' })
const people = ref<{ user: string; role: MeetingRole }[]>([{ user: '', role: 'ATTENDEE' }])
const agenda = ref<{ title: string; presenter: string; minutes: number }[]>([{ title: '', presenter: '', minutes: 15 }])
const conflicts = ref<Conflict[]>([])
const invited = (): Record<string, MeetingRole> => Object.fromEntries(people.value.filter((p) => p.user.trim() !== '').map((p) => [p.user.trim(), p.role]))
async function checkBusy(): Promise<void> {
  if (form.value.start === '' || form.value.end === '') return
  try {
    conflicts.value = await checkConflicts(form.value.start, form.value.end, Object.keys(invited()), form.value.room)
  } catch (e) {
    fail(e, 'Không kiểm tra được lịch bận.')
  }
}
async function create(): Promise<void> {
  if (form.value.title.trim() === '' || form.value.start === '' || form.value.end === '') return void toastError('Nhập tiêu đề, giờ bắt đầu và kết thúc.')
  busy.value = true
  try {
    const r = await createMeeting({
      title: form.value.title.trim(), startsAt: form.value.start, endsAt: form.value.end, room: form.value.room, participants: invited(),
      agenda: agenda.value.filter((a) => a.title.trim() !== '').map((a) => ({ ...a, conclusion: '' })),
    })
    toastOk('Đã tạo cuộc họp.')
    createOpen.value = false
    form.value = { title: '', start: '', end: '', room: '' }
    people.value = [{ user: '', role: 'ATTENDEE' }]
    agenda.value = [{ title: '', presenter: '', minutes: 15 }]
    conflicts.value = []
    detail.value = null
    await load()
    await open(r.name)
  } catch (e) {
    fail(e, 'Không tạo được cuộc họp.')
  } finally {
    busy.value = false
  }
}
onMounted(() => void load())
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="meetings">
    <BasePageHeader eyebrow="Công việc" title="Cuộc họp" subtitle="Lịch họp, biên bản và theo dõi kết luận">
      <template #actions><button v-if="canCreate" type="button" class="bbtn primary" @click="createOpen = true">Tạo cuộc họp</button></template>
    </BasePageHeader>

    <div v-if="loading && meetings.length === 0" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 40px; margin-bottom: 8px" /></div>
    <div v-else-if="meetings.length === 0" class="bempty"><strong>Chưa có cuộc họp</strong>Tạo cuộc họp để lên chương trình và ghi biên bản.</div>
    <div v-else class="mt-cols">
      <nav aria-label="Danh sách cuộc họp" class="mt-list">
        <button v-for="m in meetings" :key="m.name" type="button" class="mt-row" :aria-current="detail?.name === m.name" @click="open(m.name)">
          <strong>{{ m.title }}</strong>
          <span class="sub">{{ m.starts_at.slice(0, 16) }}</span>
          <BaseStatusPill :label="STATUS_LABEL[m.status]" :tone="m.status === 'FINAL' ? 'success' : m.status === 'CANCELLED' ? 'danger' : 'neutral'" />
        </button>
      </nav>

      <article v-if="detail" class="mt-detail" data-testid="meeting-detail">
        <h2>{{ detail.title }}</h2>
        <p class="sub">{{ detail.starts_at.slice(0, 16) }} – {{ detail.ends_at.slice(11, 16) }} · {{ detail.room || 'Chưa đặt phòng' }} · Chủ trì {{ detail.organizer }} · {{ total }} phút</p>
        <ul class="mt-people">
          <li v-for="(role, u) in detail.participants" :key="u"><strong>{{ u }}</strong> <span class="sub">{{ ROLE_LABEL[role] }}</span></li>
        </ul>

        <div class="btabs" role="tablist" aria-label="Nội dung cuộc họp">
          <button v-for="t in TABS" :key="t.id" type="button" role="tab" class="btab" :aria-selected="tab === t.id" @click="tab = t.id">{{ t.label }}<template v-if="t.id === 'follow' && lateCount > 0"> ({{ lateCount }} quá hạn)</template></button>
        </div>

        <section v-if="tab === 'agenda'" role="tabpanel">
          <p v-if="detail.agenda.length === 0" class="sub">Chưa có mục chương trình.</p>
          <ol class="mt-agenda">
            <li v-for="(a, i) in detail.agenda" :key="i"><strong>{{ a.title }}</strong><span class="sub">{{ a.presenter }} · {{ a.minutes }} phút</span><span v-if="a.conclusion">{{ a.conclusion }}</span></li>
          </ol>
        </section>

        <section v-else-if="tab === 'minutes'" role="tabpanel">
          <div class="bfield"><label for="mt-min">Nội dung biên bản</label><textarea id="mt-min" v-model="minutes" rows="6" :readonly="!editable" /></div>
          <div v-if="editable" class="mt-actions"><button type="button" class="bbtn primary" :disabled="busy" @click="finalize">Chốt biên bản và giao việc</button></div>
        </section>

        <section v-else role="tabpanel">
          <ul class="mt-follow" data-testid="follow">
            <li v-for="f in follow" :key="f.id" :class="{ late: f.late }">
              <span class="f-text">{{ f.text || 'Chưa có nội dung' }}</span>
              <span class="sub">{{ f.assignee }}<template v-if="f.due"> · hạn {{ f.due }}</template></span>
              <BaseStatusPill :label="f.done ? 'Đã hoàn thành' : f.late ? 'Quá hạn' : f.task ? `Việc ${f.task}${f.stLabel ? ` · ${f.stLabel}` : ''}` : 'Chưa sinh việc'" :tone="f.done ? 'success' : f.late ? 'danger' : f.task ? 'info' : 'neutral'" />
              <span v-if="editable && !f.task" class="f-edit">
                <input v-model="actions[follow.indexOf(f)]!.text" aria-label="Nội dung kết luận" />
                <input v-model="actions[follow.indexOf(f)]!.assignee" aria-label="Người thực hiện" />
                <input v-model="actions[follow.indexOf(f)]!.due" type="date" :min="today" aria-label="Hạn" />
              </span>
            </li>
          </ul>
          <p v-if="follow.length === 0" class="sub">Chưa có kết luận nào.</p>
          <p v-if="pending.length > 0" class="bnote">{{ pending.length }} kết luận chưa có việc đi kèm; chốt biên bản để sinh việc.</p>
          <div v-if="editable" class="mt-actions"><button type="button" class="bbtn" @click="addAction">Thêm kết luận</button><button type="button" class="bbtn primary" :disabled="busy" @click="finalize">Chốt biên bản và giao việc</button></div>
        </section>
      </article>
    </div>

    <BaseSlideOverDrawer :open="createOpen" title="Tạo cuộc họp" @close="createOpen = false">
      <div class="bform">
        <div class="bfield full"><label for="cm-t">Tiêu đề</label><input id="cm-t" v-model="form.title" autocomplete="off" /></div>
        <div class="bfield"><label for="cm-s">Bắt đầu</label><input id="cm-s" v-model="form.start" type="datetime-local" @change="checkBusy" /></div>
        <div class="bfield"><label for="cm-e">Kết thúc</label><input id="cm-e" v-model="form.end" type="datetime-local" @change="checkBusy" /></div>
        <div class="bfield full"><label for="cm-r">Phòng họp</label><input id="cm-r" v-model="form.room" autocomplete="off" @change="checkBusy" /></div>
      </div>
      <h3 class="dr-h">Người mời và vai trò</h3>
      <div v-for="(p, i) in people" :key="i" class="dr-row">
        <input v-model="p.user" :aria-label="`Email người mời ${i + 1}`" placeholder="email@vita.local" autocomplete="off" @change="checkBusy" />
        <select v-model="p.role" :aria-label="`Vai trò người mời ${i + 1}`"><option v-for="r in ROLES" :key="r" :value="r">{{ ROLE_LABEL[r] }}</option></select>
      </div>
      <button type="button" class="bbtn" @click="people.push({ user: '', role: 'ATTENDEE' })">Thêm người mời</button>
      <h3 class="dr-h">Chương trình họp</h3>
      <div v-for="(a, i) in agenda" :key="i" class="dr-row agenda">
        <input v-model="a.title" :aria-label="`Nội dung mục ${i + 1}`" placeholder="Nội dung" autocomplete="off" />
        <input v-model="a.presenter" :aria-label="`Người trình bày mục ${i + 1}`" placeholder="Người trình bày" autocomplete="off" />
        <input v-model.number="a.minutes" type="number" min="1" :aria-label="`Thời lượng mục ${i + 1}`" />
      </div>
      <button type="button" class="bbtn" @click="agenda.push({ title: '', presenter: '', minutes: 15 })">Thêm mục chương trình</button>
      <ul v-if="conflicts.length > 0" class="bnote warn" role="alert"><li v-for="(c, i) in conflicts" :key="i">{{ conflictText(c) }}</li></ul>
      <template #footer><button type="button" class="bbtn" @click="createOpen = false">Hủy</button><button type="button" class="bbtn primary" :disabled="busy" @click="create">Tạo cuộc họp</button></template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.sub { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.mt-cols { display: grid; grid-template-columns: minmax(240px, 320px) minmax(0, 1fr); gap: var(--space-16); }
.mt-list { display: flex; flex-direction: column; gap: var(--space-4); }
.mt-row { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); text-align: left; padding: var(--space-8) var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--color-surface-page); font: inherit; cursor: pointer; }
.mt-row[aria-current='true'] { border-color: var(--color-brand-primary-strong); background: var(--color-brand-primary-tint10); }
.mt-detail { display: flex; flex-direction: column; gap: var(--space-8); min-width: 0; }
.mt-detail h2 { margin: 0; font-size: var(--font-size-20); color: var(--color-text-strong); }
.mt-people { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--space-4) var(--space-16); font-size: var(--font-size-13); }
.mt-agenda { display: grid; gap: var(--space-8); padding-left: var(--space-16); margin: 0; }
.mt-agenda li { display: flex; flex-direction: column; gap: var(--space-2); }
.mt-follow { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.mt-follow li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--space-4) var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-8) var(--space-12); }
.mt-follow li.late { border-color: var(--color-semantic-danger-text); background: var(--v-danger-bg); }
.mt-follow li.late .f-text { color: var(--color-semantic-danger-text); font-weight: var(--font-weight-medium); }
.f-edit { grid-column: 1 / -1; display: flex; gap: var(--space-8); flex-wrap: wrap; }
.mt-actions { display: flex; gap: var(--space-8); margin-top: var(--space-8); flex-wrap: wrap; }
.dr-h { font-size: var(--font-size-13); margin: var(--space-16) 0 var(--space-8); }
.dr-row { display: grid; grid-template-columns: minmax(0, 1fr) 120px; gap: var(--space-8); margin-bottom: var(--space-8); }
.dr-row.agenda { grid-template-columns: minmax(0, 2fr) minmax(0, 1.2fr) 72px; }
@media (max-width: 768px) {
  .mt-cols { grid-template-columns: minmax(0, 1fr); }
  .dr-row, .dr-row.agenda { grid-template-columns: minmax(0, 1fr); }
}
</style>
