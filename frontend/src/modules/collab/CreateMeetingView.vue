<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { describeError } from '../../core/apiError'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { checkConflicts, createMeeting, listRooms } from './api'
import { conflictText } from './logic'
import type { Conflict, MeetingRole, MeetingRoom } from './types'

const ROLE_LABEL: Readonly<Record<MeetingRole, string>> = { CHAIR: 'Chủ trì', SECRETARY: 'Thư ký', PRESENTER: 'Báo cáo', ATTENDEE: 'Tham dự' }
const ROLES = Object.keys(ROLE_LABEL) as MeetingRole[]
const REMIND = [0, 5, 15, 30, 60, 1440]
const remindLabel = (m: number): string => (m === 0 ? 'Không nhắc' : m === 1440 ? 'Trước 1 ngày' : m >= 60 ? `Trước ${m / 60} giờ` : `Trước ${m} phút`)

const router = useRouter()
const rooms = ref<MeetingRoom[]>([])
const form = ref({ title: '', start: '', end: '', room: '', link: '', remind: 15 })
const people = ref<{ user: string; role: MeetingRole }[]>([{ user: '', role: 'ATTENDEE' }])
const agenda = ref<{ title: string; presenter: string; minutes: number }[]>([{ title: '', presenter: '', minutes: 15 }])
const conflicts = ref<Conflict[]>([])
const busy = ref(false)

const invited = computed<Record<string, MeetingRole>>(() => Object.fromEntries(people.value.filter((p) => p.user.trim() !== '').map((p) => [p.user.trim(), p.role])))
// Người tổ chức cũng ngồi trong phòng: đếm thêm 1 so với danh sách mời.
const headcount = computed(() => Object.keys(invited.value).length + 1)
const capacity = computed(() => rooms.value.find((r) => r.name === form.value.room)?.capacity ?? 0)
const overCapacity = computed(() => capacity.value > 0 && headcount.value > capacity.value)

onMounted(async () => {
  try {
    rooms.value = await listRooms()
  } catch {
    rooms.value = []
  }
})

async function checkBusy(): Promise<void> {
  if (form.value.start === '' || form.value.end === '') return
  try {
    conflicts.value = await checkConflicts(form.value.start, form.value.end, Object.keys(invited.value), form.value.room)
  } catch (e) {
    toastError(describeError(e, 'Không kiểm tra được lịch bận.'))
  }
}

async function create(): Promise<void> {
  const f = form.value
  if (f.title.trim() === '' || f.start === '' || f.end === '') return void toastError('Nhập tiêu đề, giờ bắt đầu và kết thúc.')
  busy.value = true
  try {
    const r = await createMeeting({
      title: f.title.trim(), startsAt: f.start, endsAt: f.end, room: f.room, meetingLink: f.link.trim(), remindMinutes: f.remind,
      participants: invited.value,
      agenda: agenda.value.filter((a) => a.title.trim() !== '').map((a) => ({ ...a, conclusion: '' })),
    })
    if (!r.created) {
      conflicts.value = r.conflicts
      toastError('Phòng đã có lịch trong khung giờ này. Chọn phòng hoặc giờ khác.')
      return
    }
    toastOk(r.capacity_warning ? `Đã tạo cuộc họp. Lưu ý: ${r.capacity_warning.count} người, phòng chứa ${r.capacity_warning.capacity}.` : 'Đã tạo cuộc họp.')
    await router.push({ path: '/vita/meetings', query: { open: r.name ?? '' } })
  } catch (e) {
    toastError(describeError(e, 'Không tạo được cuộc họp.'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="bpage narrow" data-testid="meeting-create">
    <BasePageHeader eyebrow="Công việc" title="Tạo cuộc họp" subtitle="Người mời và vai trò, phòng, link họp, nhắc trước giờ và chương trình">
      <template #actions><router-link class="bbtn" to="/vita/calendar">Hủy</router-link></template>
    </BasePageHeader>
    <form class="bform" novalidate @submit.prevent="create">
      <div class="bfield full"><label for="mc-t">Tiêu đề</label><input id="mc-t" v-model="form.title" autocomplete="off" maxlength="140" /></div>
      <div class="bfield"><label for="mc-s">Bắt đầu</label><input id="mc-s" v-model="form.start" type="datetime-local" @change="checkBusy" /></div>
      <div class="bfield"><label for="mc-e">Kết thúc</label><input id="mc-e" v-model="form.end" type="datetime-local" @change="checkBusy" /></div>
      <div class="bfield">
        <label for="mc-r">Phòng họp</label>
        <select id="mc-r" v-model="form.room" @change="checkBusy">
          <option value="">Chưa đặt phòng</option>
          <option v-for="r in rooms" :key="r.name" :value="r.name">{{ r.name }} (chứa {{ r.capacity }})</option>
        </select>
      </div>
      <div class="bfield">
        <label for="mc-n">Nhắc trước</label>
        <select id="mc-n" v-model.number="form.remind"><option v-for="m in REMIND" :key="m" :value="m">{{ remindLabel(m) }}</option></select>
      </div>
      <div class="bfield full"><label for="mc-l">Link họp trực tuyến</label><input id="mc-l" v-model="form.link" type="url" autocomplete="off" placeholder="https://" /></div>

      <h3 class="full mc-h">Người mời và vai trò</h3>
      <div v-for="(p, i) in people" :key="i" class="full mc-row">
        <input v-model="p.user" :aria-label="`Email người mời ${i + 1}`" placeholder="email@vita.local" autocomplete="off" @change="checkBusy" />
        <select v-model="p.role" :aria-label="`Vai trò người mời ${i + 1}`"><option v-for="r in ROLES" :key="r" :value="r">{{ ROLE_LABEL[r] }}</option></select>
      </div>
      <div class="full"><button type="button" class="bbtn" @click="people.push({ user: '', role: 'ATTENDEE' })">Thêm người mời</button></div>
      <p v-if="overCapacity" class="bnote warn full" role="status" data-testid="capacity-warning">{{ headcount }} người dự, phòng {{ form.room }} chỉ chứa {{ capacity }}. Vẫn tạo được, nhưng nên chọn phòng lớn hơn.</p>

      <h3 class="full mc-h">Chương trình họp</h3>
      <div v-for="(a, i) in agenda" :key="i" class="full mc-row agenda">
        <input v-model="a.title" :aria-label="`Nội dung mục ${i + 1}`" placeholder="Nội dung" autocomplete="off" />
        <input v-model="a.presenter" :aria-label="`Người trình bày mục ${i + 1}`" placeholder="Người trình bày" autocomplete="off" />
        <input v-model.number="a.minutes" type="number" min="1" :aria-label="`Thời lượng mục ${i + 1}`" />
      </div>
      <div class="full"><button type="button" class="bbtn" @click="agenda.push({ title: '', presenter: '', minutes: 15 })">Thêm mục chương trình</button></div>

      <ul v-if="conflicts.length > 0" class="bnote warn full" role="alert" data-testid="meeting-conflicts"><li v-for="(c, i) in conflicts" :key="i">{{ conflictText(c) }}</li></ul>
      <div class="full mc-actions"><button type="submit" class="bbtn primary" :disabled="busy">Tạo cuộc họp</button></div>
    </form>
  </div>
</template>

<style scoped>
.mc-h { font-size: var(--font-size-13); margin: var(--space-8) 0 0; color: var(--color-text-subtle); text-transform: uppercase; }
.mc-row { display: grid; grid-template-columns: minmax(0, 1fr) 140px; gap: var(--space-8); }
.mc-row.agenda { grid-template-columns: minmax(0, 2fr) minmax(0, 1.2fr) 80px; }
.mc-actions { display: flex; gap: var(--space-8); }
@media (max-width: 768px) {
  .mc-row, .mc-row.agenda { grid-template-columns: minmax(0, 1fr); }
}
</style>
