<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { checkConflicts, createEvent, freeBusy, getEvent, listEvents, myReminders, rsvp } from './api'
import {
  addDays, busyBars, eventsOnDay, filterEvents, isoDate, KIND_LABEL, monthGrid, parseDay, periodLabel, placeDay, rangeFor, shiftAnchor, weekDays,
  type CalendarMode, type KindFilter,
} from './calendarGrid'
import { conflictText, eventTitle, timeRange } from './logic'
import type { CalendarEvent, Conflict, EventDetail, EventReminder, RsvpAnswer } from './types'

const MODES: readonly { id: CalendarMode; label: string }[] = [{ id: 'month', label: 'Tháng' }, { id: 'week', label: 'Tuần' }, { id: 'day', label: 'Ngày' }]
const KINDS = Object.keys(KIND_LABEL) as KindFilter[]
const HOURS = Array.from({ length: 24 }, (_, h) => h)
const HOUR_PX = 48
const WEEKDAY = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']

const mode = ref<CalendarMode>('month')
const anchor = ref(new Date())
const kind = ref<KindFilter>('ALL')
const mineOnly = ref(false)
const events = ref<CalendarEvent[]>([])
const loading = ref(true)
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const todayIso = isoDate(new Date())

const canCreate = computed(() => session.data !== null && can(session.data, 'mod_collab', 'create'))
const shown = computed(() => filterEvents(events.value, kind.value, mineOnly.value))
const grid = computed(() => monthGrid(anchor.value))
const week = computed(() => weekDays(anchor.value))
const dayCols = computed(() => (mode.value === 'day' ? [anchor.value] : week.value))
const label = computed(() => periodLabel(mode.value, anchor.value))
const agenda = computed(() => dayCols.value.map((d) => ({ date: isoDate(d), rows: eventsOnDay(shown.value, isoDate(d)) })))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const r = rangeFor(mode.value, anchor.value)
    events.value = await listEvents(`${r.from}T00:00:00`, `${isoDate(addDays(parseDay(r.to), 1))}T00:00:00`)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được lịch.')
  } finally {
    loading.value = false
  }
}
// Nhắc trước giờ: hỏi máy chủ mỗi phút những sự kiện của tôi sắp diễn ra (remind_minutes).
const reminders = ref<EventReminder[]>([])
const dismissed = ref<Set<string>>(new Set())
const dueReminders = computed(() => reminders.value.filter((r) => !dismissed.value.has(`${r.id}@${r.start}`)))
async function pollReminders(): Promise<void> {
  try {
    reminders.value = await myReminders()
  } catch {
    reminders.value = []
  }
}
let timer: number | undefined
onMounted(() => {
  void load()
  void pollReminders()
  timer = window.setInterval(() => void pollReminders(), 60_000)
})
onBeforeUnmount(() => window.clearInterval(timer))
watch([mode, anchor], () => void load())
const go = (dir: -1 | 1): void => void (anchor.value = shiftAnchor(mode.value, anchor.value, dir))
const goToday = (): void => void (anchor.value = new Date())
const openDay = (d: Date): void => {
  anchor.value = d
  mode.value = 'day'
}
const chip = (e: CalendarEvent): string => `${e.start.slice(11, 16)} ${eventTitle(e)}`

// ---- Chi tiết sự kiện + trả lời lời mời (RSVP)
const RSVP_CHOICES: readonly { id: RsvpAnswer; label: string }[] = [
  { id: 'YES', label: 'Tham dự' },
  { id: 'MAYBE', label: 'Có thể' },
  { id: 'NO', label: 'Không tham dự' },
]
const RSVP_LABEL: Readonly<Record<string, string>> = { YES: 'Tham dự', MAYBE: 'Có thể', NO: 'Không tham dự', '': 'Chưa trả lời' }
const detail = ref<EventDetail | null>(null)
const detailBusy = ref(false)
async function openEvent(e: CalendarEvent): Promise<void> {
  if (e.busy_only) return
  try {
    detail.value = await getEvent(e.id)
  } catch (err) {
    toastError(describeError(err, 'Không mở được sự kiện.'))
  }
}
async function answer(a: RsvpAnswer): Promise<void> {
  const d = detail.value
  if (d === null || detailBusy.value) return
  detailBusy.value = true
  try {
    await rsvp(d.name, a)
    toastOk(`Đã trả lời: ${RSVP_LABEL[a]}.`)
    detail.value = await getEvent(d.name)
  } catch (err) {
    toastError(describeError(err, 'Không gửi được trả lời.'))
  } finally {
    detailBusy.value = false
  }
}

// ---- Tạo sự kiện
const open = ref(false)
const busy = ref(false)
const blankForm = () => ({ title: '', start: '', end: '', visibility: 'PUBLIC' as 'PRIVATE' | 'PUBLIC', attendees: '', room: '', kind: 'MEETING', recurrence: 'NONE', recurUntil: '', remind: 15 })
const RECUR_LABEL: Readonly<Record<string, string>> = { NONE: 'Không lặp', DAILY: 'Hằng ngày', WEEKLY: 'Hằng tuần', MONTHLY: 'Hằng tháng' }
const REMIND_CHOICES = [0, 5, 10, 15, 30, 60, 1440]
const remindLabel = (m: number): string => (m === 0 ? 'Không nhắc' : m === 1440 ? 'Trước 1 ngày' : m >= 60 ? `Trước ${m / 60} giờ` : `Trước ${m} phút`)
const form = ref(blankForm())
const conflicts = ref<Conflict[]>([])
const attendeeList = (): string[] => form.value.attendees.split(',').map((s) => s.trim()).filter((s) => s !== '')
// Dải rảnh/bận của người tham dự trong ngày bắt đầu (07:00-19:00).
const FB_FROM = 7
const FB_TO = 19
const bars = ref<{ user: string; rows: { left: number; width: number }[] }[]>([])
async function loadFreeBusy(): Promise<void> {
  const users = attendeeList()
  if (form.value.start === '' || users.length === 0) {
    bars.value = []
    return
  }
  const day = form.value.start.slice(0, 10)
  try {
    const r = await freeBusy(users, `${day}T00:00:00`, `${isoDate(addDays(parseDay(day), 1))}T00:00:00`)
    bars.value = users.map((u) => ({ user: u, rows: busyBars(r[u] ?? [], day, FB_FROM, FB_TO) }))
  } catch {
    bars.value = []
  }
}
async function checkForm(): Promise<void> {
  void loadFreeBusy()
  if (form.value.start === '' || form.value.end === '') return
  try {
    conflicts.value = await checkConflicts(form.value.start, form.value.end, attendeeList(), form.value.room)
  } catch (e) {
    toastError(describeError(e, 'Không kiểm tra được trùng lịch.'))
  }
}
async function save(force: boolean): Promise<void> {
  if (form.value.title.trim() === '' || form.value.start === '' || form.value.end === '') return void toastError('Nhập tiêu đề, giờ bắt đầu và kết thúc.')
  busy.value = true
  try {
    const f = form.value
    const r = await createEvent(f.title.trim(), f.start, f.end, { visibility: f.visibility, attendees: attendeeList(), room: f.room, force, kind: f.kind, recurrence: f.recurrence, recurUntil: f.recurUntil, remindMinutes: f.remind })
    conflicts.value = r.conflicts
    if (r.created) {
      toastOk('Đã tạo sự kiện.')
      open.value = false
      form.value = blankForm()
      bars.value = []
      void pollReminders()
      await load()
    }
  } catch (e) {
    toastError(describeError(e, 'Không tạo được sự kiện.'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="calendar">
    <BasePageHeader eyebrow="Công việc" title="Lịch dùng chung" subtitle="Họp, lịch bận và nhắc việc của phòng ban, công ty">
      <template #actions>
        <router-link v-if="canCreate" class="bbtn" to="/vita/calendar/new" data-testid="cal-new-meeting">Tạo cuộc họp</router-link>
        <button v-if="canCreate" type="button" class="bbtn primary" @click="open = true">Tạo sự kiện</button>
      </template>
    </BasePageHeader>

    <div v-if="dueReminders.length > 0" class="bnote warn rem" role="status" data-testid="reminders">
      <p v-for="r in dueReminders" :key="`${r.id}@${r.start}`">
        <strong>{{ r.title }}</strong> bắt đầu lúc {{ r.start.slice(11, 16) }} (còn {{ r.minutes_left }} phút)<template v-if="r.room"> tại {{ r.room }}</template>.
        <button type="button" class="bbtn" @click="dismissed = new Set([...dismissed, `${r.id}@${r.start}`])">Đã biết</button>
      </p>
    </div>
    <div class="cal-bar">
      <div class="cal-nav">
        <button type="button" class="bbtn" aria-label="Kỳ trước" @click="go(-1)">‹</button>
        <button type="button" class="bbtn" @click="goToday">Hôm nay</button>
        <button type="button" class="bbtn" aria-label="Kỳ sau" @click="go(1)">›</button>
        <strong class="cal-label" aria-live="polite">{{ label }}</strong>
      </div>
      <div class="btabs cal-modes" role="tablist" aria-label="Chế độ xem">
        <button v-for="m in MODES" :key="m.id" type="button" role="tab" class="btab" :aria-selected="mode === m.id" @click="mode = m.id">{{ m.label }}</button>
      </div>
    </div>
    <div class="cal-filters">
      <label class="bfield"><span class="visually-hidden">Loại sự kiện</span>
        <select v-model="kind" aria-label="Loại sự kiện"><option v-for="k in KINDS" :key="k" :value="k">{{ KIND_LABEL[k] }}</option></select>
      </label>
      <label class="bcheck"><input v-model="mineOnly" type="checkbox" /> Chỉ của tôi</label>
    </div>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading && events.length === 0" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 40px; margin-bottom: 8px" /></div>

    <template v-else>
      <!-- Tháng -->
      <div v-if="mode === 'month'" class="cal-month" data-testid="cal-month">
        <div v-for="w in WEEKDAY" :key="w" class="cal-wd" aria-hidden="true">{{ w }}</div>
        <template v-for="row in grid" :key="isoDate(row[0] ?? anchor)">
          <div v-for="d in row" :key="isoDate(d)" class="cal-cell" :class="{ out: d.getMonth() !== anchor.getMonth(), today: isoDate(d) === todayIso }">
            <button type="button" class="cal-num" :aria-label="`Xem ngày ${isoDate(d)}`" @click="openDay(d)">{{ d.getDate() }}</button>
            <ul>
              <li v-for="e in eventsOnDay(shown, isoDate(d)).slice(0, 3)" :key="e.id" :class="`k-${(e.kind ?? 'MEETING').toLowerCase()}`">
                <button type="button" class="ev-open" :title="`${timeRange(e)} ${eventTitle(e)}`" :disabled="e.busy_only" :data-testid="`ev-${e.id}`" @click="openEvent(e)">{{ chip(e) }}</button>
              </li>
              <li v-if="eventsOnDay(shown, isoDate(d)).length > 3" class="more">+{{ eventsOnDay(shown, isoDate(d)).length - 3 }} nữa</li>
            </ul>
          </div>
        </template>
      </div>

      <!-- Tuần / Ngày -->
      <div v-else class="cal-time" data-testid="cal-time">
        <div class="cal-scroll" tabindex="0" role="region" aria-label="Lịch theo giờ">
          <div class="cal-head" :style="{ '--cols': dayCols.length }">
            <span />
            <button v-for="d in dayCols" :key="isoDate(d)" type="button" class="cal-dh" :class="{ today: isoDate(d) === todayIso }" @click="openDay(d)">{{ WEEKDAY[(d.getDay() + 6) % 7] }} {{ d.getDate() }}</button>
          </div>
          <div class="cal-body" :style="{ '--cols': dayCols.length, '--hpx': `${HOUR_PX}px` }">
            <div class="cal-hours"><span v-for="h in HOURS" :key="h">{{ String(h).padStart(2, '0') }}:00</span></div>
            <div v-for="d in dayCols" :key="isoDate(d)" class="cal-col">
              <i v-for="h in HOURS" :key="h" class="cal-line" :style="{ top: `${h * HOUR_PX}px` }" />
              <article
                v-for="p in placeDay(shown, isoDate(d))" :key="p.event.id" class="cal-ev" :class="`k-${(p.event.kind ?? 'MEETING').toLowerCase()}`"
                :style="{ top: `${(p.top * HOUR_PX) / 60}px`, height: `${(p.height * HOUR_PX) / 60}px`, left: `${(p.col * 100) / p.cols}%`, width: `${100 / p.cols}%` }"
              >
                <button type="button" class="ev-open col" :disabled="p.event.busy_only" :data-testid="`ev-${p.event.id}`" @click="openEvent(p.event)">
                  <strong>{{ eventTitle(p.event) }}</strong>
                  <span>{{ timeRange(p.event) }}<template v-if="p.event.room"> · {{ p.event.room }}</template></span>
                </button>
              </article>
            </div>
          </div>
        </div>
        <!-- Điện thoại: danh sách theo ngày -->
        <div class="cal-agenda">
          <section v-for="a in agenda" :key="a.date">
            <h3>{{ a.date }}</h3>
            <p v-if="a.rows.length === 0" class="sub">Không có sự kiện.</p>
            <ul><li v-for="e in a.rows" :key="e.id"><button type="button" class="ev-open" :disabled="e.busy_only" @click="openEvent(e)"><span class="t">{{ timeRange(e) }}</span> {{ eventTitle(e) }}<span v-if="e.room" class="sub"> · {{ e.room }}</span></button></li></ul>
          </section>
        </div>
      </div>
      <p v-if="shown.length === 0" class="bnote">Không có sự kiện nào trong khoảng này với bộ lọc hiện tại.</p>
    </template>

    <BaseSlideOverDrawer :open="detail !== null" :title="detail?.title ?? 'Sự kiện'" @close="detail = null">
      <div v-if="detail" data-testid="event-detail">
        <dl class="ev-dl">
          <dt>Thời gian</dt><dd>{{ detail.start.slice(0, 16) }} – {{ detail.end.slice(11, 16) }}</dd>
          <dt>Người tổ chức</dt><dd>{{ detail.organizer }}</dd>
          <dt v-if="detail.room">Phòng</dt><dd v-if="detail.room">{{ detail.room }}</dd>
        </dl>
        <section v-if="detail.can_rsvp" class="rsvp" aria-label="Trả lời lời mời">
          <h3>Bạn có tham dự không?</h3>
          <div class="rsvp-row" role="group" aria-label="Trả lời lời mời">
            <button v-for="c in RSVP_CHOICES" :key="c.id" type="button" class="bbtn" :class="{ primary: detail.my_answer === c.id }" :aria-pressed="detail.my_answer === c.id" :disabled="detailBusy" :data-testid="`rsvp-${c.id}`" @click="answer(c.id)">{{ c.label }}</button>
          </div>
        </section>
        <section v-if="detail.attendees.length > 0" aria-label="Người được mời">
          <h3>Người được mời</h3>
          <ul class="ev-att">
            <li v-for="a in detail.attendees" :key="a.user"><span>{{ a.user }}</span><span class="sub" :data-testid="`att-${a.user}`">{{ RSVP_LABEL[a.answer] }}</span></li>
          </ul>
        </section>
      </div>
      <template #footer><button type="button" class="bbtn" @click="detail = null">Đóng</button></template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="open" title="Tạo sự kiện" @close="open = false">
      <div class="bform">
        <div class="bfield full"><label for="ev-t">Tiêu đề</label><input id="ev-t" v-model="form.title" autocomplete="off" /></div>
        <div class="bfield"><label for="ev-s">Bắt đầu</label><input id="ev-s" v-model="form.start" type="datetime-local" @change="checkForm" /></div>
        <div class="bfield"><label for="ev-e">Kết thúc</label><input id="ev-e" v-model="form.end" type="datetime-local" @change="checkForm" /></div>
        <div class="bfield">
          <label for="ev-k">Loại</label>
          <select id="ev-k" v-model="form.kind"><option value="MEETING">Họp</option><option value="BUSY">Bận</option><option value="TASK">Việc/nhắc</option><option value="OTHER">Khác</option></select>
        </div>
        <div class="bfield">
          <label for="ev-v">Hiển thị</label>
          <select id="ev-v" v-model="form.visibility"><option value="PUBLIC">Công khai</option><option value="PRIVATE">Riêng tư</option></select>
        </div>
        <div class="bfield full"><label for="ev-a">Người tham dự (email, cách nhau bằng dấu phẩy)</label><input id="ev-a" v-model="form.attendees" autocomplete="off" @change="checkForm" /></div>
        <div class="bfield full"><label for="ev-r">Phòng</label><input id="ev-r" v-model="form.room" autocomplete="off" @change="checkForm" /></div>
        <div class="bfield">
          <label for="ev-rep">Lặp lại</label>
          <select id="ev-rep" v-model="form.recurrence"><option v-for="(l, k) in RECUR_LABEL" :key="k" :value="k">{{ l }}</option></select>
        </div>
        <div v-if="form.recurrence !== 'NONE'" class="bfield">
          <label for="ev-until">Lặp đến hết ngày</label>
          <input id="ev-until" v-model="form.recurUntil" type="date" :min="form.start.slice(0, 10)" />
        </div>
        <div class="bfield">
          <label for="ev-rm">Nhắc trước</label>
          <select id="ev-rm" v-model.number="form.remind"><option v-for="m in REMIND_CHOICES" :key="m" :value="m">{{ remindLabel(m) }}</option></select>
        </div>
      </div>
      <section v-if="bars.length > 0" class="fb" aria-label="Rảnh bận của người tham dự" data-testid="freebusy">
        <h3>Rảnh/bận {{ form.start.slice(0, 10) }} ({{ FB_FROM }}:00-{{ FB_TO }}:00)</h3>
        <div v-for="b in bars" :key="b.user" class="fb-row">
          <span class="fb-user">{{ b.user }}</span>
          <span class="fb-track" role="img" :aria-label="b.rows.length === 0 ? `${b.user} rảnh cả ngày` : `${b.user} có ${b.rows.length} khoảng bận`">
            <i v-for="(r, i) in b.rows" :key="i" :style="{ left: `${r.left}%`, width: `${r.width}%` }" />
          </span>
        </div>
      </section>
      <ul v-if="conflicts.length > 0" class="bnote warn" role="alert"><li v-for="(c, i) in conflicts" :key="i">{{ conflictText(c) }}</li></ul>
      <template #footer>
        <button type="button" class="bbtn" @click="open = false">Hủy</button>
        <button v-if="conflicts.length > 0" type="button" class="bbtn" :disabled="busy" @click="save(true)">Vẫn tạo dù trùng lịch</button>
        <button type="button" class="bbtn primary" :disabled="busy" @click="save(false)">Tạo sự kiện</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.cal-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-8) var(--space-16); }
.cal-nav { display: flex; align-items: center; gap: var(--space-8); flex-wrap: wrap; }
.cal-label { margin-left: var(--space-8); color: var(--color-text-strong); text-transform: capitalize; }
.cal-modes { margin: 0; }
.cal-filters { display: flex; align-items: center; gap: var(--space-16); margin: var(--space-8) 0 var(--space-12); flex-wrap: wrap; }
.sub { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.k-meeting { background: var(--color-brand-primary-tint10); border-left: 3px solid var(--color-brand-primary-strong); }
.k-busy { background: var(--color-surface-chip); border-left: 3px solid var(--color-text-faint); }
.k-task { background: var(--color-semantic-warning-bg); border-left: 3px solid var(--color-semantic-warning-border); }
.k-other { background: var(--color-semantic-success-bg); border-left: 3px solid var(--color-semantic-success-text); }
.cal-month { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); border-top: 1px solid var(--color-border-subtle); border-left: 1px solid var(--color-border-subtle); }
.cal-wd { padding: var(--space-6); font-size: var(--font-size-12); color: var(--color-text-subtle); text-align: center; border-right: 1px solid var(--color-border-subtle); border-bottom: 1px solid var(--color-border-subtle); }
.cal-cell { min-height: 104px; padding: var(--space-4); border-right: 1px solid var(--color-border-subtle); border-bottom: 1px solid var(--color-border-subtle); min-width: 0; }
.cal-cell.out { background: var(--color-surface-muted); color: var(--color-text-faint); }
.cal-num { border: 0; background: none; font: inherit; font-size: var(--font-size-13); cursor: pointer; padding: var(--space-2) var(--space-6); border-radius: var(--radius-card); }
.cal-cell.today .cal-num { background: var(--color-brand-primary-strong); color: var(--color-surface-page); }
.cal-cell ul { list-style: none; margin: var(--space-2) 0 0; padding: 0; display: grid; gap: var(--space-2); }
.cal-cell li { font-size: var(--font-size-11); padding: 1px var(--space-4); border-radius: var(--radius-card); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cal-cell li.more { background: none; border: 0; color: var(--color-text-subtle); }
.cal-scroll { overflow: auto; max-height: calc(100dvh - 300px); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.cal-head, .cal-body { display: grid; grid-template-columns: 56px repeat(var(--cols), minmax(120px, 1fr)); min-width: 640px; }
.cal-head { position: sticky; top: 0; z-index: 3; background: var(--color-surface-page); border-bottom: 1px solid var(--color-border-subtle); }
.cal-dh { border: 0; background: none; font: inherit; font-size: var(--font-size-13); padding: var(--space-8); cursor: pointer; border-left: 1px solid var(--color-border-subtle); }
.cal-dh.today { color: var(--color-brand-primary-strong); font-weight: var(--font-weight-bold); }
.cal-hours span { display: block; height: var(--hpx); font-size: var(--font-size-11); color: var(--color-text-subtle); text-align: right; padding-right: var(--space-6); }
.cal-col { position: relative; height: calc(var(--hpx) * 24); border-left: 1px solid var(--color-border-subtle); }
.cal-line { position: absolute; left: 0; right: 0; border-top: 1px solid var(--color-border-subtle); }
.cal-ev { position: absolute; padding: var(--space-2) var(--space-4); border-radius: var(--radius-card); font-size: var(--font-size-12); overflow: hidden; display: flex; flex-direction: column; box-sizing: border-box; border-right: 1px solid var(--color-surface-page); }
.cal-ev span { color: var(--color-text-subtle); }
.cal-agenda { display: none; }
.ev-open { border: 0; background: none; font: inherit; color: inherit; text-align: left; padding: 0; margin: 0; width: 100%; cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ev-open:disabled { cursor: default; }
.ev-open.col { display: flex; flex-direction: column; height: 100%; white-space: normal; }
.ev-dl { display: grid; grid-template-columns: max-content 1fr; gap: var(--space-4) var(--space-12); margin: 0 0 var(--space-12); }
.ev-dl dt { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.ev-dl dd { margin: 0; }
.rsvp h3, section h3 { font-size: var(--font-size-13); margin: var(--space-12) 0 var(--space-6); }
.rsvp-row { display: flex; gap: var(--space-8); flex-wrap: wrap; }
.ev-att { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-4); }
.ev-att li { display: flex; justify-content: space-between; gap: var(--space-8); }
.rem p { margin: 0; display: flex; gap: var(--space-8); align-items: center; flex-wrap: wrap; }
.fb { margin-top: var(--space-12); }
.fb h3 { margin: 0 0 var(--space-6); font-size: var(--font-size-13); }
.fb-row { display: grid; grid-template-columns: minmax(80px, 140px) 1fr; gap: var(--space-8); align-items: center; margin-bottom: var(--space-4); }
.fb-user { font-size: var(--font-size-12); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fb-track { position: relative; height: 14px; background: var(--color-semantic-success-bg); border-radius: var(--radius-card); overflow: hidden; }
.fb-track i { position: absolute; top: 0; bottom: 0; background: var(--color-text-faint); }
@media (max-width: 768px) {
  .cal-month { grid-template-columns: repeat(7, minmax(0, 1fr)); }
  .cal-cell { min-height: 56px; }
  .cal-cell li { display: none; }
  .cal-cell:has(li) .cal-num { font-weight: var(--font-weight-bold); text-decoration: underline; }
  .cal-scroll { display: none; }
  .cal-agenda { display: block; }
  .cal-agenda h3 { margin: var(--space-12) 0 var(--space-4); font-size: var(--font-size-13); }
  .cal-agenda ul { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-4); }
  .cal-agenda .t { font-variant-numeric: tabular-nums; color: var(--color-text-subtle); margin-right: var(--space-6); }
}
</style>
