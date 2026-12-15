<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { runAction } from '../../core/useAsync'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { createTask, loadUsers } from './tasksApi'
import { MAX_ATTACH_COUNT, attachmentError, formatSize, parseList, readFileB64 } from './tasksLogic'
import type { AttachmentIn } from './tasksTypes'

const router = useRouter()
const route = useRoute()
// Việc gắn chứng từ (Deal, cuộc họp...): đường dẫn /vita/projects/new?link_doctype=...&link_name=...
const linkDoctype = String(route.query['link_doctype'] ?? '')
const linkName = String(route.query['link_name'] ?? '')
const users = ref<string[]>([])
void loadUsers().then((u) => (users.value = u))
const busy = ref(false)
const f = reactive({ title: '', description: '', assignee: '', co: '', watch: '', due: '', start: '', checklist: '' })
const files = ref<(AttachmentIn & { size: number })[]>([])
const error = ref<string | null>(null)

async function pick(e: Event): Promise<void> {
  const input = e.target as HTMLInputElement
  const picked = [...(input.files ?? [])]
  input.value = ''
  for (const file of picked) {
    const bad = attachmentError(file, files.value.length)
    if (bad !== null) {
      toastError(bad)
      continue
    }
    files.value.push({ file_name: file.name, content_type: file.type, content_b64: await readFileB64(file), size: file.size })
  }
}

async function submit(): Promise<void> {
  error.value = null
  if (f.title.trim() === '') {
    error.value = 'Tên việc bắt buộc.'
    return
  }
  if (f.due !== '' && f.start !== '' && f.due < f.start) {
    error.value = 'Hạn phải sau ngày bắt đầu.'
    return
  }
  busy.value = true
  let created = ''
  const ok = await runAction(
    async () => {
      const r = await createTask({
        title: f.title.trim(),
        description: f.description,
        assignee: f.assignee.trim(),
        co_workers: parseList(f.co),
        watchers: parseList(f.watch),
        due_date: f.due,
        start_date: f.start,
        checklist: f.checklist.split('\n').map((x) => x.trim()).filter((x) => x !== ''),
        attachments: files.value.map((x) => ({ file_name: x.file_name, content_type: x.content_type, content_b64: x.content_b64 })),
        link_doctype: linkDoctype,
        link_name: linkName,
      })
      created = r.name
    },
    (m) => (error.value = m),
  )
  busy.value = false
  if (!ok) return
  toastOk('Đã tạo việc')
  await router.push(`/vita/projects/task/${created}`)
}
</script>

<template>
  <div class="bpage narrow" data-testid="task-create">
    <BasePageHeader eyebrow="Việc" title="Tạo việc" subtitle="Giao việc cho một hoặc nhiều người, kèm checklist và tệp">
      <template #actions><router-link class="bbtn" to="/vita/projects/my">Hủy</router-link></template>
    </BasePageHeader>
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <p v-if="linkName" class="bnote" data-testid="task-link-note">Việc sẽ gắn với {{ linkDoctype }} {{ linkName }}.</p>
    <form class="bform" novalidate @submit.prevent="submit">
      <label class="bfield full"><span class="blabel">Tên việc</span><input v-model="f.title" maxlength="140" required /></label>
      <label class="bfield full"><span class="blabel">Mô tả</span><textarea v-model="f.description" rows="3" /></label>
      <label class="bfield"><span class="blabel">Người làm chính</span><input v-model="f.assignee" list="create-users" placeholder="email người làm" /></label>
      <label class="bfield"><span class="blabel">Người đồng làm (nhiều người, phân cách bằng dấu phẩy)</span><input v-model="f.co" list="create-users" /></label>
      <label class="bfield full"><span class="blabel">Người theo dõi</span><input v-model="f.watch" list="create-users" /></label>
      <label class="bfield"><span class="blabel">Bắt đầu</span><input v-model="f.start" type="date" /></label>
      <label class="bfield"><span class="blabel">Hạn</span><input v-model="f.due" type="date" /></label>
      <label class="bfield full"><span class="blabel">Checklist (mỗi dòng một mục)</span><textarea v-model="f.checklist" rows="3" /></label>
      <div class="bfield full">
        <label class="blabel" for="create-files">Đính kèm (tối đa {{ MAX_ATTACH_COUNT }} tệp, mỗi tệp 5 MB)</label>
        <input id="create-files" type="file" multiple @change="pick" />
        <ul class="files">
          <li v-for="(x, i) in files" :key="i">{{ x.file_name }} <span class="muted">{{ formatSize(x.size) }}</span> <button type="button" class="bbtn ghost" @click="files.splice(i, 1)">Bỏ</button></li>
        </ul>
      </div>
      <div class="bfield full actions"><button type="submit" class="bbtn primary" :disabled="busy">Tạo việc</button></div>
    </form>
    <datalist id="create-users"><option v-for="u in users" :key="u" :value="u" /></datalist>
  </div>
</template>

<style scoped>
.files { list-style: none; margin: var(--space-6) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); }
.muted { color: var(--color-text-muted); font-size: var(--font-size-12); }
.actions { flex-direction: row; }
@media (max-width: 768px) { .bform { grid-template-columns: minmax(0, 1fr); } }
</style>
