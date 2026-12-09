<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fold } from '../../core/format'
import { session } from '../../core/session'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { dueLabel, fetchOverview, type ProjectCard, type ProjectOverview } from './portfolio'

const router = useRouter()
const data = ref<ProjectOverview | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const q = ref('')
const mineOnly = ref(false)
const today = new Date()

const canCreate = computed(() => session.data !== null && can(session.data, 'mod_projects', 'create'))
const shown = computed<ProjectCard[]>(() => {
  const n = fold(q.value.trim())
  return (data.value?.projects ?? []).filter((p) => (!mineOnly.value || p.involved) && (n === '' || fold(`${p.title} ${p.manager ?? ''}`).includes(n)))
})
const kpis = computed(() => {
  const k = data.value?.kpi
  return k ? [
    { label: 'Tổng dự án', value: k.total, tone: '' },
    { label: 'Đang chạy', value: k.active, tone: '' },
    { label: 'Chậm mốc', value: k.late_milestones, tone: k.late_milestones > 0 ? 'bad' : '' },
    { label: 'Rủi ro cao', value: k.high_risks, tone: k.high_risks > 0 ? 'bad' : '' },
  ] : []
})

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    data.value = await fetchOverview()
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được danh mục dự án.')
  } finally {
    loading.value = false
  }
}
const open = (p: ProjectCard): void => void router.push(`/vita/projects/${p.name}`)
const tone = (p: ProjectCard): 'success' | 'warning' | 'neutral' => (p.status === 'Completed' ? 'success' : p.late_milestones > 0 ? 'warning' : 'neutral')
onMounted(() => void load())
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="project-portfolio">
    <BasePageHeader eyebrow="Công việc" title="Danh mục dự án" subtitle="Tiến độ, mốc kế tiếp và rủi ro của từng dự án">
      <template #actions>
        <router-link v-if="canCreate" class="bbtn primary" to="/vita/projects/create">Tạo dự án</router-link>
      </template>
    </BasePageHeader>

    <dl v-if="data" class="bstats">
      <div v-for="k in kpis" :key="k.label" class="bstat" :class="{ bad: k.tone === 'bad' }">
        <dt>{{ k.label }}</dt>
        <dd>{{ k.value }}</dd>
      </div>
    </dl>

    <BaseFilterBar v-model:search="q" placeholder="Tìm tên dự án hoặc người quản lý…">
      <label class="bcheck"><input v-model="mineOnly" type="checkbox" /> Chỉ dự án tôi tham gia</label>
    </BaseFilterBar>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading" aria-busy="true"><span v-for="n in 3" :key="n" class="bskel" style="height: 96px; margin-bottom: 12px" /></div>
    <div v-else-if="shown.length === 0" class="bempty"><strong>Chưa có dự án</strong>Không có dự án phù hợp bộ lọc.</div>
    <ul v-else class="pj-list">
      <li v-for="p in shown" :key="p.name">
        <button type="button" class="pj-card" @click="open(p)">
          <span class="pj-top">
            <strong class="pj-title">{{ p.title }}</strong>
            <BaseStatusPill :label="p.status === 'Completed' ? 'Hoàn thành' : p.late_milestones > 0 ? 'Chậm mốc' : 'Đang chạy'" :tone="tone(p)" />
          </span>
          <span class="pj-meta">{{ p.manager ?? 'Chưa có quản lý' }} · {{ p.done_items }}/{{ p.items }} việc xong · {{ dueLabel(today, p.due_date) }}</span>
          <span class="pj-bar" role="progressbar" :aria-valuenow="p.progress" aria-valuemin="0" aria-valuemax="100" :aria-label="`Tiến độ ${p.progress}%`"><i :style="{ width: `${p.progress}%` }" /></span>
          <span class="pj-foot">
            <span class="pj-pct">{{ p.progress }}%</span>
            <span v-if="p.next_milestone">Mốc kế tiếp: {{ p.next_milestone.title }} ({{ p.next_milestone.due }})</span>
            <span v-else>Không còn mốc mở</span>
            <span v-if="p.late_milestones > 0" class="flag bad">{{ p.late_milestones }} mốc chậm</span>
            <span v-if="p.high_risks > 0" class="flag bad">{{ p.high_risks }} rủi ro cao</span>
          </span>
        </button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.bstat.bad dd { color: var(--color-semantic-danger-text); }
.pj-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-12); grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr)); }
.pj-card { display: flex; flex-direction: column; gap: var(--space-8); width: 100%; text-align: left; border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); background: var(--color-surface-page); padding: var(--space-12) var(--space-16); font: inherit; cursor: pointer; }
.pj-card:hover { border-color: var(--color-border-medium); }
.pj-card:focus-visible { outline: 2px solid var(--color-brand-primary-strong); outline-offset: 2px; }
.pj-top { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--space-8); }
.pj-title { font-size: var(--font-size-15); color: var(--color-text-strong); overflow-wrap: anywhere; }
.pj-meta { font-size: var(--font-size-13); color: var(--color-text-subtle); }
.pj-bar { display: block; height: var(--space-6); background: var(--color-border-subtle); border-radius: var(--radius-card); overflow: hidden; }
.pj-bar i { display: block; height: 100%; background: var(--color-brand-primary-strong); }
.pj-foot { display: flex; flex-wrap: wrap; gap: var(--space-4) var(--space-12); font-size: var(--font-size-13); color: var(--color-text-body); align-items: center; }
.pj-pct { font-weight: var(--font-weight-bold); color: var(--color-text-strong); font-variant-numeric: tabular-nums; }
.flag.bad { color: var(--color-semantic-danger-text); }
</style>
