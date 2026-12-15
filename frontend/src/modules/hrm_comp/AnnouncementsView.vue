<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { ackAnnouncement, createAnnouncement, fetchAnnouncementReport, fetchManageAnnouncements, fetchMyAnnouncements, fetchPositionOptions, publishAnnouncement } from './api'
import type { AnnouncementManageRow, AnnouncementReport, AnnouncementRow } from './types'

const mine = ref<AnnouncementRow[]>([])
const manage = ref<AnnouncementManageRow[]>([])
const positions = ref<string[]>([])
const report = ref<AnnouncementReport | null>(null)
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const loading = ref(true)
const busy = ref(false)
const form = reactive({ title: '', content: '', audience: '', requireAck: true })

const canCompose = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'create'))
const canReport = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'export'))
const unreadCount = computed(() => mine.value.filter((a) => a.require_ack && !a.read).length)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    mine.value = await fetchMyAnnouncements()
    if (canCompose.value) {
      manage.value = await fetchManageAnnouncements()
      positions.value = await fetchPositionOptions()
    }
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else error.value = describeError(e, 'Không tải được thông báo nội bộ.')
  } finally {
    loading.value = false
  }
}
async function run(fn: () => Promise<unknown>, ok: string, fail: string): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    await load()
  } catch (e) {
    toastError(describeError(e, fail))
  } finally {
    busy.value = false
  }
}
const ack = (a: AnnouncementRow): Promise<void> => run(() => ackAnnouncement(a.name), 'Đã xác nhận đã đọc', 'Không xác nhận được.')
const publish = (a: AnnouncementManageRow): Promise<void> => run(() => publishAnnouncement(a.name), 'Đã đăng thông báo', 'Không đăng được thông báo.')
async function compose(): Promise<void> {
  if (form.title.trim() === '' || form.content.trim() === '') {
    toastError('Cần nhập tiêu đề và nội dung.')
    return
  }
  await run(
    async () => {
      await createAnnouncement(form.title.trim(), form.content.trim(), form.requireAck, form.audience)
      form.title = ''
      form.content = ''
    },
    'Đã lưu bản nháp',
    'Không lưu được thông báo.',
  )
}
async function showReport(a: AnnouncementManageRow): Promise<void> {
  try {
    report.value = await fetchAnnouncementReport(a.name)
  } catch (e) {
    toastError(describeError(e, 'Không tải được báo cáo đã đọc.'))
  }
}
onMounted(load)
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="announcements">
    <BasePageHeader eyebrow="Nhân sự" title="Thông báo nội bộ" subtitle="Thông báo của công ty gửi cho bạn; bấm Đã đọc để xác nhận.">
      <template #actions><BaseStatusPill v-if="unreadCount > 0" :label="`${unreadCount} chưa đọc`" tone="warning" data-testid="ann-unread" /></template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <p v-else-if="loading" class="hint" role="status">Đang tải…</p>
    <template v-else>
      <h3 class="blabel">Dành cho tôi</h3>
      <p v-if="mine.length === 0" class="bempty" data-testid="ann-empty">Chưa có thông báo nào.</p>
      <ul class="ann-list" data-testid="ann-mine">
        <li v-for="a in mine" :key="a.name" class="ann-item" :data-read="a.read">
          <div class="ann-head"><strong>{{ a.title }}</strong><small>{{ a.published_at }}</small></div>
          <p class="ann-body">{{ a.content }}</p>
          <div class="ann-foot">
            <BaseStatusPill v-if="a.read" label="Đã đọc" tone="success" />
            <button v-else-if="a.require_ack" type="button" class="bbtn primary" :disabled="busy" :data-testid="`ann-ack-${a.name}`" @click="ack(a)">Đã đọc</button>
            <BaseStatusPill v-else label="Không cần xác nhận" tone="neutral" />
          </div>
        </li>
      </ul>

      <template v-if="canCompose">
        <h3 class="blabel">Soạn thông báo</h3>
        <form class="bform" novalidate @submit.prevent="compose">
          <div class="bfield full"><label for="an-title">Tiêu đề</label><input id="an-title" v-model="form.title" name="title" autocomplete="off" maxlength="140" data-testid="ann-title" /></div>
          <div class="bfield full"><label for="an-content">Nội dung</label><textarea id="an-content" v-model="form.content" rows="4" maxlength="4000" data-testid="ann-content" /></div>
          <div class="bfield">
            <label for="an-aud">Đối tượng</label>
            <select id="an-aud" v-model="form.audience" data-testid="ann-audience"><option value="">Toàn công ty</option><option v-for="p in positions" :key="p" :value="p">{{ p }}</option></select>
          </div>
          <div class="bfield"><label class="bcheck"><input v-model="form.requireAck" type="checkbox" /> Cần xác nhận đã đọc</label></div>
          <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy" data-testid="ann-save">Lưu bản nháp</button></div></div>
        </form>

        <h3 class="blabel">Đã soạn</h3>
        <div class="btable-wrap">
          <table class="btable" data-testid="ann-manage">
            <thead><tr><th>Tiêu đề</th><th>Đối tượng</th><th>Trạng thái</th><th>Đã đọc</th><th /></tr></thead>
            <tbody>
              <tr v-for="a in manage" :key="a.name" :data-title="a.title">
                <td>{{ a.title }}</td>
                <td>{{ a.audience || 'Toàn công ty' }}</td>
                <td><BaseStatusPill :label="a.published ? 'Đã đăng' : 'Bản nháp'" :tone="a.published ? 'success' : 'neutral'" /></td>
                <td>{{ a.published ? `${a.read_count}/${a.recipients} (${a.percent_read}%)` : '—' }}</td>
                <td class="ann-actions">
                  <button v-if="!a.published" type="button" class="bbtn primary" :disabled="busy" data-testid="ann-publish" @click="publish(a)">Đăng</button>
                  <button v-else-if="canReport" type="button" class="bbtn" data-testid="ann-report" @click="showReport(a)">Ai chưa đọc</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="report" class="bnote" role="status" data-testid="ann-report-box">
          Đã đọc {{ report.read }}/{{ report.required }} ({{ report.percent_read }}%). Chưa đọc:
          <span v-if="report.people.length === 0">không còn ai.</span>
          <span v-else>{{ report.people.map((p) => p.name).join(', ') }}.</span>
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.ann-list { list-style: none; margin: 0 0 var(--space-20); padding: 0; display: grid; gap: var(--space-8); }
.ann-item { padding: var(--space-12) var(--space-16); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--v-bg-page); }
.ann-item[data-read='false'] { border-color: var(--color-brand-primary); }
.ann-head { display: flex; justify-content: space-between; gap: var(--space-12); color: var(--color-text-strong); }
.ann-head small { color: var(--color-text-muted); }
.ann-body { margin: var(--space-6) 0 var(--space-10); color: var(--color-text-body); white-space: pre-wrap; }
.ann-foot { display: flex; gap: var(--space-8); }
.ann-actions { text-align: right; }
</style>
