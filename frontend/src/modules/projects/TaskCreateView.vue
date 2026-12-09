<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../../core/apiError'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { fetchOverview, type ProjectCard } from './portfolio'
import { createTask, parsePeople, RECURRENCE_LABEL, taskError, type NewTask, type Recurrence } from './tasks'

const router = useRouter()
const route = useRoute()
const projects = ref<ProjectCard[]>([])
const busy = ref(false)
const assigneeText = ref('')
const watcherText = ref('')
const checklistText = ref('')
const form = ref({
  title: '',
  project: typeof route.query.project === 'string' ? route.query.project : '',
  start_date: '',
  due_date: '',
  description: '',
  require_review: true,
  recurrence: 'NONE' as Recurrence,
  recur_until: '',
})

const assignees = computed(() => parsePeople(assigneeText.value))
const payload = computed<NewTask>(() => ({
  ...form.value,
  title: form.value.title.trim(),
  assignees: assignees.value,
  watchers: parsePeople(watcherText.value),
  checklist: checklistText.value.split('\n').map((s) => s.trim()).filter((s) => s !== ''),
}))
const err = computed(() => taskError(payload.value))

onMounted(async () => {
  try {
    projects.value = (await fetchOverview()).projects
  } catch (e) {
    toastError(describeError(e, 'Không tải được danh sách dự án.'))
  }
})

async function submit(): Promise<void> {
  if (err.value !== null) return void toastError(err.value)
  busy.value = true
  try {
    const r = await createTask(payload.value)
    toastOk('Đã tạo việc.')
    void router.push(`/vita/projects/task/${r.name}`)
  } catch (e) {
    toastError(describeError(e, 'Không tạo được việc.'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="bpage" data-testid="task-create">
    <BasePageHeader eyebrow="Công việc" title="Tạo việc" subtitle="Giao việc cho một hoặc nhiều người, có thể lặp lại" />
    <form class="tc-form bform" @submit.prevent="submit">
      <div class="bfield full"><label for="tc-t">Tên việc</label><input id="tc-t" v-model="form.title" autocomplete="off" required /></div>
      <div class="bfield">
        <label for="tc-p">Dự án</label>
        <select id="tc-p" v-model="form.project">
          <option value="">Việc cá nhân (không thuộc dự án)</option>
          <option v-for="p in projects" :key="p.name" :value="p.name">{{ p.title }}</option>
        </select>
      </div>
      <div class="bfield">
        <label for="tc-rv">Duyệt kết quả</label>
        <select id="tc-rv" v-model="form.require_review"><option :value="true">Người giao duyệt khi xong</option><option :value="false">Không cần duyệt</option></select>
      </div>
      <div class="bfield full">
        <label for="tc-a">Người thực hiện (email, cách nhau bằng dấu phẩy; người đầu là chính, còn lại phối hợp)</label>
        <textarea id="tc-a" v-model="assigneeText" rows="2" placeholder="vd. sales@vita.local, keeper@vita.local" />
        <span class="hint" aria-live="polite">{{ assignees.length === 0 ? 'Chưa giao cho ai.' : `${assignees.length} người: ${assignees[0]} là người thực hiện chính.` }}</span>
      </div>
      <div class="bfield"><label for="tc-s">Bắt đầu</label><input id="tc-s" v-model="form.start_date" type="date" /></div>
      <div class="bfield"><label for="tc-d">Hạn</label><input id="tc-d" v-model="form.due_date" type="date" :min="form.start_date" /></div>
      <div class="bfield">
        <label for="tc-rec">Lặp lại</label>
        <select id="tc-rec" v-model="form.recurrence"><option v-for="(l, k) in RECURRENCE_LABEL" :key="k" :value="k">{{ l }}</option></select>
      </div>
      <div v-if="form.recurrence !== 'NONE'" class="bfield"><label for="tc-u">Lặp đến hết ngày</label><input id="tc-u" v-model="form.recur_until" type="date" :min="form.due_date" /></div>
      <div class="bfield full"><label for="tc-x">Mô tả</label><textarea id="tc-x" v-model="form.description" rows="3" /></div>
      <div class="bfield full"><label for="tc-c">Checklist (mỗi dòng một mục)</label><textarea id="tc-c" v-model="checklistText" rows="3" /></div>
      <div class="bfield full"><label for="tc-w">Người theo dõi (email, cách nhau bằng dấu phẩy)</label><input id="tc-w" v-model="watcherText" autocomplete="off" /></div>
      <p v-if="err && form.title !== ''" class="bnote warn full" role="alert">{{ err }}</p>
      <div class="full tc-foot">
        <router-link class="bbtn" to="/vita/projects/list">Hủy</router-link>
        <button type="submit" class="bbtn primary" :disabled="busy">Tạo việc</button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.tc-form { max-width: 760px; }
.hint { color: var(--color-text-subtle); font-size: var(--font-size-12); }
.tc-foot { display: flex; gap: var(--space-8); justify-content: flex-end; }
</style>
