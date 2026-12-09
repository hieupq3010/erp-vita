<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'
import { loadSession } from '../../core/session'
import { fetchParitySettings, setCoreModule, setParityModule, setParitySubFeature } from './parity_api'
import {
  effectiveState,
  metaOf,
  missingDeps,
  modulesByCategory,
  PARITY_KEYS,
  validateToggle,
  type ParitySettingsState,
} from './parity_settings'

interface PendingDeps {
  readonly module: string
  readonly deps: readonly string[]
}
interface PendingCascade {
  readonly module: string
  readonly dependents: readonly string[]
}

const state = ref<ParitySettingsState | null>(null)
const error = ref<string | null>(null)
const forbidden = ref(false)
const busy = ref(false)
const pendingDeps = ref<PendingDeps | null>(null)
const pendingCascade = ref<PendingCascade | null>(null)

const groups = modulesByCategory()
const effective = computed(() => (state.value ? effectiveState(state.value.requested, state.value.core_effective) : {}))

const label = (key: string): string => (PARITY_KEYS.includes(key) ? metaOf(key).label : key)
const labels = (keys: readonly string[]): string => keys.map(label).join(', ')

async function run(fn: () => Promise<ParitySettingsState | undefined>): Promise<void> {
  busy.value = true
  error.value = null
  try {
    const next = await fn()
    if (next) state.value = next
    await loadSession()
  } catch (e) {
    forbidden.value = isForbidden(e)
    error.value = describeError(e, 'Không đổi được cấu hình module.')
  } finally {
    busy.value = false
  }
}

async function toggle(module: string, enable: boolean): Promise<void> {
  const s = state.value
  if (!s) return
  pendingDeps.value = null
  pendingCascade.value = null
  const check = validateToggle(s.requested, s.core_effective, module, enable)
  if (!check.ok && check.kind === 'missing_deps') {
    pendingDeps.value = { module, deps: check.modules }
    return
  }
  if (!check.ok) {
    pendingCascade.value = { module, dependents: check.modules }
    return
  }
  await run(() => setParityModule(module, enable))
}

async function confirmEnableWithDeps(): Promise<void> {
  const p = pendingDeps.value
  if (!p) return
  pendingDeps.value = null
  await run(async () => {
    for (const d of p.deps) {
      if (PARITY_KEYS.includes(d)) await setParityModule(d, true)
      else await setCoreModule(d, true)
    }
    return setParityModule(p.module, true)
  })
}

async function confirmCascade(): Promise<void> {
  const p = pendingCascade.value
  if (!p) return
  pendingCascade.value = null
  await run(() => setParityModule(p.module, false, true))
}

async function toggleSub(module: string, feature: string, enable: boolean): Promise<void> {
  await run(() => setParitySubFeature(module, feature, enable))
}

const isRequested = (key: string): boolean => state.value?.requested[key] === true
const isEffective = (key: string): boolean => effective.value[key] === true
const isSub = (module: string, feature: string): boolean => state.value?.sub_features[module]?.[feature] === true
const hiddenBy = (key: string): string[] => (state.value && isRequested(key) && !isEffective(key) ? missingDeps(state.value.requested, state.value.core_effective, key) : [])

onMounted(() =>
  run(async () => fetchParitySettings()),
)
</script>

<template>
  <section class="card parity-settings" aria-labelledby="parity-h" data-testid="parity-settings">
    <h1 id="parity-h">Module mở rộng</h1>
    <p class="hint">Tắt module không xoá dữ liệu: API trả 403 ERR_MODULE_DISABLED, menu và route bị ẩn.</p>
    <p v-if="error" class="state error" role="alert" data-testid="parity-error">{{ error }}</p>
    <p v-if="forbidden" class="state error" role="alert">Bạn không có quyền đổi cấu hình module.</p>

    <div v-if="pendingDeps" class="notice warn" role="alertdialog" aria-label="Thiếu module phụ thuộc" data-testid="parity-dep-warning">
      <p>
        <strong>{{ label(pendingDeps.module) }}</strong> cần bật trước: <span data-testid="parity-dep-list">{{ labels(pendingDeps.deps) }}</span>.
      </p>
      <button type="button" class="btn primary" data-testid="parity-dep-confirm" @click="confirmEnableWithDeps">Bật kèm phụ thuộc</button>
      <button type="button" class="btn" data-testid="parity-dep-cancel" @click="pendingDeps = null">Hủy</button>
    </div>

    <div v-if="pendingCascade" class="notice warn" role="alertdialog" aria-label="Xác nhận tắt dây chuyền" data-testid="parity-cascade-warning">
      <p>
        Tắt <strong>{{ label(pendingCascade.module) }}</strong> sẽ tắt luôn: <span data-testid="parity-cascade-list">{{ labels(pendingCascade.dependents) }}</span>.
      </p>
      <button type="button" class="btn primary" data-testid="parity-cascade-confirm" @click="confirmCascade">Tắt tất cả</button>
      <button type="button" class="btn" data-testid="parity-cascade-cancel" @click="pendingCascade = null">Hủy</button>
    </div>

    <p v-if="!state && !error" role="status">Đang tải...</p>
    <template v-if="state">
      <section v-for="g in groups" :key="g.category" class="group" :aria-labelledby="`grp-${g.category}`" :data-testid="`parity-group-${g.category}`">
        <h2 :id="`grp-${g.category}`">{{ g.category }}</h2>
        <ul class="module-list">
          <li v-for="m in g.modules" :key="m.key" class="module-row" :data-testid="`parity-row-${m.key}`">
            <div class="module-main">
              <div>
                <strong>{{ m.label }}</strong>
                <span class="badge" :class="{ on: isEffective(m.key) }" :data-testid="`parity-state-${m.key}`">{{ isEffective(m.key) ? 'Bật' : 'Tắt' }}</span>
              </div>
              <p class="hint">{{ m.description }}</p>
              <p v-if="m.dependsOn.length > 0" class="hint">Phụ thuộc: {{ labels(m.dependsOn) }}</p>
              <p v-if="hiddenBy(m.key).length > 0" class="state warn" :data-testid="`parity-hidden-${m.key}`">
                Đã bật nhưng đang ẩn vì thiếu: {{ labels(hiddenBy(m.key)) }}.
              </p>
            </div>
            <button
              type="button"
              class="switch"
              role="switch"
              :aria-checked="isRequested(m.key)"
              :aria-label="`Bật/tắt ${m.label}`"
              :disabled="busy"
              :data-testid="`parity-toggle-${m.key}`"
              @click="toggle(m.key, !isRequested(m.key))"
            >
              {{ isRequested(m.key) ? 'ON' : 'OFF' }}
            </button>
            <fieldset v-if="m.subFeatures.length > 0 && isRequested(m.key)" class="subs" :data-testid="`parity-subs-${m.key}`">
              <legend class="visually-hidden">Tính năng con của {{ m.label }}</legend>
              <label v-for="f in m.subFeatures" :key="f.key" class="sub">
                <input
                  type="checkbox"
                  :checked="isSub(m.key, f.key)"
                  :disabled="busy"
                  :data-testid="`parity-sub-${m.key}-${f.key}`"
                  @change="toggleSub(m.key, f.key, ($event.target as HTMLInputElement).checked)"
                />
                {{ f.label }}
              </label>
            </fieldset>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<style scoped>
.group { margin-block: var(--space-4, 1rem); }
.module-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-2, 0.5rem); }
.module-row {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: var(--space-2, 0.5rem);
  padding: var(--space-3, 0.75rem);
  border: 1px solid var(--color-border-default);
  border-radius: 6px;
  background: var(--color-surface-page);
}
.module-main p { margin: 2px 0; color: var(--color-text-secondary); }
.subs { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: var(--space-3, 0.75rem); border: 0; padding: 0; margin: 0; }
.sub { display: inline-flex; gap: 6px; align-items: center; color: var(--color-text-body); }
.notice { padding: var(--space-3, 0.75rem); border: 1px solid var(--color-semantic-warning-border); background: var(--color-semantic-warning-bg); border-radius: 6px; margin-block: var(--space-2, 0.5rem); }
.state.warn { color: var(--color-semantic-warning); }
@media (max-width: 767px) {
  .module-row { grid-template-columns: 1fr; }
}
</style>
