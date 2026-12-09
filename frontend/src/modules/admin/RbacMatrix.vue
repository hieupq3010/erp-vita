<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { callMethod, callRead } from '../../core/api'
import { describeError } from '../../core/apiError'
import { loadSession } from '../../core/session'
import BaseConfirmModal from '../../design-system/BaseConfirmModal.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { fromGrants, hasScope, isSensitive, moduleGrantCount, sameGrants, toGrants, toggleScope, type Grant, type GrantMap } from './rbacLogic'

interface Overview {
  positions: { name: string; grants: number }[]
  templates: string[]
  actions: string[]
  scopes: string[]
  modules: string[]
}

const CORE = 'vita_erp.vita_core.frappe_api.'
const READ = 'vita_erp.vita_core.matrix_read_api.'
const SCOPE_LABEL: Readonly<Record<string, string>> = {
  OWN_ONLY: 'Của mình',
  DEPARTMENT: 'Phòng ban',
  APPROVER_QUEUE: 'Hàng đợi duyệt',
  BRANCH_WAREHOUSE: 'Chi nhánh / kho',
  COMPANY_ALL: 'Toàn công ty',
}

const overview = ref<Overview | null>(null)
const position = ref('')
const module = ref('mod_core')
const saved = ref<GrantMap>(new Map())
const draft = ref<GrantMap>(new Map())
const template = ref('')
const error = ref<string | null>(null)
const busy = ref(false)
const confirmApply = ref(false)

const dirty = computed(() => !sameGrants(saved.value, draft.value))
const sensitive = computed(() => toGrants(draft.value).some((g) => g.scopes.some((s) => isSensitive(g.action, s))))

async function loadOverview(): Promise<void> {
  try {
    overview.value = await callRead<Overview>(`${READ}matrix_overview`)
    if (position.value === '' && overview.value.positions[0]) await pick(overview.value.positions[0].name)
  } catch (e) {
    error.value = describeError(e, 'Chỉ System Manager được xem ma trận phân quyền.')
  }
}

async function pick(name: string): Promise<void> {
  position.value = name
  try {
    const r = await callRead<{ grants: Grant[] }>(`${READ}position_matrix`, { position: name })
    saved.value = fromGrants(r.grants)
    draft.value = fromGrants(r.grants)
    error.value = null
  } catch (e) {
    error.value = describeError(e, 'Không tải được quyền của vị trí.')
  }
}

function toggle(action: string, scope: string): void {
  draft.value = toggleScope(draft.value, module.value, action, scope)
}

async function save(): Promise<void> {
  busy.value = true
  try {
    await callMethod(`${CORE}upsert_position_role_matrix`, { position: position.value, grants_json: JSON.stringify(toGrants(draft.value)) })
    toastOk(`Đã lưu quyền cho ${position.value}`)
    await pick(position.value)
    await loadOverview()
    await loadSession()
  } catch (e) {
    toastError(describeError(e, 'Không lưu được ma trận.'))
  } finally {
    busy.value = false
  }
}

async function applyTemplate(): Promise<void> {
  confirmApply.value = false
  busy.value = true
  try {
    await callMethod(`${CORE}apply_position_template`, { position: position.value, template: template.value })
    toastOk(`Đã áp mẫu ${template.value} cho ${position.value}`)
    await pick(position.value)
    await loadOverview()
  } catch (e) {
    toastError(describeError(e, 'Không áp được mẫu quyền.'))
  } finally {
    busy.value = false
  }
}

onMounted(() => void loadOverview())
</script>

<template>
  <div class="bpage" style="max-width: none" data-testid="rbac-matrix">
    <BasePageHeader title="Phân quyền theo vị trí" subtitle="Vị trí × module × hành động × phạm vi dữ liệu. Mặc định từ chối; lưu ngay vào cơ sở dữ liệu và có hiệu lực sau khi tải lại phiên." />
    <p v-if="error" class="bnote error" role="alert">{{ error }}</p>
    <div v-if="overview" class="rbac">
      <nav class="rbac-positions" aria-label="Vị trí">
        <h3 class="blabel">Vị trí</h3>
        <button v-for="p in overview.positions" :key="p.name" type="button" class="bchip" :aria-pressed="p.name === position" @click="pick(p.name)">{{ p.name }} <small>({{ p.grants }})</small></button>
      </nav>
      <div class="rbac-main">
        <div class="bfilter" role="group" aria-label="Mẫu quyền">
          <label class="hint" for="rb-tpl">Áp mẫu quyền</label>
          <select id="rb-tpl" v-model="template"><option value="">Chọn mẫu…</option><option v-for="t in overview.templates" :key="t" :value="t">{{ t }}</option></select>
          <button type="button" class="bbtn" :disabled="template === '' || busy || position === ''" @click="confirmApply = true">Áp mẫu</button>
          <span class="bfilter-spacer" />
          <button type="button" class="bbtn primary" :disabled="!dirty || busy" data-testid="rbac-save" @click="save">Lưu quyền</button>
        </div>
        <p v-if="sensitive" class="bnote" role="status">Có quyền nhạy cảm ở phạm vi Toàn công ty. Kiểm tra kỹ trước khi lưu.</p>
        <div class="rbac-grid">
          <ul class="rbac-modules" aria-label="Module">
            <li v-for="m in overview.modules" :key="m">
              <button type="button" class="bchip" :aria-pressed="m === module" @click="module = m"><code>{{ m }}</code> <small>({{ moduleGrantCount(draft, m) }})</small></button>
            </li>
          </ul>
          <div class="btable-wrap">
            <table class="btable">
              <caption class="visually-hidden">Quyền của {{ position }} trên {{ module }}</caption>
              <thead><tr><th scope="col">Hành động</th><th v-for="s in overview.scopes" :key="s" scope="col">{{ SCOPE_LABEL[s] ?? s }}</th></tr></thead>
              <tbody>
                <tr v-for="a in overview.actions" :key="a">
                  <th scope="row"><code>{{ a }}</code></th>
                  <td v-for="s in overview.scopes" :key="s">
                    <input type="checkbox" :checked="hasScope(draft, module, a, s)" :aria-label="`${a} · ${SCOPE_LABEL[s] ?? s}`" @change="toggle(a, s)" />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
    <BaseConfirmModal :open="confirmApply" title="Áp mẫu quyền" :message="`Mẫu “${template}” sẽ thay toàn bộ quyền hiện có của “${position}”.`" confirm-label="Áp mẫu" @confirm="applyTemplate" @cancel="confirmApply = false" />
  </div>
</template>

<style scoped>
.rbac { display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: var(--space-16); }
.rbac-positions { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-6); }
.rbac-grid { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: var(--space-12); }
.rbac-modules { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-4); align-items: flex-start; }
@media (max-width: 1280px) { .rbac-grid { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 768px) { .rbac { grid-template-columns: minmax(0, 1fr); } }
</style>
