<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import GanttChart from './GanttChart.vue'
import {
  addRisk, decideExtension, dueLabel, fetchDetail, ITEM_STATUS_LABEL, openProjectChannel, requestExtension, RISK_LEVEL_LABEL, RISK_STATUS_LABEL, setRiskStatus,
  type Milestone, type ProjectDetail, type Risk,
} from './portfolio'
import { COLUMN_LABEL, COLUMN_ORDER } from './logic'

type Tab = 'tasks' | 'wbs' | 'gantt' | 'milestones' | 'risks'
const TABS: readonly { id: Tab; label: string }[] = [
  { id: 'tasks', label: 'Bảng việc' }, { id: 'wbs', label: 'WBS' }, { id: 'gantt', label: 'Gantt' },
  { id: 'milestones', label: 'Mốc' }, { id: 'risks', label: 'Rủi ro' },
]
const route = useRoute()
const router = useRouter()
const name = computed(() => String(route.params['name'] ?? ''))
const tab = ref<Tab>('tasks')
const data = ref<ProjectDetail | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const forbidden = ref<string | null>(null)
const busy = ref(false)
const mineOnly = ref(false)
const today = new Date()

const canWrite = computed(() => session.data !== null && can(session.data, 'mod_projects', 'write'))
const me = computed(() => session.data?.user ?? '')
const items = computed(() => (data.value?.board.items ?? []).filter((i) => !mineOnly.value || i.assignee === me.value || i.assigned_by === me.value))
const byColumn = computed(() => COLUMN_ORDER.map((c) => ({ id: c, label: COLUMN_LABEL[c], rows: items.value.filter((i) => i.column === c) })))

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    data.value = await fetchDetail(name.value)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được dự án.')
  } finally {
    loading.value = false
  }
}
onMounted(() => void load())
watch(name, () => void load())

async function run(fn: () => Promise<unknown>, ok: string, fallback: string): Promise<boolean> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    await load()
    return true
  } catch (e) {
    toastError(describeError(e, fallback))
    return false
  } finally {
    busy.value = false
  }
}

// ---- Rủi ro
const riskOpen = ref(false)
const risk = ref({ title: '', probability: 3, impact: 3, mitigation: '' })
async function saveRisk(): Promise<void> {
  if (risk.value.title.trim() === '') return void toastError('Nhập tên rủi ro.')
  const ok = await run(() => addRisk(name.value, risk.value.title.trim(), risk.value.probability, risk.value.impact, risk.value.mitigation.trim()), 'Đã thêm rủi ro.', 'Không thêm được rủi ro.')
  if (ok) {
    riskOpen.value = false
    risk.value = { title: '', probability: 3, impact: 3, mitigation: '' }
  }
}
const riskAction = (r: Risk, to: string): Promise<boolean> => run(() => setRiskStatus(r.name, to), 'Đã cập nhật rủi ro.', 'Không đổi được trạng thái rủi ro.')
const RISK_VERB: Readonly<Record<string, string>> = { Mitigating: 'Đang xử lý', Closed: 'Đóng rủi ro', Open: 'Mở lại' }

// ---- Đổi mốc
const msOpen = ref<Milestone | null>(null)
const ms = ref({ due: '', reason: '' })
const decide = ref<{ m: Milestone; approve: boolean } | null>(null)
function openMs(m: Milestone, suggest = false): void {
  msOpen.value = m
  const s = suggest ? m.suggestion : null
  ms.value = { due: s?.new_due ?? m.due_date ?? '', reason: s?.reason ?? '' }
}
async function openChat(): Promise<void> {
  busy.value = true
  try {
    const r = await openProjectChannel(name.value)
    await router.push(`/vita/chat/${r.channel}`)
  } catch (e) {
    toastError(describeError(e, 'Không mở được kênh chat dự án.'))
  } finally {
    busy.value = false
  }
}
async function sendMs(): Promise<void> {
  const m = msOpen.value
  if (m === null) return
  if (ms.value.due === '' || ms.value.reason.trim() === '') return void toastError('Nhập hạn mới và lý do.')
  const ok = await run(() => requestExtension(m.name, ms.value.due, ms.value.reason.trim()), 'Đã gửi yêu cầu đổi mốc.', 'Không gửi được yêu cầu đổi mốc.')
  if (ok) msOpen.value = null
}
async function confirmDecide(): Promise<void> {
  const d = decide.value
  if (d === null) return
  await run(() => decideExtension(d.m.name, d.approve), d.approve ? 'Đã duyệt đổi mốc.' : 'Đã từ chối đổi mốc.', 'Không xử lý được yêu cầu.')
  decide.value = null
}
const tone = (s: string): 'success' | 'warning' | 'neutral' => (s === 'Completed' ? 'success' : s === 'Pending Review' ? 'warning' : 'neutral')
const levelTone = (l: Risk['level']): 'danger' | 'warning' | 'neutral' => (l === 'high' ? 'danger' : l === 'medium' ? 'warning' : 'neutral')
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="project-detail">
    <BasePageHeader eyebrow="Dự án" :title="data?.project.title ?? 'Dự án'" :subtitle="data ? `${data.project.manager ?? 'Chưa có quản lý'} · ${dueLabel(today, data.project.due_date)}` : ''">
      <template #actions>
        <button v-if="data" type="button" class="bbtn" data-testid="project-chat" :disabled="busy" @click="openChat">Kênh chat</button>
        <router-link class="bbtn" to="/vita/projects/portfolio">Danh mục dự án</router-link>
      </template>
    </BasePageHeader>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading && !data" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 28px; margin-bottom: 8px" /></div>
    <template v-else-if="data">
      <h2 class="pd-title">{{ data.project.title }}</h2>
      <dl class="bstats">
        <div class="bstat"><dt>Tiến độ</dt><dd>{{ data.project.progress }}%</dd></div>
        <div class="bstat"><dt>Việc</dt><dd>{{ data.board.items.length }}</dd></div>
        <div class="bstat"><dt>Mốc chậm</dt><dd :class="{ bad: data.milestones.some((m) => m.late) }">{{ data.milestones.filter((m) => m.late).length }}</dd></div>
        <div class="bstat"><dt>Rủi ro mở</dt><dd>{{ data.risks.filter((r) => r.status !== 'Closed').length }}</dd></div>
      </dl>
      <p class="sub" data-testid="project-people">Quản lý: {{ data.project.manager || '—' }} · Bảo trợ: {{ data.project.sponsor || '—' }} · {{ data.project.members.length }} thành viên</p>
      <p v-if="data.project.description" class="pd-desc">{{ data.project.description }}</p>

      <div class="btabs" role="tablist" aria-label="Nội dung dự án">
        <button v-for="t in TABS" :id="`tab-${t.id}`" :key="t.id" type="button" role="tab" class="btab" :aria-selected="tab === t.id" :aria-controls="`pn-${t.id}`" @click="tab = t.id">{{ t.label }}</button>
      </div>

      <section v-if="tab === 'tasks'" id="pn-tasks" role="tabpanel" aria-labelledby="tab-tasks">
        <label class="bcheck"><input v-model="mineOnly" type="checkbox" /> Chỉ việc của tôi</label>
        <div class="pd-lanes">
          <section v-for="c in byColumn" :key="c.id" class="pd-lane" :aria-label="c.label">
            <h3>{{ c.label }} <span>{{ c.rows.length }}</span></h3>
            <article v-for="i in c.rows" :key="i.name" class="pd-item">
              <strong>{{ i.title }}</strong>
              <span class="sub">{{ i.assignee ?? 'Chưa gán' }}<template v-if="i.due_date"> · hạn {{ i.due_date }}</template></span>
              <span v-if="i.overdue" class="sub bad">Quá hạn</span>
              <span class="pd-bar" role="progressbar" :aria-valuenow="i.progress" aria-valuemin="0" aria-valuemax="100" :aria-label="`Tiến độ ${i.progress}%`"><i :style="{ width: `${i.progress}%` }" /></span>
            </article>
            <p v-if="c.rows.length === 0" class="sub">Trống</p>
          </section>
        </div>
      </section>

      <section v-else-if="tab === 'wbs'" id="pn-wbs" role="tabpanel" aria-labelledby="tab-wbs">
        <div v-if="data.wbs.length === 0" class="bempty"><strong>Chưa có cấu trúc việc</strong>Tạo dự án từ mẫu để có WBS.</div>
        <ul v-else class="wbs" data-testid="wbs">
          <li v-for="r in data.wbs" :key="r.name" :class="{ grp: r.is_group }" :style="{ paddingLeft: `calc(var(--space-16) * ${r.depth})` }">
            <span class="code">{{ r.code }}</span>
            <span class="ttl">{{ r.title }}<em v-if="r.is_milestone"> · Mốc</em></span>
            <BaseStatusPill :label="ITEM_STATUS_LABEL[r.status] ?? r.status" :tone="tone(r.status)" />
            <span class="pct">{{ r.progress }}%</span>
          </li>
        </ul>
      </section>

      <section v-else-if="tab === 'gantt'" id="pn-gantt" role="tabpanel" aria-labelledby="tab-gantt"><GanttChart :gantt="data.gantt" /></section>

      <section v-else-if="tab === 'milestones'" id="pn-milestones" role="tabpanel" aria-labelledby="tab-milestones">
        <div v-if="data.milestones.length === 0" class="bempty"><strong>Chưa có mốc</strong>Đánh dấu việc là mốc để theo dõi tại đây.</div>
        <ul v-else class="ms-list">
          <li v-for="m in data.milestones" :key="m.name" class="ms">
            <div class="ms-main">
              <strong>{{ m.title }}</strong>
              <span class="sub" :class="{ bad: m.late }">{{ m.due_date ?? 'Chưa đặt hạn' }} · {{ dueLabel(today, m.due_date) }}<template v-if="m.soon"> · Trong 14 ngày tới</template></span>
              <span v-if="m.deadline_request" class="bnote warn">Yêu cầu đổi mốc sang {{ m.deadline_request.new_due }}: {{ m.deadline_request.reason }}</span>
              <span v-if="m.suggestion && !m.deadline_request" class="bnote warn" data-testid="ms-suggest">Gợi ý đổi mốc sang {{ m.suggestion.new_due }}: {{ m.suggestion.reason }}.
                <button v-if="canWrite" type="button" class="bbtn" @click="openMs(m, true)">Dùng gợi ý</button></span>
            </div>
            <div class="ms-act">
              <BaseStatusPill :label="ITEM_STATUS_LABEL[m.status] ?? m.status" :tone="tone(m.status)" />
              <template v-if="m.deadline_request && m.can_decide && canWrite">
                <button type="button" class="bbtn primary" :disabled="busy" @click="decide = { m, approve: true }">Duyệt</button>
                <button type="button" class="bbtn" :disabled="busy" @click="decide = { m, approve: false }">Từ chối</button>
              </template>
              <button v-else-if="canWrite && !m.deadline_request && m.status !== 'Completed'" type="button" class="bbtn" @click="openMs(m)">Yêu cầu đổi mốc</button>
            </div>
          </li>
        </ul>
      </section>

      <section v-else id="pn-risks" role="tabpanel" aria-labelledby="tab-risks">
        <div class="pd-bar-actions"><button v-if="canWrite" type="button" class="bbtn primary" @click="riskOpen = true">Thêm rủi ro</button></div>
        <div v-if="data.risks.length === 0" class="bempty"><strong>Chưa có rủi ro</strong>Ghi nhận rủi ro để theo dõi xử lý.</div>
        <ul v-else class="rk-list" data-testid="risks">
          <li v-for="r in data.risks" :key="r.name" class="rk">
            <div class="rk-main">
              <strong>{{ r.title }}</strong>
              <span class="sub">Xác suất {{ r.probability }} × tác động {{ r.impact }} = {{ r.score }}<template v-if="r.risk_owner"> · {{ r.risk_owner }}</template></span>
              <span v-if="r.mitigation" class="sub">{{ r.mitigation }}</span>
            </div>
            <div class="rk-act">
              <BaseStatusPill :label="`${RISK_LEVEL_LABEL[r.level]}`" :tone="levelTone(r.level)" />
              <BaseStatusPill :label="RISK_STATUS_LABEL[r.status] ?? r.status" tone="neutral" />
              <button v-for="s in canWrite ? r.next_statuses : []" :key="s" type="button" class="bbtn" :disabled="busy" @click="riskAction(r, s)">{{ RISK_VERB[s] ?? s }}</button>
            </div>
          </li>
        </ul>
      </section>
    </template>

    <BaseSlideOverDrawer :open="riskOpen" title="Thêm rủi ro" @close="riskOpen = false">
      <div class="bform">
        <div class="bfield full"><label for="rk-t">Tên rủi ro</label><input id="rk-t" v-model="risk.title" autocomplete="off" /></div>
        <div class="bfield"><label for="rk-p">Xác suất (1-5)</label><input id="rk-p" v-model.number="risk.probability" type="number" min="1" max="5" /></div>
        <div class="bfield"><label for="rk-i">Tác động (1-5)</label><input id="rk-i" v-model.number="risk.impact" type="number" min="1" max="5" /></div>
        <div class="bfield full"><label for="rk-m">Phương án xử lý</label><textarea id="rk-m" v-model="risk.mitigation" rows="3" /></div>
      </div>
      <template #footer><button type="button" class="bbtn" @click="riskOpen = false">Hủy</button><button type="button" class="bbtn primary" :disabled="busy" @click="saveRisk">Thêm rủi ro</button></template>
    </BaseSlideOverDrawer>

    <BaseSlideOverDrawer :open="msOpen !== null" :title="msOpen ? `Đổi mốc: ${msOpen.title}` : ''" @close="msOpen = null">
      <div class="bform">
        <div class="bfield"><label for="ms-d">Hạn mới</label><input id="ms-d" v-model="ms.due" type="date" /></div>
        <div class="bfield full"><label for="ms-r">Lý do</label><textarea id="ms-r" v-model="ms.reason" rows="3" /></div>
      </div>
      <template #footer><button type="button" class="bbtn" @click="msOpen = null">Hủy</button><button type="button" class="bbtn primary" :disabled="busy" @click="sendMs">Gửi yêu cầu</button></template>
    </BaseSlideOverDrawer>

    <BaseConfirmModal :open="decide !== null" :title="decide?.approve ? 'Duyệt đổi mốc?' : 'Từ chối đổi mốc?'" :message="decide ? `Mốc ${decide.m.title}: ${decide.approve ? 'hạn sẽ chuyển sang ' + (decide.m.deadline_request?.new_due ?? '') : 'giữ nguyên hạn hiện tại'}.` : ''" :confirm-label="decide?.approve ? 'Duyệt' : 'Từ chối'" :busy="busy" @cancel="decide = null" @confirm="confirmDecide" />
  </div>
</template>

<style scoped>
.pd-title { margin: 0 0 var(--space-12); font-size: var(--font-size-20); color: var(--color-text-strong); }
.pd-desc { color: var(--color-text-body); max-width: 70ch; }
.bad { color: var(--color-semantic-danger-text); }
.sub { font-size: var(--font-size-13); color: var(--color-text-subtle); }
.pd-lanes { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-12); margin-top: var(--space-12); }
.pd-lane { background: var(--color-surface-muted); border-radius: var(--radius-card); padding: var(--space-8); display: flex; flex-direction: column; gap: var(--space-8); min-width: 0; }
.pd-lane h3 { margin: 0; font-size: var(--font-size-13); display: flex; justify-content: space-between; }
.pd-item { background: var(--color-surface-page); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-8); display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; overflow-wrap: anywhere; }
.pd-bar { display: block; height: var(--space-4); background: var(--color-border-subtle); border-radius: var(--radius-card); overflow: hidden; }
.pd-bar i { display: block; height: 100%; background: var(--color-brand-primary-strong); }
.wbs { list-style: none; margin: 0; padding: 0; }
.wbs li { display: grid; grid-template-columns: 56px minmax(0, 1fr) auto 48px; align-items: center; gap: var(--space-8); padding: var(--space-8) var(--space-8); border-bottom: 1px solid var(--color-border-subtle); }
.wbs .grp { font-weight: var(--font-weight-medium); background: var(--color-surface-muted); }
.wbs .code { color: var(--color-text-subtle); font-variant-numeric: tabular-nums; }
.wbs .ttl { overflow-wrap: anywhere; }
.wbs em { font-style: normal; color: var(--color-text-subtle); }
.wbs .pct { text-align: right; font-variant-numeric: tabular-nums; }
.ms-list, .rk-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.ms, .rk { display: flex; justify-content: space-between; gap: var(--space-12); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-12); flex-wrap: wrap; }
.ms-main, .rk-main { display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; flex: 1 1 260px; overflow-wrap: anywhere; }
.ms-act, .rk-act { display: flex; flex-wrap: wrap; gap: var(--space-8); align-items: center; }
.pd-bar-actions { display: flex; justify-content: flex-end; margin-bottom: var(--space-8); }
@media (max-width: 1280px) { .pd-lanes { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 768px) {
  .pd-lanes { grid-template-columns: minmax(0, 1fr); }
  .wbs li { grid-template-columns: 44px minmax(0, 1fr) 44px; }
  .wbs li :deep(.bpill) { display: none; }
}
</style>
