<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { describeError } from '../../core/apiError'
import { session } from '../../core/session'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { createProject, fetchTemplates, type NewProject, type WizardTemplate } from './portfolio'

const STEPS = ['Thông tin', 'Mẫu cấu trúc việc', 'Thành viên', 'Xem lại'] as const
const router = useRouter()
const step = ref(0)
const templates = ref<WizardTemplate[]>([])
const busy = ref(false)
const memberText = ref('')
const form = ref<NewProject>({ title: '', template: 'blank', manager: session.data?.user ?? '', start_date: '', due_date: '', description: '', members: [], sponsor: '' })

const members = computed(() => memberText.value.split(/[\s,;]+/).map((m) => m.trim()).filter((m) => m !== ''))
const tpl = computed(() => templates.value.find((t) => t.id === form.value.template))
const stepError = computed<string | null>(() => {
  if (step.value === 0) {
    if (form.value.title.trim() === '') return 'Nhập tên dự án.'
    if (form.value.start_date !== '' && form.value.due_date !== '' && form.value.due_date < form.value.start_date) return 'Hạn hoàn thành phải sau ngày bắt đầu.'
  }
  return null
})

onMounted(async () => {
  try {
    templates.value = await fetchTemplates()
  } catch (e) {
    toastError(describeError(e, 'Không tải được mẫu cấu trúc việc.'))
  }
})

function next(): void {
  if (stepError.value !== null) {
    toastError(stepError.value)
    return
  }
  step.value = Math.min(STEPS.length - 1, step.value + 1)
}

async function submit(): Promise<void> {
  busy.value = true
  try {
    const r = await createProject({ ...form.value, title: form.value.title.trim(), members: members.value })
    toastOk(`Đã tạo dự án với ${r.items} việc.`)
    void router.push(`/vita/projects/${r.name}`)
  } catch (e) {
    toastError(describeError(e, 'Không tạo được dự án.'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="bpage" data-testid="project-wizard">
    <BasePageHeader eyebrow="Công việc" title="Tạo dự án" subtitle="Bốn bước: thông tin, mẫu, thành viên, xem lại" />
    <ol class="wz-steps" aria-label="Các bước">
      <li v-for="(s, i) in STEPS" :key="s" :class="{ on: i === step, done: i < step }" v-bind="i === step ? { 'aria-current': 'step' } : {}">
        <span class="n">{{ i + 1 }}</span><span class="t">{{ s }}</span>
      </li>
    </ol>

    <form class="wz-body" @submit.prevent="step === STEPS.length - 1 ? submit() : next()">
      <div v-if="step === 0" class="bform">
        <div class="bfield full"><label for="pj-t">Tên dự án</label><input id="pj-t" v-model="form.title" autocomplete="off" required /></div>
        <div class="bfield"><label for="pj-m">Quản lý dự án</label><input id="pj-m" v-model="form.manager" autocomplete="off" /></div>
        <div class="bfield"><label for="pj-sp">Người bảo trợ</label><input id="pj-sp" v-model="form.sponsor" autocomplete="off" placeholder="email người bảo trợ (không bắt buộc)" /></div>
        <div class="bfield"><label for="pj-s">Bắt đầu</label><input id="pj-s" v-model="form.start_date" type="date" /></div>
        <div class="bfield"><label for="pj-d">Hạn hoàn thành</label><input id="pj-d" v-model="form.due_date" type="date" /></div>
        <div class="bfield full"><label for="pj-x">Mô tả</label><textarea id="pj-x" v-model="form.description" rows="3" /></div>
      </div>

      <fieldset v-else-if="step === 1" class="wz-tpls">
        <legend class="visually-hidden">Mẫu cấu trúc việc</legend>
        <label v-for="t in templates" :key="t.id" class="wz-tpl" :class="{ on: form.template === t.id }">
          <input v-model="form.template" type="radio" name="tpl" :value="t.id" />
          <strong>{{ t.label }}</strong>
          <span>{{ t.groups === 0 ? 'Không tạo sẵn việc' : `${t.groups} nhóm việc, mỗi nhóm là một mốc` }}</span>
        </label>
      </fieldset>

      <div v-else-if="step === 2" class="bform">
        <div class="bfield full">
          <label for="pj-mem">Thành viên (email, cách nhau bằng dấu phẩy)</label>
          <textarea id="pj-mem" v-model="memberText" rows="3" placeholder="vd. sales@vita.local, keeper@vita.local" />
        </div>
        <p class="bnote full">{{ members.length }} thành viên. Người quản lý luôn có quyền trong dự án.</p>
      </div>

      <dl v-else class="wz-review">
        <div><dt>Tên</dt><dd>{{ form.title }}</dd></div>
        <div><dt>Quản lý</dt><dd>{{ form.manager || '—' }}</dd></div>
        <div><dt>Người bảo trợ</dt><dd>{{ form.sponsor || '—' }}</dd></div>
        <div><dt>Thời gian</dt><dd>{{ form.start_date || 'Hôm nay' }} → {{ form.due_date || 'Tự tính' }}</dd></div>
        <div><dt>Mẫu</dt><dd>{{ tpl?.label ?? form.template }}</dd></div>
        <div><dt>Thành viên</dt><dd>{{ members.length > 0 ? members.join(', ') : 'Chưa thêm' }}</dd></div>
        <div v-if="form.description"><dt>Mô tả</dt><dd>{{ form.description }}</dd></div>
      </dl>

      <div class="wz-foot">
        <button v-if="step > 0" type="button" class="bbtn" :disabled="busy" @click="step -= 1">Quay lại</button>
        <router-link v-else class="bbtn" to="/vita/projects/portfolio">Hủy</router-link>
        <button type="submit" class="bbtn primary" :disabled="busy">{{ step === STEPS.length - 1 ? 'Tạo dự án' : 'Tiếp tục' }}</button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.wz-steps { display: flex; flex-wrap: wrap; gap: var(--space-8) var(--space-24); list-style: none; margin: 0 0 var(--space-16); padding: 0; }
.wz-steps li { display: flex; align-items: center; gap: var(--space-8); color: var(--color-text-subtle); font-size: var(--font-size-13); }
.wz-steps .n { display: inline-grid; place-items: center; width: 24px; height: 24px; border-radius: 50%; border: 1px solid var(--color-border-medium); font-variant-numeric: tabular-nums; }
.wz-steps .on { color: var(--color-text-strong); font-weight: var(--font-weight-medium); }
.wz-steps .on .n { background: var(--color-brand-primary-strong); border-color: var(--color-brand-primary-strong); color: var(--color-surface-page); }
.wz-steps .done .n { background: var(--color-semantic-success-bg); }
.wz-body { max-width: 720px; display: flex; flex-direction: column; gap: var(--space-16); }
.wz-tpls { border: 0; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.wz-tpl { display: grid; gap: var(--space-2); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12) var(--space-16); cursor: pointer; }
.wz-tpl input { position: absolute; opacity: 0; pointer-events: none; }
.wz-tpl span { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.wz-tpl.on { border-color: var(--color-brand-primary-strong); background: var(--color-brand-primary-tint10); }
.wz-tpl:focus-within { outline: 2px solid var(--color-brand-primary-strong); outline-offset: 2px; }
.wz-review { margin: 0; display: grid; gap: var(--space-8); }
.wz-review div { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: var(--space-12); border-bottom: 1px solid var(--color-border-subtle); padding-bottom: var(--space-8); }
.wz-review dt { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.wz-review dd { margin: 0; overflow-wrap: anywhere; }
.wz-foot { display: flex; gap: var(--space-8); justify-content: flex-end; }
@media (max-width: 768px) {
  .wz-foot { flex-direction: column-reverse; }
  .wz-foot .bbtn { width: 100%; justify-content: center; }
  .wz-review div { grid-template-columns: minmax(0, 1fr); gap: var(--space-2); }
}
</style>
