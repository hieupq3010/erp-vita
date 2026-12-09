<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { runAction, useAsync } from '../../core/useAsync'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { deleteRecurring, listRecurring, saveRecurring } from './tasksApi'
import { FREQUENCIES, WEEKDAYS, recurrenceText, toggleWeekday } from './tasksLogic'
import type { Frequency, RecurringRow } from './tasksTypes'

const load = useAsync(() => listRecurring(), 'Không tải được lịch lặp.')
const busy = ref(false)
const open = ref(false)
const toDelete = ref<RecurringRow | null>(null)
const deleteMessage = computed(() => `Xóa lịch "${toDelete.value?.title ?? ''}"? Các việc đã tạo không bị xóa.`)
const f = reactive({ name: '', title: '', frequency: 'DAILY' as Frequency, weekdays: '', month_day: 1, checklist: '', enabled: true })

function edit(r: RecurringRow | null): void {
  f.name = r?.name ?? ''
  f.title = r?.title ?? ''
  f.frequency = r?.frequency ?? 'DAILY'
  f.weekdays = r?.weekdays ?? ''
  f.month_day = r?.month_day || 1
  f.checklist = (r?.checklist ?? []).join('\n')
  f.enabled = r?.enabled ?? true
  open.value = true
}

async function save(row: { name: string; title: string; frequency: Frequency; weekdays: string; month_day: number; checklist: string[]; enabled: boolean }): Promise<boolean> {
  busy.value = true
  const ok = await runAction(() => saveRecurring(row), toastError)
  busy.value = false
  if (ok) await load.reload()
  return ok
}

async function submit(): Promise<void> {
  if (f.title.trim() === '') return toastError('Tên việc bắt buộc.')
  const ok = await save({ ...f, title: f.title.trim(), checklist: f.checklist.split('\n').map((x) => x.trim()).filter((x) => x !== '') })
  if (ok) {
    toastOk('Đã lưu lịch lặp')
    open.value = false
  }
}

async function toggle(r: RecurringRow): Promise<void> {
  await save({ name: r.name, title: r.title, frequency: r.frequency, weekdays: r.weekdays, month_day: r.month_day, checklist: r.checklist, enabled: !r.enabled })
}

async function remove(): Promise<void> {
  const r = toDelete.value
  if (r === null) return
  busy.value = true
  const ok = await runAction(() => deleteRecurring(r.name), toastError)
  busy.value = false
  toDelete.value = null
  if (ok) {
    toastOk('Đã xóa lịch lặp')
    await load.reload()
  }
}
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="recurring">
    <BasePageHeader eyebrow="Việc" title="Việc lặp lại" subtitle="Hệ thống tự tạo việc mỗi ngày lúc chạy lịch, không tạo trùng trong cùng ngày">
      <template #actions>
        <router-link class="bbtn" to="/vita/projects/my">Việc của tôi</router-link>
        <button type="button" class="bbtn primary" @click="edit(null)">Thêm lịch lặp</button>
      </template>
    </BasePageHeader>
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }}</p>
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <div v-else-if="(load.data.value?.length ?? 0) === 0" class="bempty"><strong>Chưa có lịch lặp</strong>Thêm lịch để tự tạo báo cáo hoặc kiểm tra định kỳ.</div>
    <div v-else class="btable-wrap">
      <table class="btable">
        <thead><tr><th>Việc</th><th>Lặp</th><th>Người làm</th><th>Lần chạy gần nhất</th><th>Trạng thái</th><th><span class="visually-hidden">Thao tác</span></th></tr></thead>
        <tbody>
          <tr v-for="r in load.data.value" :key="r.name">
            <td><strong>{{ r.title }}</strong></td>
            <td>{{ recurrenceText(r.frequency, r.weekdays, r.month_day) }}</td>
            <td>{{ r.assignee }}</td>
            <td>{{ formatDate(r.last_run) }}</td>
            <td><BaseStatusPill :label="r.enabled ? 'Đang bật' : 'Tạm tắt'" :tone="r.enabled ? 'success' : 'neutral'" /></td>
            <td class="acts">
              <button type="button" class="bbtn ghost" :disabled="busy" @click="toggle(r)">{{ r.enabled ? 'Tắt' : 'Bật' }}</button>
              <button type="button" class="bbtn ghost" @click="edit(r)">Sửa</button>
              <button type="button" class="bbtn ghost" @click="toDelete = r">Xóa</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <template v-if="open">
      <div class="bdrawer-scrim" @click="open = false" />
      <aside class="bdrawer" role="dialog" aria-modal="true" aria-label="Lịch lặp" @keydown.esc="open = false">
        <div class="bdrawer-head"><h2>{{ f.name ? 'Sửa lịch lặp' : 'Thêm lịch lặp' }}</h2><button type="button" class="bbtn ghost" @click="open = false">Đóng</button></div>
        <form class="bdrawer-body" @submit.prevent="submit">
          <label class="bfield"><span class="blabel">Tên việc</span><input v-model="f.title" maxlength="140" required /></label>
          <label class="bfield"><span class="blabel">Tần suất</span><select v-model="f.frequency"><option v-for="x in FREQUENCIES" :key="x.key" :value="x.key">{{ x.label }}</option></select></label>
          <fieldset v-if="f.frequency === 'WEEKLY'" class="days">
            <legend class="blabel">Thứ trong tuần</legend>
            <div class="bchips"><button v-for="(d, i) in WEEKDAYS" :key="d" type="button" class="bchip" :aria-pressed="f.weekdays.split(',').includes(String(i))" @click="f.weekdays = toggleWeekday(f.weekdays, i)">{{ d }}</button></div>
          </fieldset>
          <label v-if="f.frequency === 'MONTHLY'" class="bfield"><span class="blabel">Ngày trong tháng (tháng ngắn lấy ngày cuối)</span><input v-model.number="f.month_day" type="number" min="1" max="31" /></label>
          <label class="bfield"><span class="blabel">Checklist (mỗi dòng một mục)</span><textarea v-model="f.checklist" rows="3" /></label>
          <label class="bcheck"><input v-model="f.enabled" type="checkbox" /> Đang bật</label>
          <div class="bdrawer-foot"><button type="button" class="bbtn" @click="open = false">Hủy</button><button type="submit" class="bbtn primary" :disabled="busy">Lưu</button></div>
        </form>
      </aside>
    </template>
    <BaseConfirmModal :open="toDelete !== null" title="Xóa lịch lặp" :message="deleteMessage" confirm-label="Xóa" danger :busy="busy" @confirm="remove" @cancel="toDelete = null" />
  </div>
</template>

<style scoped>
.acts { white-space: nowrap; text-align: right; }
.days { border: 0; padding: 0; margin: 0; }
</style>
