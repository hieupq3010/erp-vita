<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { session } from '../../core/session'
import BaseDataTable, { type TableColumn } from '../../design-system/BaseDataTable.vue'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BaseIcon from '../../design-system/BaseIcon.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseSlideOverDrawer from '../../design-system/BaseSlideOverDrawer.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { usePageAction } from '../../design-system/shellState'
import { toastError, toastOk } from '../../design-system/toast'
import { fetchPositionOptions, fetchRuleVersions, saveRule } from './api'
import { buildDefinition, describeRule, emptyForm, formFromVersion, GATE_OPS, isRuleKind, metricsOf, RULE_KIND_LABEL, RULE_KINDS, showRate, showTiers, validateForm, type RuleForm } from './ruleForm'
import SimulateFrame from './SimulateFrame.vue'
import type { RuleVersion } from './types'

const COLUMNS: TableColumn[] = [
  { key: 'code', label: 'Mã quy tắc' },
  { key: 'kindLabel', label: 'Loại' },
  { key: 'summary', label: 'Cách tính' },
  { key: 'effective_from', label: 'Hiệu lực từ' },
  { key: 'positionsText', label: 'Vị trí áp dụng' },
  { key: 'state', label: 'Trạng thái' },
]
const today = (): string => new Date().toISOString().slice(0, 10)

const rules = ref<RuleVersion[]>([])
const positions = ref<string[]>([])
const loading = ref(true)
const forbidden = ref<string | null>(null)
const q = ref('')
const drawer = ref(false)
const fromExisting = ref(false)
const form = ref<RuleForm>(emptyForm(today()))
const errors = ref<Record<string, string>>({})
const saving = ref(false)

const mayWrite = computed(() => session.data !== null && can(session.data, 'mod_hrm_comp', 'write'))
const rows = computed(() => {
  const needle = q.value.trim().toLowerCase()
  return rules.value
    .filter((r) => needle === '' || `${r.code} ${r.metric}`.toLowerCase().includes(needle))
    .map((r) => ({ ...r, kindLabel: isRuleKind(r.kind) ? RULE_KIND_LABEL[r.kind] : r.kind, summary: describeRule(r), positionsText: r.positions.join(', ') || 'Mọi vị trí', state: r.in_effect ? 'in' : 'future' }))
})
const draft = computed(() => (Object.keys(validateForm(form.value)).length === 0 ? buildDefinition(form.value) : null))
const draftMetrics = computed(() => metricsOf(form.value))
const pageMetrics = computed(() => [...new Set(rules.value.flatMap((r) => metricsOf(formFromVersion(r, today()))))].sort())

async function load(): Promise<void> {
  loading.value = true
  try {
    ;[rules.value, positions.value] = await Promise.all([fetchRuleVersions(), fetchPositionOptions().catch(() => [])])
  } catch (e) {
    if (isForbidden(e)) forbidden.value = e.code
    else toastError(describeError(e, 'Không tải được quy tắc lương.'))
  } finally {
    loading.value = false
  }
}

function startNew(): void {
  form.value = emptyForm(today())
  fromExisting.value = false
  errors.value = {}
  drawer.value = true
}
function edit(r: RuleVersion): void {
  form.value = formFromVersion(r, today())
  fromExisting.value = true
  errors.value = {}
  drawer.value = true
}

async function save(): Promise<void> {
  errors.value = validateForm(form.value)
  if (Object.keys(errors.value).length > 0) return
  saving.value = true
  try {
    const r = await saveRule(buildDefinition(form.value))
    toastOk(`Đã lưu quy tắc ${r.rule_key}. Bản cũ vẫn giữ nguyên để đối soát.`)
    drawer.value = false
    await load()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được quy tắc.'))
  } finally {
    saving.value = false
  }
}

const togglePosition = (p: string): void => {
  const set = new Set(form.value.positions)
  if (set.has(p)) set.delete(p)
  else set.add(p)
  form.value.positions = [...set].sort()
}
const addGate = (): void => void form.value.gates.push({ metric: '', op: '>=', value: '' })
const addTier = (): void => void form.value.tiers.push({ upto: '', value: '' })

if (mayWrite.value) usePageAction({ label: 'Tạo quy tắc', run: startNew })
onMounted(() => void load())
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="rule-config">
    <BasePageHeader eyebrow="Nhân sự" title="Quy tắc lương thưởng" subtitle="Cấu hình công thức tính thưởng theo vị trí, có hiệu lực theo ngày. Sửa quy tắc tạo bản mới, bản cũ giữ nguyên để đối soát." />
    <BaseFilterBar v-model:search="q" placeholder="Tìm theo mã hoặc chỉ tiêu…">
      <template #end><span class="hint">{{ rows.length }} phiên bản</span></template>
    </BaseFilterBar>
    <BaseDataTable :columns="COLUMNS" :rows="rows" :row-key="(r) => r.rule_key" :loading="loading" clickable empty-title="Chưa có quy tắc nào" empty-text="Bấm Tạo quy tắc để cấu hình công thức đầu tiên." @row-click="(r) => edit(r as unknown as RuleVersion)">
      <template #cell-state="{ row }"><BaseStatusPill :label="row.state === 'in' ? 'Đang hiệu lực' : 'Chưa hiệu lực'" :tone="row.state === 'in' ? 'success' : 'info'" /></template>
    </BaseDataTable>

    <SimulateFrame id="sim-page" :draft="null" :metric-names="pageMetrics" :positions="positions" />

    <BaseSlideOverDrawer :open="drawer" :title="fromExisting ? `Sửa quy tắc ${form.code}` : 'Tạo quy tắc mới'" @close="drawer = false">
      <p v-if="fromExisting" class="bnote">Lưu sẽ tạo phiên bản mới theo ngày hiệu lực. Phần cấu hình nâng cao của bản cũ (nếu có) được giữ nguyên.</p>
      <form id="rule-form" class="bform" novalidate @submit.prevent="save">
        <div class="bfield">
          <label for="rf-code">Mã quy tắc</label>
          <input id="rf-code" v-model="form.code" autocomplete="off" :readonly="fromExisting" spellcheck="false" data-testid="rule-code" />
          <span v-if="errors['code']" class="err" role="alert">{{ errors['code'] }}</span>
        </div>
        <div class="bfield">
          <label for="rf-eff">Hiệu lực từ</label>
          <input id="rf-eff" v-model="form.effective_from" type="date" data-testid="rule-effective" />
          <span v-if="errors['effective_from']" class="err" role="alert">{{ errors['effective_from'] }}</span>
        </div>
        <div class="bfield">
          <label for="rf-kind">Loại</label>
          <select id="rf-kind" v-model="form.kind" data-testid="rule-kind"><option v-for="k in RULE_KINDS" :key="k" :value="k">{{ RULE_KIND_LABEL[k] }}</option></select>
        </div>
        <div v-if="form.kind !== 'FIXED'" class="bfield">
          <label for="rf-metric">Chỉ tiêu tính</label>
          <input id="rf-metric" v-model="form.metric" autocomplete="off" placeholder="VD: doanh_thu" spellcheck="false" data-testid="rule-metric" />
          <span v-if="errors['metric']" class="err" role="alert">{{ errors['metric'] }}</span>
        </div>
        <div v-if="showRate(form.kind)" class="bfield">
          <label for="rf-rate">{{ form.kind === 'PERCENT' ? 'Tỷ lệ (%)' : 'Số tiền (đ)' }}</label>
          <input id="rf-rate" v-model="form.rate" inputmode="decimal" autocomplete="off" data-testid="rule-rate" />
          <span v-if="errors['rate']" class="err" role="alert">{{ errors['rate'] }}</span>
        </div>
        <div class="bfield">
          <label for="rf-floor">Sàn (đ, tùy chọn)</label>
          <input id="rf-floor" v-model="form.floor" inputmode="decimal" autocomplete="off" />
          <span v-if="errors['floor']" class="err" role="alert">{{ errors['floor'] }}</span>
        </div>
        <div class="bfield">
          <label for="rf-cap">Trần (đ, tùy chọn)</label>
          <input id="rf-cap" v-model="form.cap" inputmode="decimal" autocomplete="off" />
          <span v-if="errors['cap']" class="err" role="alert">{{ errors['cap'] }}</span>
        </div>
        <div class="bfield full">
          <span class="plabel">Vị trí áp dụng (không chọn = mọi vị trí)</span>
          <div class="bchips" role="group" aria-label="Vị trí áp dụng">
            <button v-for="p in positions" :key="p" type="button" class="bchip" :aria-pressed="form.positions.includes(p)" @click="togglePosition(p)">{{ p }}</button>
          </div>
        </div>

        <div v-if="showTiers(form.kind)" class="bfield full">
          <span class="plabel">{{ form.kind === 'TIERED' ? 'Bậc lũy tiến (tỷ lệ %)' : 'Mốc thưởng (số tiền đ)' }}</span>
          <div v-for="(t, i) in form.tiers" :key="i" class="row">
            <input v-model="t.upto" inputmode="decimal" :aria-label="`Bậc ${i + 1}: cận trên`" :placeholder="i === form.tiers.length - 1 ? 'Không giới hạn' : 'Đến (đ)'" />
            <input v-model="t.value" inputmode="decimal" :aria-label="`Bậc ${i + 1}: giá trị`" :placeholder="form.kind === 'TIERED' ? '%' : 'Số tiền'" />
            <button type="button" class="bbtn" :aria-label="`Xóa bậc ${i + 1}`" @click="form.tiers.splice(i, 1)"><BaseIcon name="remove" :size="16" /></button>
          </div>
          <button type="button" class="bbtn" data-testid="rule-add-tier" @click="addTier"><BaseIcon name="create" :size="16" />Thêm bậc</button>
          <span v-if="errors['tiers']" class="err" role="alert">{{ errors['tiers'] }}</span>
        </div>

        <div class="bfield full">
          <span class="plabel">Điều kiện nhận (tất cả phải đúng, sai thì không được thưởng)</span>
          <div v-for="(g, i) in form.gates" :key="i" class="row g3">
            <input v-model="g.metric" :aria-label="`Điều kiện ${i + 1}: chỉ tiêu`" placeholder="Chỉ tiêu" />
            <select v-model="g.op" :aria-label="`Điều kiện ${i + 1}: so sánh`"><option v-for="o in GATE_OPS" :key="o" :value="o">{{ o }}</option></select>
            <input v-model="g.value" inputmode="decimal" :aria-label="`Điều kiện ${i + 1}: giá trị`" placeholder="Giá trị" />
            <button type="button" class="bbtn" :aria-label="`Xóa điều kiện ${i + 1}`" @click="form.gates.splice(i, 1)"><BaseIcon name="remove" :size="16" /></button>
            <span v-if="errors[`gate${i}`]" class="err" role="alert">{{ errors[`gate${i}`] }}</span>
          </div>
          <button type="button" class="bbtn" data-testid="rule-add-gate" @click="addGate"><BaseIcon name="create" :size="16" />Thêm điều kiện</button>
        </div>
      </form>

      <SimulateFrame id="sim-drawer" :draft="draft" :metric-names="draftMetrics" :positions="positions" />
      <p v-if="!draft" class="bnote warn">Hoàn thiện form để mô phỏng kèm quy tắc đang soạn; hiện chỉ tính các quy tắc đã lưu.</p>

      <template #footer>
        <button type="button" class="bbtn" @click="drawer = false">Đóng</button>
        <button v-if="mayWrite" type="submit" form="rule-form" class="bbtn primary" :disabled="saving" data-testid="rule-save"><BaseIcon name="save" :size="16" />Lưu quy tắc</button>
      </template>
    </BaseSlideOverDrawer>
  </div>
</template>

<style scoped>
.plabel { font-size: var(--font-size-12); color: var(--color-text-tertiary); font-weight: var(--font-weight-medium); }
.row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto; gap: var(--space-6); align-items: center; margin-bottom: var(--space-6); }
.row.g3 { grid-template-columns: minmax(0, 1.4fr) 76px minmax(0, 1fr) auto; }
.row .err { grid-column: 1 / -1; }
.row input, .row select { font: inherit; font-size: var(--font-size-13); padding: var(--space-4) var(--space-8); min-height: 34px; border: 1px solid var(--color-border-input); border-radius: var(--radius-input); background: var(--v-bg-page); min-width: 0; }
.bfield > .bbtn { align-self: flex-start; }
.hint { color: var(--color-text-muted); font-size: var(--font-size-12); }
</style>
