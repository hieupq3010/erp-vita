<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import { session } from '../../core/session'
import { checkConflicts, createEvent, listEvents } from './api'
import { conflictText, eventTitle, groupByDay, timeRange } from './logic'
import type { CalendarEvent, Conflict } from './types'

function isoDay(d: Date): string {
  return d.toISOString().slice(0, 10)
}

const events = ref<CalendarEvent[]>([])
const from = ref(isoDay(new Date()))
const to = ref(isoDay(new Date(Date.now() + 14 * 86_400_000)))
const loading = ref(false)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)

const form = ref({ title: '', start: '', end: '', visibility: 'PUBLIC' as 'PRIVATE' | 'PUBLIC', attendees: '', room: '' })
const conflicts = ref<Conflict[]>([])

const canCreate = computed(() => session.data !== null && can(session.data, 'mod_collab', 'create'))
const days = computed(() => groupByDay(events.value))

function attendeeList(): string[] {
  return form.value.attendees.split(',').map((s) => s.trim()).filter((s) => s !== '')
}

function fail(e: unknown): void {
  error.value = isForbidden(e) ? 'Bạn không có quyền xem lịch.' : describeError(e, 'Thao tác lịch thất bại.')
}

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    events.value = await listEvents(`${from.value}T00:00:00`, `${to.value}T23:59:59`)
  } catch (e) {
    fail(e)
  } finally {
    loading.value = false
  }
}

async function check(): Promise<void> {
  if (form.value.start === '' || form.value.end === '') return
  try {
    conflicts.value = await checkConflicts(form.value.start, form.value.end, attendeeList(), form.value.room)
  } catch (e) {
    fail(e)
  }
}

async function save(force: boolean): Promise<void> {
  error.value = null
  notice.value = null
  try {
    const f = form.value
    const r = await createEvent(f.title, f.start, f.end, { visibility: f.visibility, attendees: attendeeList(), room: f.room, force })
    conflicts.value = r.conflicts
    if (r.created) {
      notice.value = 'Đã tạo sự kiện.'
      await load()
    }
  } catch (e) {
    fail(e)
  }
}

onMounted(() => void load())
</script>

<template>
  <section aria-labelledby="cal-h">
    <header class="page-head">
      <h1 id="cal-h">Lịch dùng chung</h1>
      <div class="head-actions">
        <label class="field"><span class="hint">Từ</span><input v-model="from" type="date" @change="load" /></label>
        <label class="field"><span class="hint">Đến</span><input v-model="to" type="date" @change="load" /></label>
      </div>
    </header>
    <p v-if="error" class="state error" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div v-if="loading" class="skeleton" role="status" aria-label="Đang tải…"><i /><i /><i /></div>

    <div v-else class="days" data-testid="calendar-days">
      <p v-if="days.length === 0" class="state">Không có sự kiện trong khoảng này.</p>
      <section v-for="[day, rows] in days" :key="day" class="day">
        <h2>{{ day }}</h2>
        <ul>
          <li v-for="e in rows" :key="e.id" :data-busy="e.busy_only">
            <span class="time">{{ timeRange(e) }}</span>
            <span>{{ eventTitle(e) }}</span>
          </li>
        </ul>
      </section>
    </div>

    <form v-if="canCreate" class="new" @submit.prevent="save(false)">
      <h2>Tạo sự kiện</h2>
      <label class="field"><span>Tiêu đề</span><input v-model="form.title" required /></label>
      <label class="field"><span>Bắt đầu</span><input v-model="form.start" type="datetime-local" required @change="check" /></label>
      <label class="field"><span>Kết thúc</span><input v-model="form.end" type="datetime-local" required @change="check" /></label>
      <label class="field"><span>Người tham dự (phân tách bằng dấu phẩy)</span><input v-model="form.attendees" @change="check" /></label>
      <label class="field"><span>Phòng</span><input v-model="form.room" @change="check" /></label>
      <label class="field">
        <span>Hiển thị</span>
        <select v-model="form.visibility">
          <option value="PUBLIC">Công khai</option>
          <option value="PRIVATE">Riêng tư</option>
        </select>
      </label>
      <ul v-if="conflicts.length > 0" class="conf" role="alert">
        <li v-for="(c, i) in conflicts" :key="i">{{ conflictText(c) }}</li>
      </ul>
      <div class="actions">
        <button type="submit" class="btn">Tạo</button>
        <button v-if="conflicts.length > 0" type="button" class="btn" @click="save(true)">Vẫn tạo dù trùng lịch</button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.days { display: flex; flex-direction: column; gap: var(--space-12); }
.day h2 { font-size: var(--font-size-13); font-weight: var(--font-weight-bold); margin: 0 0 var(--space-4); }
.day ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
.day li { display: flex; gap: var(--space-8); }
.day li[data-busy='true'] { color: var(--color-text-muted); }
.time { min-width: 96px; }
.field { display: flex; flex-direction: column; gap: var(--space-2); }
.new { display: flex; flex-direction: column; gap: var(--space-8); margin-top: var(--space-16); max-width: 480px; }
.conf { color: var(--color-semantic-danger-text); margin: 0; padding-left: var(--space-16); }
.actions { display: flex; gap: var(--space-8); }
</style>
