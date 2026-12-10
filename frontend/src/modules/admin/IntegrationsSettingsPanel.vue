<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'
import BaseIcon from '../../design-system/BaseIcon.vue'
import type { IconName } from '../../design-system/iconRegistry'
import { fetchIntegrations, setIntegrationMode, testIntegration } from './integrations_api'
import {
  canTest,
  isModuleOff,
  keyProgress,
  latencyText,
  modeLabel,
  needsModeConfirm,
  statusLabel,
  statusTone,
  type IntegrationMode,
  type IntegrationReport,
  type IntegrationsState,
} from './integrations_logic'

const ICONS: Readonly<Record<string, IconName>> = { zalo: 'chat', meta: 'messages', payos: 'banknote', vietinvoice: 'receipt' }

const state = ref<IntegrationsState | null>(null)
const results = ref<Record<string, IntegrationReport>>({})
const error = ref<string | null>(null)
const forbidden = ref(false)
const busyTest = ref<string | null>(null)
const busyMode = ref(false)
const pendingMode = ref<IntegrationMode | null>(null)

const providers = computed(() => state.value?.providers ?? [])
const currentMode = computed<IntegrationMode>(() => state.value?.mode ?? 'SANDBOX')

function fail(e: unknown, fallback: string): void {
  forbidden.value = isForbidden(e)
  error.value = describeError(e, fallback)
}

async function load(): Promise<void> {
  try {
    state.value = await fetchIntegrations()
  } catch (e) {
    fail(e, 'Không tải được cấu hình tích hợp.')
  }
}

const reportOf = (id: string): IntegrationReport | null => results.value[id] ?? state.value?.providers.find((p) => p.id === id)?.last_test ?? null

async function runTest(id: string): Promise<void> {
  if (!canTest(busyTest.value, id)) return
  busyTest.value = id
  error.value = null
  try {
    results.value = { ...results.value, [id]: await testIntegration(id) }
  } catch (e) {
    fail(e, 'Không chạy được kiểm tra kết nối.')
  } finally {
    busyTest.value = null
  }
}

async function applyMode(mode: IntegrationMode): Promise<void> {
  pendingMode.value = null
  busyMode.value = true
  error.value = null
  try {
    state.value = await setIntegrationMode(mode)
    results.value = {}
  } catch (e) {
    fail(e, 'Không đổi được chế độ.')
  } finally {
    busyMode.value = false
  }
}

function chooseMode(mode: IntegrationMode): void {
  if (mode === currentMode.value) return
  if (needsModeConfirm(currentMode.value, mode)) pendingMode.value = mode
  else void applyMode(mode)
}

onMounted(load)
</script>

<template>
  <section class="card integrations" aria-labelledby="integ-h" data-testid="integrations-settings">
    <h1 id="integ-h">Tích hợp ngoài</h1>
    <p class="hint">
      Khoá bí mật chỉ đặt ở biến môi trường hoặc <code>frappe.conf</code>, không bao giờ hiện trên màn hình này. Nút kiểm tra chỉ đọc, không tạo hay sửa dữ liệu ở nhà cung cấp.
    </p>
    <p v-if="error" class="state error" role="alert" data-testid="integrations-error">{{ error }}</p>
    <p v-if="forbidden" class="state error" role="alert">Bạn không có quyền xem cấu hình tích hợp.</p>

    <div v-if="state" class="mode-bar" data-testid="integrations-mode">
      <span id="integ-mode-l" class="mode-label">Chế độ chạy</span>
      <div class="seg" role="group" aria-labelledby="integ-mode-l">
        <button
          v-for="m in ['SANDBOX', 'PRODUCTION'] as const"
          :key="m"
          type="button"
          class="seg-btn"
          :aria-pressed="currentMode === m"
          :disabled="busyMode"
          :data-testid="`integrations-mode-${m}`"
          @click="chooseMode(m)"
        >
          {{ m === 'SANDBOX' ? 'Sandbox' : 'Production' }}
        </button>
      </div>
      <span class="hint" data-testid="integrations-mode-text">{{ modeLabel(currentMode) }}</span>
    </div>

    <div v-if="pendingMode" class="notice warn" role="alertdialog" aria-label="Xác nhận chuyển sang Production" data-testid="integrations-mode-confirm">
      <p>Production dùng khoá thật và gọi dịch vụ thật (tin nhắn, thanh toán, hóa đơn). Chỉ chuyển khi đã điền đủ khoá production.</p>
      <button type="button" class="btn primary" data-testid="integrations-mode-confirm-yes" @click="applyMode('PRODUCTION')">Chuyển sang Production</button>
      <button type="button" class="btn" data-testid="integrations-mode-confirm-no" @click="pendingMode = null">Hủy</button>
    </div>

    <p v-if="!state && !error" role="status">Đang tải...</p>

    <ul v-if="state" class="prov-grid">
      <li v-for="p in providers" :key="p.id" class="prov" :data-testid="`integ-${p.id}`">
        <header class="prov-head">
          <span class="prov-icon"><BaseIcon :name="ICONS[p.id] ?? 'link'" :size="20" /></span>
          <h2>{{ p.label }}</h2>
          <span class="badge" :class="`tone-${statusTone(reportOf(p.id)?.status ?? (p.configured ? null : 'NOT_CONFIGURED'))}`" :data-testid="`integ-status-${p.id}`">
            {{ statusLabel(reportOf(p.id)?.status ?? (p.configured ? null : 'NOT_CONFIGURED')) }}
          </span>
        </header>
        <p class="hint">{{ p.doc }}</p>

        <dl class="facts">
          <div>
            <dt>Chế độ</dt>
            <dd :data-testid="`integ-mode-${p.id}`">{{ p.mode === 'PRODUCTION' ? 'Production' : 'Sandbox' }}</dd>
          </div>
          <div>
            <dt>Khoá bắt buộc</dt>
            <dd :data-testid="`integ-keys-${p.id}`">{{ keyProgress(p).present }}/{{ keyProgress(p).total }}</dd>
          </div>
          <div>
            <dt>Module</dt>
            <dd :data-testid="`integ-module-${p.id}`">{{ isModuleOff(p) ? 'Đang tắt' : 'Đang bật' }}</dd>
          </div>
        </dl>

        <p v-if="isModuleOff(p)" class="state warn" :data-testid="`integ-module-off-${p.id}`">
          Module liên quan đang tắt. Bật ở trang Bật/Tắt module trước khi dùng thật.
        </p>

        <details v-if="p.missing.length > 0" class="missing" :data-testid="`integ-missing-${p.id}`">
          <summary>Còn thiếu {{ p.missing.length }} khoá</summary>
          <ul>
            <li v-for="k in p.missing" :key="k"><code>{{ k }}</code></li>
          </ul>
        </details>

        <div class="actions">
          <button type="button" class="btn" :disabled="!canTest(busyTest, p.id)" :aria-busy="busyTest === p.id" :data-testid="`integ-test-${p.id}`" @click="runTest(p.id)">
            <BaseIcon name="refresh" :size="16" />
            {{ busyTest === p.id ? 'Đang kiểm tra...' : 'Kiểm tra kết nối' }}
          </button>
        </div>

        <div v-if="reportOf(p.id)" class="result" :class="`tone-${statusTone(reportOf(p.id)?.status)}`" role="status" :data-testid="`integ-result-${p.id}`">
          <strong>{{ statusLabel(reportOf(p.id)?.status) }}</strong>
          <span v-if="reportOf(p.id)?.status !== 'NOT_CONFIGURED' && latencyText(reportOf(p.id)?.latency_ms)"> · {{ latencyText(reportOf(p.id)?.latency_ms) }}</span>
          <p class="reason">{{ reportOf(p.id)?.reason }}</p>
          <p v-if="reportOf(p.id)?.correlation_id" class="hint">Mã truy vết: <code>{{ reportOf(p.id)?.correlation_id }}</code></p>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.mode-bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3, 0.75rem); margin-block: var(--space-3, 0.75rem); }
.mode-label { font-weight: var(--font-weight-bold); }
.seg { display: inline-flex; border: 1px solid var(--color-border-default); border-radius: 6px; overflow: hidden; }
.seg-btn:focus-visible { outline: 2px solid var(--color-brand-primary); outline-offset: -2px; }
.seg-btn { min-height: 36px; padding: 0 var(--space-3, 0.75rem); background: var(--color-surface-page); color: var(--color-text-body); border: 0; cursor: pointer; }
.seg-btn + .seg-btn { border-left: 1px solid var(--color-border-default); }
.seg-btn[aria-pressed='true'] { background: var(--color-brand-primary); color: var(--color-text-inverse); }
.seg-btn:disabled { cursor: not-allowed; opacity: 0.6; }
.notice { padding: var(--space-3, 0.75rem); border: 1px solid var(--color-semantic-warning-border); background: var(--color-semantic-warning-bg); border-radius: 6px; margin-block: var(--space-2, 0.5rem); }
.prov-grid { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-3, 0.75rem); }
.prov { display: flex; flex-direction: column; gap: var(--space-2, 0.5rem); padding: var(--space-3, 0.75rem); border: 1px solid var(--color-border-default); border-radius: 6px; background: var(--color-surface-page); min-width: 0; }
.prov-head { display: flex; align-items: center; gap: var(--space-2, 0.5rem); }
.prov-head h2 { margin: 0; flex: 1; min-width: 0; font-size: var(--font-size-16, 16px); }
.prov-icon { display: inline-flex; color: var(--color-text-secondary); }
.facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-2, 0.5rem); margin: 0; }
.facts dt { color: var(--color-text-secondary); font-size: var(--font-size-11); }
.facts dd { margin: 0; font-weight: var(--font-weight-bold); }
.missing summary { cursor: pointer; color: var(--color-text-secondary); }
.missing ul { margin: var(--space-1, 0.25rem) 0 0; padding-left: 1.2rem; overflow-wrap: anywhere; }
.actions { margin-top: auto; }
.actions .btn { display: inline-flex; align-items: center; gap: 6px; min-height: 36px; }
.result { padding: var(--space-2, 0.5rem); border-radius: 6px; border: 1px solid var(--color-border-default); overflow-wrap: anywhere; }
.result .reason { margin: 2px 0; }
.badge.tone-ok { background: var(--color-semantic-success-bg); color: var(--color-semantic-success-text); }
.badge.tone-warn { background: var(--color-semantic-warning-bg); color: var(--color-text-body); border: 1px solid var(--color-semantic-warning-border); }
.badge.tone-error { background: var(--color-surface-chip); color: var(--color-semantic-danger-text); border: 1px solid var(--color-semantic-danger); }
.result { color: var(--color-text-body); border-left-width: 4px; }
.result.tone-ok { border-left-color: var(--color-semantic-success); }
.result.tone-warn { border-left-color: var(--color-semantic-warning-border); background: var(--color-semantic-warning-bg); }
.result.tone-error { border-left-color: var(--color-semantic-danger); }
.result.tone-error strong { color: var(--color-semantic-danger-text); }
.state.warn { color: var(--color-semantic-warning); }
@media (max-width: 767px) {
  .prov-grid { grid-template-columns: 1fr; }
  .facts { grid-template-columns: 1fr 1fr 1fr; }
  .actions .btn { width: 100%; justify-content: center; min-height: 44px; }
  .seg-btn { min-height: 44px; }
}
</style>
